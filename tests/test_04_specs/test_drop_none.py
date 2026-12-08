from __future__ import annotations

import json
from pathlib import Path

from brkraw.specs.remapper import drop_none


def test_drop_none_recursive_keeps_falsy() -> None:
    src = {"a": None, "b": "", "c": 0, "d": False, "e": [], "f": {"g": None, "h": 1}}
    assert drop_none(src) == {"b": "", "c": 0, "d": False, "e": [], "f": {"h": 1}}
    assert src["a"] is None  # input untouched


def test_drop_none_lists_keep_items() -> None:
    assert drop_none({"l": [None, 1, {"x": None, "y": 2}]}) == {"l": [None, 1, {"y": 2}]}


def test_write_sidecar_drops_none(tmp_path: Path) -> None:
    from brkraw.cli.commands.convert import _write_sidecar

    _write_sidecar(tmp_path / "sub.nii.gz", {"A": None, "B": 0, "N": {"C": None, "D": ""}})
    data = json.loads((tmp_path / "sub.json").read_text(encoding="utf-8"))
    assert data == {"B": 0, "N": {"D": ""}}
