from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import pytest
import yaml

import brkraw
from brkraw.specs.remapper import clear_spec_cache, load_spec, validate_spec
from brkraw.specs.remapper import logic as remap_logic
from brkraw.specs.remapper import validator as remap_validator
from tests.helpers import make_synthetic_study

_META = {"name": "cachetest", "category": "info_spec", "version": "0", "description": "Cache test."}


@pytest.fixture(autouse=True)
def _clear():
    clear_spec_cache()
    yield
    clear_spec_cache()


def _write(path, extra=None):
    spec = {"__meta__": dict(_META), "Field": {"sources": [{"file": "method", "key": "P"}]}}
    if extra:
        spec.update(extra)
    path.write_text(yaml.safe_dump(spec), encoding="utf-8")
    return path


def _count_yaml(monkeypatch):
    calls = []
    real = yaml.safe_load
    real_read = Path.read_text
    last = {}

    def read_text(self, *a, **k):
        last["path"] = str(self)
        return real_read(self, *a, **k)

    def counting(stream, *a, **k):
        caller = sys._getframe(1).f_code.co_filename.replace("\\", "/")
        if caller.endswith("core/config.py"):
            return real(stream, *a, **k)  # user config, not a spec, rule or schema
        name = getattr(stream, "name", None)
        # one entry per (parsing module, file): a file may be read by two loaders, each once
        calls.append((caller.rsplit("/", 1)[-1], str(name) if name else last.get("path")))
        return real(stream, *a, **k)

    monkeypatch.setattr(Path, "read_text", read_text)
    monkeypatch.setattr(yaml, "safe_load", counting)
    return calls


def test_same_spec_parsed_and_validated_once(tmp_path, monkeypatch):
    path = _write(tmp_path / "s.yaml")
    calls = _count_yaml(monkeypatch)
    runs = []
    real = remap_validator._run_validation
    monkeypatch.setattr(remap_validator, "_run_validation", lambda *a: runs.append(1) or real(*a))
    for _ in range(5):
        spec, _t = load_spec(path, validate=True)
        assert "Field" in spec
    assert len(calls) == 1
    assert len(runs) == 1


def test_changed_file_is_parsed_again(tmp_path, monkeypatch):
    path = _write(tmp_path / "s.yaml")
    calls = _count_yaml(monkeypatch)
    load_spec(path)
    _write(path, {"Other": {"const": 1}})
    spec, _t = load_spec(path)
    assert "Other" in spec
    assert len(calls) == 2


def test_changed_include_is_parsed_again(tmp_path):
    inc = _write(tmp_path / "inc.yaml")
    main = tmp_path / "main.yaml"
    main.write_text(yaml.safe_dump({"__meta__": {**_META, "include": "inc.yaml"}}), encoding="utf-8")
    spec, _t = load_spec(main)
    assert "Other" not in spec
    _write(inc, {"Other": {"const": 1}})
    spec, _t = load_spec(main)
    assert "Other" in spec


def test_mutating_result_does_not_leak(tmp_path):
    path = _write(tmp_path / "s.yaml")
    first, _t = load_spec(path)
    first["Field"]["sources"].append("junk")
    first["__meta__"]["name"] = "mutated"
    second, _t = load_spec(path)
    assert second["Field"]["sources"] == [{"file": "method", "key": "P"}]
    assert second["__meta__"]["name"] == "cachetest"


def test_invalid_spec_raises_every_time(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump({"__meta__": dict(_META), "Field": {"sources": "nope"}}), encoding="utf-8")
    for _ in range(3):
        with pytest.raises(ValueError):
            load_spec(path, validate=True)
        assert validate_spec({"Field": {"sources": "nope"}}, raise_on_error=False)


def test_transforms_cached_and_new_dict(tmp_path, monkeypatch):
    tr = tmp_path / "t.py"
    tr.write_text("def up(x):\n    return x\n", encoding="utf-8")
    path = _write(tmp_path / "s.yaml")
    spec = yaml.safe_load(path.read_text())
    spec["__meta__"]["transforms_source"] = "t.py"
    path.write_text(yaml.safe_dump(spec), encoding="utf-8")
    runs = []
    real = remap_logic._load_transforms_from_source
    monkeypatch.setattr(remap_logic, "_load_transforms_from_source", lambda s: runs.append(1) or real(s))
    _s, t1 = load_spec(path)
    t1["extra"] = 1
    _s, t2 = load_spec(path)
    assert "extra" not in t2 and "up" in t2
    assert len(runs) == 1


def test_info_scan_parses_each_spec_once(tmp_path, monkeypatch):
    scans = {i: "FLASH" for i in range(1, 21)}
    study = make_synthetic_study(tmp_path / "study", scans=scans)
    loader = brkraw.load(str(study))

    clear_spec_cache()
    calls = _count_yaml(monkeypatch)
    loader.info(scope="scan", scan_id=1, as_dict=True)
    one_scan = len(calls)

    clear_spec_cache()
    calls.clear()
    cached = [loader.info(scope="scan", scan_id=sid, as_dict=True) for sid in scans]
    assert len(calls) == one_scan, (len(calls), one_scan)  # no per-scan growth
    assert calls and max(Counter(calls).values()) == 1, Counter(calls)

    reference = []
    for sid in scans:
        clear_spec_cache()
        reference.append(loader.info(scope="scan", scan_id=sid, as_dict=True))
    assert cached == reference


def test_unfingerprintable_spec_validates_without_cache(monkeypatch):
    assert remap_validator._validation_key({"x": object()}, None) is None
    spec = {1: "a", "b": 2}  # mixed key types: sort_keys json fails
    assert remap_validator._validation_key(spec, None) is None
    runs = []
    real = remap_validator._run_validation
    monkeypatch.setattr(remap_validator, "_run_validation", lambda *a: runs.append(1) or real(*a))
    validate_spec(spec, raise_on_error=False)
    validate_spec(spec, raise_on_error=False)
    assert len(runs) == 2
