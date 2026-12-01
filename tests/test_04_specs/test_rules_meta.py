"""Tests for specs rules logic and validators, and the specs meta validator.

Synthetic mappings and temporary config folders only.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from brkraw.specs.meta import validate_meta
from brkraw.specs.rules import load_rules, rule_matches, select_rule_use, validate_rules
from brkraw.specs.rules import logic as rules_logic

SOURCE = {"method": {"Param": 7, "Name": "FLASH_run", "Tags": ["a", "b"]}}
WHEN = {
    "p": {"sources": [{"file": "method", "key": "Param"}]},
    "n": {"sources": [{"file": "method", "key": "Name"}]},
    "t": {"sources": [{"file": "method", "key": "Tags"}]},
}


def _rule(expr, *, name: str = "r", use: str = "x.yaml", when=WHEN) -> dict:
    rule = {"name": name, "use": use, "if": expr, "__transforms__": {}}
    if when is not None:
        rule["when"] = when
    return rule


def _matches(expr) -> bool:
    return rule_matches(SOURCE, _rule(expr), base=Path("."))


# ---------------------------------------------------------------------------
# rule_matches: operators
# ---------------------------------------------------------------------------


def test_rule_without_when_matches_by_default():
    assert rule_matches(SOURCE, {"name": "default", "use": "x.yaml"}, base=Path(".")) is True


@pytest.mark.parametrize(
    "expr, expected",
    [
        ({"eq": ["$p", 7]}, True),
        ({"eq": ["$p", 8]}, False),
        ({"ne": ["$p", 8]}, True),
        ({"gt": ["$p", 6]}, True),
        ({"gt": ["$p", 7]}, False),
        ({"ge": ["$p", 7]}, True),
        ({"lt": ["$p", 8]}, True),
        ({"lt": ["$p", 7]}, False),
        ({"le": ["$p", 7]}, True),
        ({"in": ["$p", [5, 6, 7]]}, True),
        ({"in": ["$p", [1, 2]]}, False),
        ({"regex": ["$n", "^FLASH"]}, True),
        ({"regex": ["$n", "^RARE"]}, False),
        ({"startswith": ["$n", "FLASH"]}, True),
        ({"startswith": ["$n", "run"]}, False),
        ({"contains": ["$n", "H_r"]}, True),
        ({"contains": ["$t", "a"]}, True),
        ({"contains": ["$t", "z"]}, False),
    ],
)
def test_comparison_operators(expr, expected):
    assert _matches(expr) is expected


def test_logical_operators():
    yes, no = {"eq": ["$p", 7]}, {"eq": ["$p", 0]}
    assert _matches({"all": [yes, yes]}) is True
    assert _matches({"all": [yes, no]}) is False
    assert _matches({"any": [no, yes]}) is True
    assert _matches({"any": [no, no]}) is False
    assert _matches({"not": no}) is True
    assert _matches({"not": yes}) is False
    assert _matches({"always": True}) is True
    assert _matches({"always": False}) is False


def test_missing_binding_never_matches_an_ordered_comparison():
    assert _matches({"gt": ["$absent", 1]}) is False
    assert _matches({"contains": ["$absent", "x"]}) is False
    assert _matches({"eq": ["$absent", None]}) is True
    assert _matches({"ne": ["$absent", 1]}) is True


def test_in_with_an_unsuitable_right_side_is_false():
    assert _matches({"in": ["$p", 7]}) is False


def test_an_if_of_none_matches():
    rule = {"name": "r", "use": "x.yaml", "when": WHEN, "__transforms__": {}}
    assert rule_matches(SOURCE, rule, base=Path(".")) is True


# ---------------------------------------------------------------------------
# rule_matches: errors
# ---------------------------------------------------------------------------


def test_unknown_operator_is_an_evaluation_error():
    with pytest.raises(ValueError, match="evaluation failed"):
        _matches({"bogus": ["$p", 1]})


def test_expression_with_two_operators_is_rejected():
    with pytest.raises(ValueError, match="evaluation failed"):
        _matches({"eq": ["$p", 7], "ne": ["$p", 8]})


def test_comparison_needs_two_arguments():
    with pytest.raises(ValueError, match="evaluation failed"):
        _matches({"eq": ["$p"]})


def test_always_needs_a_boolean():
    with pytest.raises(ValueError, match="evaluation failed"):
        _matches({"always": "yes"})


def test_if_must_be_a_mapping():
    with pytest.raises(ValueError, match="evaluation failed"):
        _matches(["eq", "$p", 7])


def test_when_must_be_a_mapping():
    with pytest.raises(ValueError, match="must be a mapping"):
        rule_matches(SOURCE, _rule({"eq": ["$p", 7]}, when="not a mapping"), base=Path("."))


# ---------------------------------------------------------------------------
# select_rule_use and path helpers
# ---------------------------------------------------------------------------


def test_the_last_matching_rule_wins(tmp_path):
    rules = [
        {"name": "default", "use": "default.yaml"},
        _rule({"eq": ["$p", 7]}, name="a", use="a.yaml"),
        _rule({"eq": ["$p", 7]}, name="b", use="b.yaml"),
        _rule({"eq": ["$p", 0]}, name="c", use="c.yaml"),
    ]
    chosen = select_rule_use(SOURCE, rules, base=tmp_path)
    assert chosen == tmp_path / "specs" / "b.yaml"


def test_select_rule_use_can_return_the_unresolved_name(tmp_path):
    rules = [_rule({"eq": ["$p", 7]}, use="a.yaml")]
    assert select_rule_use(SOURCE, rules, base=tmp_path, resolve_paths=False) == "a.yaml"


def test_select_rule_use_prefers_the_attached_spec_path(tmp_path):
    attached = tmp_path / "elsewhere.yaml"
    rule = _rule({"eq": ["$p", 7]}, use="a.yaml")
    rule["__spec_path__"] = attached
    assert select_rule_use(SOURCE, [rule], base=tmp_path) == attached


def test_select_rule_use_without_a_match_is_none(tmp_path):
    assert select_rule_use(SOURCE, [_rule({"eq": ["$p", 0]})], base=tmp_path) is None
    assert select_rule_use(SOURCE, [], base=tmp_path) is None


def test_select_rule_use_skips_failing_rules_and_non_mappings(tmp_path):
    rules = [
        _rule({"eq": ["$p", 7]}, name="ok", use="ok.yaml"),
        "not a rule",
        _rule({"bogus": ["$p", 1]}, name="broken", use="broken.yaml"),
    ]
    assert select_rule_use(SOURCE, rules, base=tmp_path) == tmp_path / "specs" / "ok.yaml"


def test_resolve_spec_path_forms(tmp_path):
    assert rules_logic._resolve_spec_path("a.yaml", tmp_path) == tmp_path / "specs" / "a.yaml"
    assert rules_logic._resolve_spec_path("specs/a.yaml", tmp_path) == tmp_path / "specs" / "a.yaml"
    absolute = tmp_path / "abs" / "a.yaml"
    assert rules_logic._resolve_spec_path(str(absolute), Path("/unused")) == absolute


# ---------------------------------------------------------------------------
# load_rules
# ---------------------------------------------------------------------------


def _spec_meta(name: str = "info_one") -> dict:
    return {"name": name, "category": "info_spec", "version": "1.0.0", "description": "A test spec."}


def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_load_rules_without_a_rules_folder_is_empty(tmp_path):
    merged = load_rules(tmp_path / "cfg")
    assert merged == {"info_spec": [], "metadata_spec": [], "converter_hook": []}


def test_load_rules_merges_files_and_tags_categories(tmp_path):
    root = tmp_path / "cfg"
    _write(root / "specs" / "info.yaml", {"__meta__": _spec_meta(), "Field": {"const": 1}})
    _write(root / "rules" / "a.yaml", {"info_spec": [{"name": "r1", "use": "specs/info.yaml"}]})
    _write(root / "rules" / "sub" / "b.yaml", {"converter_hook": [{"name": "h1", "use": "somehook"}]})
    merged = load_rules(root, validate=False)
    assert [r["name"] for r in merged["info_spec"]] == ["r1"]
    assert merged["info_spec"][0]["__category__"] == "info_spec"
    assert merged["info_spec"][0]["__spec_path__"] == root / "specs" / "info.yaml"
    assert merged["info_spec"][0]["__transforms__"] == {}
    assert [r["name"] for r in merged["converter_hook"]] == ["h1"]
    assert merged["metadata_spec"] == []


def test_load_rules_rejects_a_rule_whose_spec_is_not_installed(tmp_path):
    root = tmp_path / "cfg"
    _write(root / "rules" / "a.yaml", {"info_spec": [{"name": "r1", "use": "specs/absent.yaml"}]})
    for validate in (False, True):
        with pytest.raises(FileNotFoundError):
            load_rules(root, validate=validate)


def test_load_rules_rejects_a_non_mapping_file(tmp_path):
    root = tmp_path / "cfg"
    _write(root / "rules" / "a.yaml", ["not", "a", "mapping"])
    with pytest.raises(ValueError, match="mapping"):
        load_rules(root, validate=False)


def test_load_rules_rejects_a_category_that_is_not_a_list(tmp_path):
    root = tmp_path / "cfg"
    _write(root / "rules" / "a.yaml", {"converter_hook": {"name": "h", "use": "x"}})
    with pytest.raises(ValueError, match="must be a list"):
        load_rules(root, validate=False)


# ---------------------------------------------------------------------------
# validate_rules
# ---------------------------------------------------------------------------


_WHEN_ONE = {"p": {"sources": [{"file": "method", "key": "Param"}]}}


def test_validate_rules_accepts_default_then_conditional_rules():
    validate_rules({
        "info_spec": [
            {"name": "default", "use": "a.yaml"},
            {"name": "cond", "use": "b.yaml", "when": _WHEN_ONE, "if": {"eq": ["$p", 1]}},
        ]
    })


def test_validate_rules_requires_if_with_when():
    with pytest.raises(ValueError, match="must define 'if'"):
        validate_rules({"info_spec": [{"name": "cond", "use": "b.yaml", "when": _WHEN_ONE}]})


def test_validate_rules_rejects_if_without_when():
    with pytest.raises(Exception):
        validate_rules({"info_spec": [{"name": "cond", "use": "b.yaml", "if": {"always": True}}]})


def test_validate_rules_default_rule_must_come_first():
    cond = {"name": "cond", "use": "b.yaml", "when": _WHEN_ONE, "if": {"eq": ["$p", 1]}}
    with pytest.raises(ValueError, match="first entry"):
        validate_rules({"info_spec": [cond, {"name": "default", "use": "a.yaml"}]})


def test_validate_rules_allows_only_one_default_rule():
    with pytest.raises(ValueError, match="first entry"):
        validate_rules({"info_spec": [{"name": "d1", "use": "a.yaml"}, {"name": "d2", "use": "b.yaml"}]})


def test_validate_rules_schema_errors():
    import jsonschema

    with pytest.raises(jsonschema.ValidationError):
        validate_rules({"info_spec": [{"use": "a.yaml"}]})  # name missing
    with pytest.raises(jsonschema.ValidationError):
        validate_rules({"unknown_category": []})


def test_validate_rules_rejects_a_missing_converter_hook():
    with pytest.raises(ValueError, match="missing hooks"):
        validate_rules({"converter_hook": [{"name": "h", "use": "zqx_no_such_hook"}]})


# ---------------------------------------------------------------------------
# meta validator
# ---------------------------------------------------------------------------


def _meta(**overrides) -> dict:
    meta = {"name": "my_spec", "category": "info_spec", "version": "1.0.0", "description": "A spec."}
    meta.update(overrides)
    return meta


def test_validate_meta_accepts_a_valid_mapping():
    assert validate_meta(_meta()) == []


def test_validate_meta_accepts_authors():
    meta = _meta(authors=[{"name": "A Person", "email": "a@example.org", "affiliations": ["Lab"]}])
    assert validate_meta(meta) == []


def test_validate_meta_reports_errors_without_raising():
    errors = validate_meta({"name": "Bad Name"}, raise_on_error=False)
    assert errors
    assert any("__meta__" in e for e in errors)


def test_validate_meta_raises_by_default():
    with pytest.raises(ValueError, match="Invalid __meta__"):
        validate_meta({"name": "my_spec"})


def test_validate_meta_rejects_a_non_mapping():
    assert validate_meta("text", raise_on_error=False) == ["__meta__: must be an object."]
    with pytest.raises(ValueError):
        validate_meta(["list"])


def test_validate_meta_rejects_a_bad_name():
    assert validate_meta(_meta(name="Not-Python"), raise_on_error=False)
    assert validate_meta(_meta(name="a_b_c_d_e"), raise_on_error=False)  # more than 4 tokens


def test_validate_meta_rejects_unknown_keys_unless_allowed():
    assert validate_meta(_meta(extra_key="x"), raise_on_error=False)
    assert validate_meta(_meta(extra_key="x"), allow_extra_keys=["extra_key"]) == []


def test_validate_meta_rejects_missing_required_fields():
    for key in ("name", "category", "version", "description"):
        meta = _meta()
        meta.pop(key)
        assert validate_meta(meta, raise_on_error=False), key


def test_validate_meta_minimal_fallback_matches_the_rules():
    from brkraw.specs.meta import validator

    assert validator._validate_meta_minimal(_meta()) == []
    assert validator._validate_meta_minimal(_meta(name="Bad Name"))
    assert validator._validate_meta_minimal(_meta(authors=[]))
    assert validator._validate_meta_minimal(_meta(authors=[{"name": "A", "unexpected": 1}]))
    assert validator._validate_meta_minimal(_meta(doi=5))
    assert validator._validate_meta_minimal(_meta(extra="x"))
    assert validator._validate_meta_minimal(_meta(extra="x"), allow_extra_keys=["extra"]) == []
