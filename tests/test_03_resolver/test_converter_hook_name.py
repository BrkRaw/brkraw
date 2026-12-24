"""The public question "which converter hook does this scan use". Synthetic
data only; the installed hooks are replaced by fake entry points."""
from __future__ import annotations

import logging

import numpy as np
import pytest

import brkraw
from brkraw import api
from brkraw.specs.hook import logic as hook_logic

from tests.helpers import make_synthetic_study


def _get_affine(scan, reco_id=None, **kwargs):
    return np.eye(4)


class _EntryPoint:
    def load(self):
        return {"get_affine": _get_affine}


@pytest.fixture(autouse=True)
def _installed_hooks(monkeypatch):
    """Only the hooks "low" and "high" are installed."""
    monkeypatch.setattr(
        hook_logic, "list_entry_points",
        lambda group, name: [_EntryPoint()] if name in ("low", "high") else [])


def _write_rules(root, *rules):
    """Write converter hook rules given as (use, priority) pairs."""
    path = root / "rules" / "hooks.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["converter_hook:"]
    for use, priority in rules:
        lines += [f"  - name: rule-{use}", f"    use: {use}", f"    priority: {priority}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _loader(tmp_path):
    return brkraw.load(str(make_synthetic_study(tmp_path / "s", scans={3: "RARE"})))


def test_name_of_the_highest_priority_rule_before_and_after_resolving(tmp_path, monkeypatch):
    root = tmp_path / "conf"
    _write_rules(root, ("high", 10), ("low", 1))
    monkeypatch.setenv("BRKRAW_CONFIG_HOME", str(root))
    loader = _loader(tmp_path)
    scan = loader.get_scan(3)
    before = dict(vars(scan))

    assert api.converter_hook_name(scan, root=root) == "high"
    assert vars(scan) == before  # asking applies nothing

    loader.get_affine(3)
    assert scan._converter_hook_name == "high"
    assert api.converter_hook_name(scan) == "high"


def test_default_root_is_used_when_none_is_given(tmp_path, monkeypatch):
    root = tmp_path / "conf"
    _write_rules(root, ("low", 0))
    monkeypatch.setenv("BRKRAW_CONFIG_HOME", str(root))
    assert api.converter_hook_name(_loader(tmp_path).get_scan(3)) == "low"


def test_none_without_a_rule(tmp_path):
    scan = _loader(tmp_path).get_scan(3)
    assert api.converter_hook_name(scan, root=tmp_path / "empty") is None


def test_missing_hook_gives_none_and_only_resolving_warns(tmp_path, monkeypatch, caplog):
    root = tmp_path / "conf"
    _write_rules(root, ("absent", 0))
    monkeypatch.setenv("BRKRAW_CONFIG_HOME", str(root))
    loader = _loader(tmp_path)
    scan = loader.get_scan(3)

    def warnings():
        return [r for r in caplog.records
                if r.levelno >= logging.WARNING and "not available" in r.getMessage()]

    with caplog.at_level(logging.WARNING):
        assert api.converter_hook_name(scan) is None
        assert warnings() == []
        loader.get_affine(3)
        assert api.converter_hook_name(scan) is None
    assert len(warnings()) == 1
