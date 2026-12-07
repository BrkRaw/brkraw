"""Rule priority and overlay specs (0.6.1rc5). Offline, temporary config roots only."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import yaml

from brkraw.cli.main import main
from brkraw.specs.rules import (
    load_rules,
    merge_specs,
    select_rule_specs,
    select_rule_use,
    validate_rules,
)

from tests.helpers import make_synthetic_study

SOURCE = {"method": {"Param": 7}}
WHEN = {"p": {"sources": [{"file": "method", "key": "Param"}]}}
ALWAYS = {"eq": ["$p", 7]}


def _r(name, **extra):
    rule = {"name": name, "use": f"{name}.yaml", "when": WHEN, "if": ALWAYS, "__transforms__": {}}
    rule.update(extra)
    return rule


def _names(sel, tmp_path):
    base, overlays = sel
    strip = lambda p: None if p is None else Path(p).stem
    return strip(base), [strip(o) for o in overlays]


# ---- priority ------------------------------------------------------------


def test_priority_beats_file_order(tmp_path):
    rules = [_r("hi", priority=5), _r("lo"), _r("mid", priority=1)]
    assert select_rule_use(SOURCE, rules, base=tmp_path) == tmp_path / "specs" / "hi.yaml"


def test_ties_keep_file_order(tmp_path):
    rules = [_r("a", priority=2), _r("b", priority=2), _r("c", priority=1)]
    assert select_rule_use(SOURCE, rules, base=tmp_path) == tmp_path / "specs" / "b.yaml"


def test_no_priority_is_last_match_wins(tmp_path):
    rules = [_r("a"), _r("b"), _r("c")]
    assert select_rule_use(SOURCE, rules, base=tmp_path) == tmp_path / "specs" / "c.yaml"
    assert select_rule_specs(SOURCE, rules, base=tmp_path)[1] == []


def test_priority_orders_across_loaded_files(tmp_path):
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    (tmp_path / "specs").mkdir()
    for n in ("a", "z"):
        (tmp_path / "specs" / f"{n}.yaml").write_text("x:\n  const: 1\n", encoding="utf-8")
    (rules_dir / "a.yaml").write_text(
        yaml.safe_dump({"metadata_spec": [{"name": "a", "use": "a.yaml", "priority": 9}]}), encoding="utf-8"
    )
    (rules_dir / "z.yaml").write_text(
        yaml.safe_dump({"metadata_spec": [{"name": "z", "use": "z.yaml"}]}), encoding="utf-8"
    )
    rules = load_rules(root=tmp_path, validate=False)
    assert select_rule_use(SOURCE, rules["metadata_spec"], base=tmp_path).name == "a.yaml"


def test_shipped_default_rule_has_priority_minus_100():
    import brkraw

    path = Path(brkraw.__file__).parent / "default" / "rules" / "00_default.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data["metadata_spec"][0]["priority"] == -100


def test_default_rule_priority_layering(tmp_path):
    default = _r("default", priority=-100)
    base = _r("base", priority=-50)
    hook = _r("hook", priority=0)
    assert select_rule_use(SOURCE, [default, base], base=tmp_path).name == "base.yaml"
    assert select_rule_use(SOURCE, [base, default], base=tmp_path).name == "base.yaml"
    assert select_rule_use(SOURCE, [default, base, hook], base=tmp_path).name == "hook.yaml"


# ---- overlay selection -----------------------------------------------------


def test_overlay_over_base_and_priority(tmp_path):
    rules = [_r("base"), _r("ov", mode="overlay", priority=1)]
    assert _names(select_rule_specs(SOURCE, rules, base=tmp_path), tmp_path) == ("base", ["ov"])
    # select_rule_use still returns the replace entry
    assert select_rule_use(SOURCE, rules, base=tmp_path).name == "base.yaml"


def test_overlay_with_no_base(tmp_path):
    rules = [_r("o1", mode="overlay"), _r("o2", mode="overlay")]
    assert _names(select_rule_specs(SOURCE, rules, base=tmp_path), tmp_path) == (None, ["o1", "o2"])
    assert select_rule_use(SOURCE, rules, base=tmp_path) is None


def test_replace_after_overlay_drops_it(tmp_path):
    rules = [_r("o1", mode="overlay"), _r("rep", priority=1), _r("o2", mode="overlay", priority=2)]
    assert _names(select_rule_specs(SOURCE, rules, base=tmp_path), tmp_path) == ("rep", ["o2"])
    rules = [_r("o1", mode="overlay"), _r("rep")]
    assert _names(select_rule_specs(SOURCE, rules, base=tmp_path), tmp_path) == ("rep", [])


def test_unknown_mode_is_never_selected(tmp_path):
    rules = [_r("a"), _r("b", mode="bogus")]
    assert _names(select_rule_specs(SOURCE, rules, base=tmp_path), tmp_path) == ("a", [])


# ---- validation ------------------------------------------------------------


def test_validator_accepts_priority_and_mode():
    validate_rules(
        {"metadata_spec": [{"name": "a", "use": "a.yaml", "priority": 3, "mode": "overlay"}],
         "info_spec": [{"name": "b", "use": "b.yaml", "mode": "replace"}]}
    )


@pytest.mark.parametrize("bad", [{"priority": "high"}, {"priority": 1.5}, {"mode": "merge"}])
def test_validator_rejects_bad_values(bad):
    with pytest.raises(Exception):
        validate_rules({"metadata_spec": [{"name": "a", "use": "a.yaml", **bad}]})


def test_overlay_on_converter_hook_rejected():
    with pytest.raises(ValueError, match="overlay"):
        validate_rules({"converter_hook": [{"name": "h", "use": "h", "mode": "overlay"}]})


def test_overlay_on_converter_hook_is_never_selected(tmp_path):
    rule = _r("h", mode="overlay", __category__="converter_hook")
    assert select_rule_specs(SOURCE, [rule], base=tmp_path) == (None, [])


# ---- merging and the public convert path -----------------------------------


def test_merge_specs_replaces_and_keeps_fields_with_own_transforms():
    def base_tag(v):
        return f"base:{v}"

    def over_tag(v):
        return f"over:{v}"

    base = {"__meta__": {"name": "b"}, "A": {"const": "a", "transform": "tag"},
            "B": {"const": "b", "transform": "tag"}}
    over = {"__meta__": {"name": "o"}, "B": {"const": "b2", "transform": ["tag"]},
            "C": {"const": "c", "transform": "tag"}}
    spec, tf = merge_specs([(base, {"tag": base_tag}), (over, {"tag": over_tag})])
    assert spec["__meta__"] == {"name": "b"}
    assert list(spec) == ["__meta__", "A", "B", "C"]
    assert spec["A"]["transform"] == "tag" and tf["tag"] is base_tag
    assert tf[spec["B"]["transform"][0]] is over_tag
    assert tf[spec["C"]["transform"]] is over_tag
    assert spec["B"]["const"] == "b2"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _sidecar_of(tmp_path: Path, rules: dict, specs: dict, with_info=False):
    root = Path(os.environ["BRKRAW_CONFIG_HOME"])
    for name, text in specs.items():
        _write(root / "specs" / name, text)
    _write(root / "rules" / "r.yaml", yaml.safe_dump(rules, sort_keys=False))
    study = make_synthetic_study(tmp_path / "data" / "20240101_mouse01", pv="360.3.3", scans={3: "RARE"})
    out = tmp_path / "out"
    assert main(["convert", str(study), "-s", "3", "-r", "1", "-o", str(out), "--sidecar"]) == 0
    files = sorted(out.rglob("*.json"))
    assert len(files) == 1
    return json.loads(files[0].read_text(encoding="utf-8")), study


BASE_SPEC = """__meta__:
  name: basespec
  version: "1"
  transforms_source: base_tf.py
