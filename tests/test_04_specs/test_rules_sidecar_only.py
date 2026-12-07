"""Overlay rule entries that own the sidecar (``sidecar: only``). Offline, temporary config roots."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import yaml

import brkraw
from brkraw.cli.main import main
from brkraw.specs.rules import select_rule_specs, validate_rules

from tests.helpers import make_synthetic_study

SOURCE = {"method": {"Param": 7}}
WHEN = {"p": {"sources": [{"file": "method", "key": "Param"}]}}
ALWAYS = {"eq": ["$p", 7]}


def _r(name, **extra):
    rule = {"name": name, "use": f"{name}.yaml", "when": WHEN, "if": ALWAYS,
            "__category__": "metadata_spec", "__transforms__": {}}
    rule.update(extra)
    return rule


# ---- validation ------------------------------------------------------------


def test_validator_accepts_sidecar_only_on_overlay_metadata_spec():
    validate_rules({"metadata_spec": [{"name": "a", "use": "a.yaml", "mode": "overlay", "sidecar": "only"}]})


@pytest.mark.parametrize(
    "rules",
    [
        {"metadata_spec": [{"name": "a", "use": "a.yaml", "mode": "replace", "sidecar": "only"}]},
        {"metadata_spec": [{"name": "a", "use": "a.yaml", "sidecar": "only"}]},
        {"info_spec": [{"name": "a", "use": "a.yaml", "mode": "overlay", "sidecar": "only"}]},
        {"converter_hook": [{"name": "a", "use": "a", "sidecar": "only"}]},
        {"metadata_spec": [{"name": "a", "use": "a.yaml", "mode": "overlay", "sidecar": "all"}]},
    ],
)
def test_validator_rejects_misplaced_sidecar(rules):
    with pytest.raises(Exception):
        validate_rules(rules)


# ---- selection -------------------------------------------------------------


def test_selection_reports_owners(tmp_path):
    rules = [_r("base"), _r("plain", mode="overlay"), _r("own", mode="overlay", sidecar="only", priority=1)]
    base, overlays, owners = select_rule_specs(SOURCE, rules, base=tmp_path, with_sidecar=True)
    assert [Path(o).stem for o in overlays] == ["plain", "own"]
    assert [Path(o).stem for o in owners] == ["own"]
    # default call keeps its two-item result
    assert len(select_rule_specs(SOURCE, rules, base=tmp_path)) == 2


def test_replace_after_owner_drops_it(tmp_path):
    rules = [_r("own", mode="overlay", sidecar="only"), _r("rep", priority=1)]
    base, overlays, owners = select_rule_specs(SOURCE, rules, base=tmp_path, with_sidecar=True)
    assert Path(base).stem == "rep" and overlays == [] and owners == []


def test_invalid_sidecar_rule_is_never_selected(tmp_path):
    rules = [_r("a"), _r("b", sidecar="only"), _r("c", mode="overlay", sidecar="x")]
    base, overlays, owners = select_rule_specs(SOURCE, rules, base=tmp_path, with_sidecar=True)
    assert Path(base).stem == "a" and overlays == [] and owners == []


# ---- end to end ------------------------------------------------------------

BASE_SPEC = """__meta__:
  name: basespec
  version: "1"
A:
  const: a
B:
  const: b
"""
OWN_SPEC = """__meta__:
  name: ownspec
  version: "1"
B:
  const: b2
C:
  const: c
"""
PLAIN_SPEC = """__meta__:
  name: plainspec
  version: "1"
D:
  const: d
