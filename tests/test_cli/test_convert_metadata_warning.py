"""convert -c says why a sidecar is empty: no metadata rule installed, or none matches. Synthetic data only."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import pytest
import yaml

from brkraw.cli.main import main

from tests.helpers import make_synthetic_study

NOT_INSTALLED = "No metadata rule is installed"
NO_MATCH = "No installed metadata rule matches"


@pytest.fixture
def study(tmp_path):
    return make_synthetic_study(tmp_path / "data" / "study", pv="360.3.3", scans={1: "FLASH", 3: "RARE"})


def _count(caplog, text):
    return sum(text in r.getMessage() for r in caplog.records if r.levelno == logging.WARNING)


def _sidecars(out: Path):
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(out.rglob("*.json"))]


def _map(study: Path, template: bool) -> None:
    data = {"__meta__": {"category": "context_map"}, "x": {"scan": {"from": "ScanID"}}}
    if template:
        data["__meta__"]["layout_template"] = "E{x.scan}"
    (study.parent / f"{study.name}.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")


@pytest.mark.parametrize("context_map", [None, "plain", "template"])
@pytest.mark.parametrize("extra", [[], ["--no-convert"]])
def test_no_rule_installed_is_said_once(study, tmp_path, caplog, context_map, extra):
    if context_map:
        _map(study, context_map == "template")
    out = tmp_path / "out"
    with caplog.at_level(logging.WARNING):
        assert main(["convert", str(study), "-o", str(out), "-c"] + extra) == 0
    assert _count(caplog, NOT_INSTALLED) == 1
    assert "brkraw init --install-default" in caplog.text
    assert _count(caplog, NO_MATCH) == 0
    assert _sidecars(out) == [{}, {}]


def test_batch_says_it_once(tmp_path, caplog):
    for name in ("one", "two"):
        make_synthetic_study(tmp_path / "data" / name, pv="360.3.3", scans={1: "FLASH"})
    with caplog.at_level(logging.WARNING):
        assert main(["convert", str(tmp_path / "data"), "--batch", "-o", str(tmp_path / "out"), "-c"]) == 0
    assert _count(caplog, NOT_INSTALLED) == 1


def test_nothing_is_said_without_sidecar(study, tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        assert main(["convert", str(study), "-o", str(tmp_path / "out")]) == 0
    assert _count(caplog, NOT_INSTALLED) == 0


def test_the_named_command_makes_the_next_conversion_write_fields(study, tmp_path, caplog):
    assert main(["init", "--install-default"]) == 0
    out = tmp_path / "out"
    with caplog.at_level(logging.WARNING):
        assert main(["convert", str(study), "-o", str(out), "-c"]) == 0
    assert _count(caplog, NOT_INSTALLED) == 0 and _count(caplog, NO_MATCH) == 0
    sidecars = _sidecars(out)
    assert len(sidecars) == 2 and all(sidecars)


@pytest.mark.parametrize("context_map", [None, "plain", "template"])
def test_no_matching_rule_names_each_scan(study, tmp_path, caplog, context_map):
    root = Path(os.environ["BRKRAW_CONFIG_HOME"])
    (root / "specs").mkdir(parents=True)
    (root / "rules").mkdir()
    (root / "specs" / "never.yaml").write_text(
        yaml.safe_dump({"__meta__": {"name": "never", "version": "1.0.0", "description": "test",
                                     "category": "metadata_spec"},
                        "Method": {"sources": [{"file": "method", "key": "Method"}]}}),
        encoding="utf-8",
    )
    (root / "rules" / "never.yaml").write_text(
        yaml.safe_dump({"metadata_spec": [{"name": "never", "use": "specs/never.yaml",
                                           "when": {"m": {"sources": [{"file": "method", "key": "Method"}]}},
                                           "if": {"eq": ["$m", "nothing"]}}]}),
        encoding="utf-8",
    )
    if context_map:
        _map(study, context_map == "template")
    with caplog.at_level(logging.WARNING):
        assert main(["convert", str(study), "-o", str(tmp_path / "out"), "-c"]) == 0
    assert _count(caplog, NOT_INSTALLED) == 0
    assert _count(caplog, NO_MATCH) == 2
    assert _count(caplog, "matches scan 1 reco 1") == 1
    assert _count(caplog, "matches scan 3 reco 1") == 1
