"""Direct tests for the cli commands addon, config, session, info and params.

Each command gets its argument parsing and one happy path (plus the main error
path), on synthetic studies only: no real data, no network, no ParaVision.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest
import yaml

from brkraw.cli import pvcmd
from brkraw.cli.main import build_parser, main
from brkraw.core import config as config_core

from tests.helpers import make_synthetic_study


@pytest.fixture(autouse=True)
def _no_paravision(monkeypatch):
    """A command without a path would ask ParaVision; here nothing is open."""
    monkeypatch.setattr(pvcmd, "query_ps_text", lambda: None)
    monkeypatch.setattr(pvcmd, "is_interactive", lambda: False)


@pytest.fixture
def study(tmp_path) -> Path:
    return make_synthetic_study(tmp_path / "study")


def _parse(*argv: str):
    parser, _ = build_parser()
    return parser.parse_args(list(argv))


# ---------------------------------------------------------------------------
# info
# ---------------------------------------------------------------------------


def test_info_parses_arguments():
    args = _parse("info", "somewhere", "--scope", "scan", "-s", "3", "4", "--show-reco", "--root", "r")
    assert args.path == "somewhere"
    assert args.scope == "scan"
    assert args.scan_id == ["3", "4"]
    assert args.show_reco is True
    assert args.root == "r"


def test_info_scope_choice_is_checked():
    with pytest.raises(SystemExit):
        _parse("info", "somewhere", "--scope", "everything")


def test_info_happy_path_prints_to_stdout(study, capsys):
    assert main(["info", str(study), "--scope", "study"]) == 0
    assert capsys.readouterr().out.strip()


def test_info_scan_scope_with_scan_id(study, capsys):
    assert main(["info", str(study), "--scope", "scan", "-s", "3"]) == 0
    assert capsys.readouterr().out.strip()


def test_info_missing_path_returns_2(tmp_path):
    assert main(["info", str(tmp_path / "nope")]) == 2


def test_info_bad_scan_id_returns_2(study):
    assert main(["info", str(study), "-s", "abc"]) == 2


def test_info_bad_session_scan_id_returns_2(study, monkeypatch):
    monkeypatch.setenv("BRKRAW_SCAN_ID", "x1")
    assert main(["info", str(study)]) == 2


def test_info_without_path_returns_2():
    assert main(["info"]) == 2


# ---------------------------------------------------------------------------
# params
# ---------------------------------------------------------------------------


def test_params_parses_arguments():
    args = _parse("params", "somewhere", "-k", "PVM_EchoTime", "-s", "3", "-r", "1", "-f", "method", "acqp")
    assert args.path == "somewhere"
    assert args.key == "PVM_EchoTime"
    assert args.scan_id == 3
    assert args.reco_id == 1
    assert args.file == ["method", "acqp"]


def test_params_scan_id_must_be_an_integer():
    with pytest.raises(SystemExit):
        _parse("params", "somewhere", "-s", "three")


def test_params_happy_path_prints_the_found_value(study, capsys):
    assert main(["params", str(study), "-s", "3", "-k", "PVM_EchoTime", "-f", "method"]) == 0
    out = capsys.readouterr().out
    assert "PVM_EchoTime" in out
    assert "10" in out
    assert "(none)" not in out


def test_params_unknown_key_prints_none(study, capsys):
    assert main(["params", str(study), "-s", "3", "-k", "ZQX_NoSuchKey"]) == 0
    assert capsys.readouterr().out.strip() == "(none)"


def test_params_reads_key_from_the_session(study, monkeypatch, capsys):
    monkeypatch.setenv("BRKRAW_PATH", str(study))
    monkeypatch.setenv("BRKRAW_SCAN_ID", "3")
    monkeypatch.setenv("BRKRAW_PARAM_KEY", "PVM_EchoTime")
    assert main(["params"]) == 0
    assert "PVM_EchoTime" in capsys.readouterr().out


def test_params_missing_key_returns_2(study):
    assert main(["params", str(study), "-s", "3"]) == 2


def test_params_missing_path_returns_2(tmp_path):
    assert main(["params", str(tmp_path / "nope"), "-k", "PVM_EchoTime"]) == 2


def test_params_several_session_scan_ids_return_2(study, monkeypatch):
    monkeypatch.setenv("BRKRAW_SCAN_ID", "1,3")
    assert main(["params", str(study), "-k", "PVM_EchoTime"]) == 2


def test_params_bad_session_reco_id_returns_2(study, monkeypatch):
    monkeypatch.setenv("BRKRAW_RECO_ID", "one")
    assert main(["params", str(study), "-s", "3", "-k", "PVM_EchoTime"]) == 2


# ---------------------------------------------------------------------------
# session
# ---------------------------------------------------------------------------


def test_session_parses_set_arguments():
    args = _parse("session", "set", "-p", "d", "-s", "3", "4", "-r", "2", "-k", "K", "-f", "method", "acqp",
                  "--convert-option", "OUTPUT=x", "--convert-option", "PREFIX=y")
    assert args.path == "d"
    assert args.scan_id == [3, 4]
    assert args.reco_id == 2
    assert args.param_key == "K"
    assert args.param_file == ["method", "acqp"]
    assert args.convert_option == ["OUTPUT=x", "PREFIX=y"]


def test_session_set_prints_shell_exports(study, capsys):
    rc = main(["session", "set", "-p", str(study), "-s", "3", "4", "-r", "1", "-k", "PVM_EchoTime",
               "-f", "method", "acqp", "--convert-option", "output=out dir", "--convert-option", "compress=true"])
    assert rc == 0
    lines = capsys.readouterr().out.splitlines()
    assert f'export BRKRAW_PATH="{study.resolve()}"' in lines
    assert 'export BRKRAW_SCAN_ID="3,4"' in lines
    assert 'export BRKRAW_RECO_ID="1"' in lines
    assert 'export BRKRAW_PARAM_KEY="PVM_EchoTime"' in lines
    assert 'export BRKRAW_PARAM_FILE="method,acqp"' in lines
    assert 'export BRKRAW_CONVERT_OUTPUT="out dir"' in lines
    assert 'export BRKRAW_CONVERT_COMPRESS="true"' in lines


def test_session_set_does_not_change_this_process(study, capsys):
    assert main(["session", "set", "-p", str(study)]) == 0
    assert "BRKRAW_PATH" not in os.environ


def test_session_set_without_options_prints_help_and_returns_2(capsys):
    assert main(["session", "set"]) == 2
    assert "brkraw-set" in capsys.readouterr().out


def test_session_set_missing_path_returns_2(tmp_path, capsys):
    assert main(["session", "set", "-p", str(tmp_path / "nope")]) == 2
    assert "path not found" in capsys.readouterr().out


def test_session_set_bad_convert_option_returns_2(capsys):
    assert main(["session", "set", "--convert-option", "noequals"]) == 2
    assert "KEY=VALUE" in capsys.readouterr().out


def test_session_set_removed_convert_option_returns_2(capsys):
    assert main(["session", "set", "--convert-option", "context_map=x.yaml"]) == 2
    assert "removed" in capsys.readouterr().out


def test_session_unset_names_the_chosen_variables(capsys):
    assert main(["session", "unset", "-p", "-s"]) == 0
    assert capsys.readouterr().out.strip() == "unset BRKRAW_PATH BRKRAW_SCAN_ID"


def test_session_unset_convert_option_keys(capsys):
    assert main(["session", "unset", "--convert-option", "output", "--convert-option", "xyz-units"]) == 0
    assert capsys.readouterr().out.strip() == "unset BRKRAW_CONVERT_OUTPUT BRKRAW_CONVERT_XYZ_UNITS"


def test_session_unset_without_options_names_everything(capsys):
    assert main(["session", "unset"]) == 0
    out = capsys.readouterr().out.strip().split()
    assert out[0] == "unset"
    assert "BRKRAW_PATH" in out and "BRKRAW_CONVERT_OUTPUT" in out


def test_session_env_shows_none_without_variables(capsys):
    assert main(["session", "env"]) == 0
    assert capsys.readouterr().out.strip() == "(none)"


def test_session_env_shows_the_current_variables(monkeypatch, capsys):
    monkeypatch.setenv("BRKRAW_PATH", "/some/study")
    monkeypatch.setenv("BRKRAW_CONVERT_PREFIX", "pre")
    assert main(["session", "env"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == ["BRKRAW_PATH=/some/study", "BRKRAW_CONVERT_PREFIX=pre"]


def test_session_without_subcommand_returns_2(capsys):
    assert main(["session"]) == 2


# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------


def test_config_parses_arguments():
    args = _parse("config", "--root", "r", "set", "editor", "vim")
    assert args.root == "r"
    assert args.key == "editor"
    assert args.value == "vim"
    with pytest.raises(SystemExit):
        _parse("config", "path", "nonsense")


def test_config_without_subcommand_returns_2(capsys):
    assert main(["config"]) == 2


def test_config_path_prints_the_config_folder_paths(tmp_path, capsys):
    root = tmp_path / "cfg"
    assert main(["config", "--root", str(root), "path", "root"]) == 0
    assert capsys.readouterr().out.strip() == str(root)
    assert main(["config", "--root", str(root), "path", "rules"]) == 0
    assert capsys.readouterr().out.strip() == str(root / "rules")


def test_config_set_and_unset_round_trip(tmp_path):
    root = tmp_path / "cfg"
    assert main(["config", "--root", str(root), "set", "editor", "vim"]) == 0
    assert (config_core.load(root=root) or {}).get("editor") == "vim"
    assert main(["config", "--root", str(root), "unset", "editor"]) == 0
    assert "editor" not in (config_core.load(root=root) or {})


def test_config_set_accepts_key_equals_value(tmp_path):
    root = tmp_path / "cfg"
    assert main(["config", "--root", str(root), "set", "editor=nano"]) == 0
    assert (config_core.load(root=root) or {}).get("editor") == "nano"


def test_config_set_nested_key_and_yaml_value(tmp_path):
    root = tmp_path / "cfg"
    assert main(["config", "--root", str(root), "set", "output.float_decimals", "3"]) == 0
    assert (config_core.load(root=root) or {})["output"]["float_decimals"] == 3


def test_config_show_prints_yaml(tmp_path, capsys):
    root = tmp_path / "cfg"
    assert main(["config", "--root", str(root), "set", "editor", "vim"]) == 0
    capsys.readouterr()
    assert main(["config", "--root", str(root), "show"]) == 0
    shown = yaml.safe_load(capsys.readouterr().out)
    assert shown["editor"] == "vim"


def test_config_reset_restores_the_defaults(tmp_path):
    root = tmp_path / "cfg"
    assert main(["config", "--root", str(root), "set", "editor", "vim-zqx"]) == 0
    assert main(["config", "--root", str(root), "reset", "--yes"]) == 0
    assert (root / "config.yaml").read_text(encoding="utf-8") == config_core.DEFAULT_CONFIG_YAML


def test_config_edit_without_editor_returns_2(tmp_path, monkeypatch):
    monkeypatch.setattr(config_core, "resolve_editor_binary", lambda root=None: None)
    assert main(["config", "--root", str(tmp_path / "cfg"), "edit"]) == 2


# ---------------------------------------------------------------------------
# addon
# ---------------------------------------------------------------------------


def _context_map(tmp_path: Path, name: str = "lab_base", version: str = "1.0.0") -> Path:
    path = tmp_path / f"{name}-{version}.yaml"
    path.write_text(yaml.safe_dump({
        "__meta__": {"category": "context_map", "name": name, "version": version, "description": "lab base"},
        "bids": {"ses": "baseline"},
    }, sort_keys=False), encoding="utf-8")
    return path


def test_addon_parses_arguments():
    args = _parse("addon", "--root", "r", "rm", "x.yaml", "--kind", "rule", "--force")
    assert args.root == "r"
    assert args.filename == "x.yaml"
    assert args.kind == "rule"
    assert args.force is True
    args = _parse("addon", "edit", "name", "--category", "info_spec")
    assert args.target == "name"
    assert args.category == "info_spec"
    with pytest.raises(SystemExit):
        _parse("addon", "rm", "x.yaml", "--kind", "bogus")


def test_addon_without_subcommand_returns_2(capsys):
    assert main(["addon"]) == 2


def test_addon_add_list_rm_round_trip(tmp_path, caplog):
    root = tmp_path / "cfg"
    source = _context_map(tmp_path)
    assert main(["addon", "--root", str(root), "add", str(source)]) == 0
    installed = root / "context_maps" / source.name
    assert installed.is_file()
    with caplog.at_level(logging.INFO):
        assert main(["addon", "--root", str(root), "list"]) == 0
    assert "lab_base" in caplog.text
    assert main(["addon", "--root", str(root), "rm", source.name]) == 0
    assert not installed.exists()


def test_addon_add_missing_file_returns_2(tmp_path):
    assert main(["addon", "--root", str(tmp_path / "cfg"), "add", str(tmp_path / "nope.yaml")]) == 2


def test_addon_rm_unknown_file_returns_2(tmp_path):
    assert main(["addon", "--root", str(tmp_path / "cfg"), "rm", "nope.yaml"]) == 2


def test_addon_list_on_an_empty_config_returns_0(tmp_path):
    root = tmp_path / "cfg"
    config_core.ensure_initialized(root=root, create_config=False)
    assert main(["addon", "--root", str(root), "list"]) == 0
