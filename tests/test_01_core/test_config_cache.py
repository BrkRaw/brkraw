"""config.yaml and the default configuration are parsed once per process."""
from __future__ import annotations

import os

import pytest
import yaml

from brkraw.core import config as config_core


@pytest.fixture
def parses(monkeypatch):
    """Count the calls of the YAML parser, starting from empty caches."""
    config_core.clear_config_cache()
    config_core._parse_default_config.cache_clear()
    calls = []
    real = yaml.safe_load

    def counting(stream):
        calls.append(stream)
        return real(stream)

    monkeypatch.setattr(config_core.yaml, "safe_load", counting)
    return calls


def _write(root, text):
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.yaml").write_text(text, encoding="utf-8")


def _keep_time(path, stamp, plus_ns=0):
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + plus_ns))


def test_unchanged_files_are_parsed_once(tmp_path, parses):
    _write(tmp_path, "editor: vim\n")
    for _ in range(5):
        assert config_core.resolve_config(root=tmp_path)["editor"] == "vim"
    assert len(parses) == 2  # config.yaml and the default text


def test_changed_size_time_or_path_is_read_again(tmp_path, parses):
    path = tmp_path / "a" / "config.yaml"
    _write(tmp_path / "a", "editor: vim\n")
    assert config_core.load_config(tmp_path / "a") == {"editor": "vim"}
    _write(tmp_path / "a", "editor: nano\n")
    assert config_core.load_config(tmp_path / "a") == {"editor": "nano"}
    stamp = path.stat()
    _write(tmp_path / "a", "editor: gvim\n")  # same size, later time
    _keep_time(path, stamp, plus_ns=1000000000)
    assert config_core.load_config(tmp_path / "a") == {"editor": "gvim"}
    _write(tmp_path / "b", "editor: ed\n")
    assert config_core.load_config(tmp_path / "b") == {"editor": "ed"}
    assert len(parses) == 4


def test_missing_file_is_not_remembered(tmp_path, parses):
    assert config_core.load_config(tmp_path) is None
    _write(tmp_path, "editor: vim\n")
    assert config_core.load_config(tmp_path) == {"editor": "vim"}


def test_write_reset_and_clear_drop_the_cache(tmp_path, parses):
    path = tmp_path / "config.yaml"
    config_core.write_config({"editor": "vim"}, root=tmp_path)
    assert config_core.load_config(tmp_path)["editor"] == "vim"
    stamp = path.stat()
    config_core.write_config({"editor": "ed1"}, root=tmp_path)  # same size
    _keep_time(path, stamp)
    assert config_core.load_config(tmp_path)["editor"] == "ed1"
    config_core.reset_config(root=tmp_path)
    assert config_core.load_config(tmp_path)["editor"] is None
    config_core.clear_config(root=tmp_path)
    assert config_core.load_config(tmp_path) is None


def test_callers_get_their_own_copy(tmp_path, parses):
    _write(tmp_path, "logging:\n  level: DEBUG\n")
    loaded = config_core.load_config(tmp_path)
    loaded["logging"]["level"] = "ERROR"
    assert config_core.load_config(tmp_path)["logging"]["level"] == "DEBUG"
    resolved = config_core.resolve_config(root=tmp_path)
    resolved["output"]["layout_entries"][0]["key"] = "changed"
    resolved["viewer"]["cache"]["max_items"] = 99
    again = config_core.resolve_config(root=tmp_path)
    assert again["output"]["layout_entries"][0]["key"] == "Subject.ID"
    assert again["viewer"]["cache"]["max_items"] == 10
    config_core.default_config()["output"]["layout_entries"].clear()
    assert config_core.default_config()["output"]["layout_entries"]


@pytest.mark.parametrize("text, error", [("a: [1\n", yaml.YAMLError), ("- 1\n", ValueError)])
def test_broken_file_fails_the_same_way_on_every_call(tmp_path, parses, text, error):
    _write(tmp_path, text)
    messages = []
    for _ in range(2):
        with pytest.raises(error) as info:
            config_core.load_config(tmp_path)
        messages.append(str(info.value))
    assert messages[0] == messages[1]