"""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _setup(tmp_path: Path, overlays: list):
    root = Path(os.environ["BRKRAW_CONFIG_HOME"])
    for name, text in {"base.yaml": BASE_SPEC, "own.yaml": OWN_SPEC, "plain.yaml": PLAIN_SPEC}.items():
        _write(root / "specs" / name, text)
    rules = {"metadata_spec": [{"name": "base", "use": "base.yaml"}] + overlays}
    _write(root / "rules" / "r.yaml", yaml.safe_dump(rules, sort_keys=False))
    return make_synthetic_study(tmp_path / "data" / "20240101_mouse01", pv="360.3.3", scans={3: "RARE"})


OWN = {"name": "own", "use": "own.yaml", "mode": "overlay", "sidecar": "only", "priority": 1}
PLAIN = {"name": "plain", "use": "plain.yaml", "mode": "overlay", "priority": 2}


def test_sidecar_is_the_owner_fields_and_default_is_full(tmp_path):
    study = _setup(tmp_path, [OWN])
    loader = brkraw.load(str(study))
    assert dict(loader.get_metadata(3, reco_id=1)) == {"A": "a", "B": "b2", "C": "c"}
    assert dict(loader.get_metadata(3, reco_id=1, for_sidecar=True)) == {"B": "b2", "C": "c"}
    _, info = loader.get_metadata(3, reco_id=1, return_spec=True, for_sidecar=True)
    assert info["name"] == "ownspec"
    assert info["sidecar_owners"] and info["sidecar_owners"][0].endswith("own.yaml")
    _, full = loader.get_metadata(3, reco_id=1, return_spec=True)
    assert full["name"] == "basespec" and full["overlays"][0].endswith("own.yaml")
    assert full["sidecar_owners"][0].endswith("own.yaml")


def test_plain_overlay_does_not_reach_the_sidecar(tmp_path):
    study = _setup(tmp_path, [OWN, PLAIN])
    loader = brkraw.load(str(study))
    assert dict(loader.get_metadata(3, reco_id=1, for_sidecar=True)) == {"B": "b2", "C": "c"}
    assert dict(loader.get_metadata(3, reco_id=1)) == {"A": "a", "B": "b2", "C": "c", "D": "d"}


def test_without_owner_sidecar_equals_full(tmp_path):
    study = _setup(tmp_path, [PLAIN])
    loader = brkraw.load(str(study))
    full = dict(loader.get_metadata(3, reco_id=1))
    assert full == {"A": "a", "B": "b", "D": "d"}
    assert dict(loader.get_metadata(3, reco_id=1, for_sidecar=True)) == full


def test_explicit_spec_ignores_rules(tmp_path):
    study = _setup(tmp_path, [OWN])
    spec = Path(os.environ["BRKRAW_CONFIG_HOME"]) / "specs" / "base.yaml"
    meta = brkraw.load(str(study)).get_metadata(3, reco_id=1, spec=spec, for_sidecar=True)
    assert dict(meta) == {"A": "a", "B": "b"}


def _convert_sidecar(tmp_path: Path, study: Path, extra: list):
    out = tmp_path / "out"
    assert main(["convert", str(study), "-s", "3", "-r", "1", "-o", str(out), "-c"] + extra) == 0
    files = sorted(out.rglob("*.json"))
    assert len(files) == 1
    return json.loads(files[0].read_text(encoding="utf-8"))


def test_convert_sidecar_writes_owner_fields(tmp_path):
    study = _setup(tmp_path, [OWN, PLAIN])
    assert _convert_sidecar(tmp_path, study, []) == {"B": "b2", "C": "c"}


def test_convert_sidecar_with_context_map_starts_from_owner_fields(tmp_path):
    study = _setup(tmp_path, [OWN, PLAIN])
    cmap = tmp_path / "map.yaml"
    cmap.write_text(
        yaml.safe_dump({"__meta__": {"category": "context_map", "layout_template": "x{x.n}"},
                        "x": {"n": {"from": "ScanID"}},
                        "sidecar": {"E": {"from": "x.n"}}}),
        encoding="utf-8",
    )
    side = _convert_sidecar(tmp_path, study, ["-M", str(cmap)])
    assert side == {"B": "b2", "C": "c", "E": 3}