Keep:
  const: kept
Both:
  const: from_base
  transform: tag
"""
OVER_SPEC = """__meta__:
  name: overspec
  version: "1"
  transforms_source: over_tf.py
Both:
  const: from_overlay
  transform: tag
Extra:
  const: extra
"""
TF = "def tag(v):\n    return '{}:' + v\n"


def test_metadata_sidecar_uses_the_merged_spec(tmp_path):
    rules = {"metadata_spec": [
        {"name": "base", "use": "base.yaml"},
        {"name": "over", "use": "over.yaml", "mode": "overlay", "priority": 1},
    ]}
    side, study = _sidecar_of(
        tmp_path, rules,
        {"base.yaml": BASE_SPEC, "over.yaml": OVER_SPEC,
         "base_tf.py": TF.format("b"), "over_tf.py": TF.format("o")},
    )
    assert side["Keep"] == "kept"
    assert side["Both"] == "o:from_overlay"
    assert side["Extra"] == "extra"
    import brkraw

    _, info = brkraw.load(str(study)).get_metadata(3, reco_id=1, return_spec=True)
    assert info["name"] == "basespec"
    assert info["overlays"] and info["overlays"][0].endswith("over.yaml")


def test_metadata_overlay_without_base_uses_overlays_alone(tmp_path):
    rules = {"metadata_spec": [{"name": "over", "use": "over.yaml", "mode": "overlay"}]}
    side, _ = _sidecar_of(
        tmp_path, rules, {"over.yaml": OVER_SPEC, "over_tf.py": TF.format("o")}
    )
    assert side["Both"] == "o:from_overlay" and "Keep" not in side
