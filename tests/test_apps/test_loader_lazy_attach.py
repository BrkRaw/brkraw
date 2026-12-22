"""BrukerLoader opens a study without resolving image/affine info (office#379 F6).
Synthetic data only."""
from __future__ import annotations

import numpy as np
import pytest

import brkraw
from brkraw.apps.loader import helper
from brkraw.resolver import affine as affine_resolver
from brkraw.resolver import image as image_resolver

from tests.helpers import make_synthetic_study

SCANS = {3: "EPI", 5: "T2_TurboRARE", 8: "FieldMap"}
FRAMES = {3: [("FG_CYCLE", 3)], 8: [("FG_ECHO", 2), ("FG_CYCLE", 2)]}


@pytest.fixture
def study(tmp_path):
    return make_synthetic_study(
        tmp_path / "data" / "20240101_mouse01", pv="360.3.3", scans=SCANS, frames=FRAMES
    )


def _eager(loader):
    """Resolve every scan the way construction used to."""
    for sid in SCANS:
        helper.resolve_data_and_affine(loader.get_scan(sid))
    return loader


def test_construction_resolves_nothing(study, monkeypatch):
    calls = []
    orig_image, orig_affine = image_resolver.resolve, affine_resolver.resolve
    monkeypatch.setattr(helper, "resolve_data_and_affine", lambda *a, **k: calls.append(("eager", a)))
    monkeypatch.setattr(
        image_resolver, "resolve", lambda scan, rid, **k: calls.append(("image", scan.scan_id, rid)) or orig_image(scan, rid, **k)
    )
    monkeypatch.setattr(
        affine_resolver, "resolve", lambda scan, rid, **k: calls.append(("affine", scan.scan_id, rid)) or orig_affine(scan, rid, **k)
    )
    loader = brkraw.load(str(study))
    assert calls == []
    assert callable(loader.get_scan(3).get_fid)

    assert loader.get_scan(5).image_info.get(1) is not None
    assert {c[1] for c in calls} == {5}
    assert {c[0] for c in calls} == {"image", "affine"}
    n = len(calls)
    assert loader.get_scan(5).affine_info[1] is not None
    assert loader.get_scan(5).image_info[1] is not None
    assert len(calls) == n  # cached on the scan


def test_results_equal_eager(study):
    lazy = brkraw.load(str(study))
    eager = _eager(brkraw.load(str(study)))
    for sid in SCANS:
        a = np.asarray(lazy.get_dataobj(sid, 1))
        b = np.asarray(eager.get_dataobj(sid, 1))
        assert a.dtype == b.dtype and np.array_equal(a, b)
        assert np.array_equal(np.asarray(lazy.get_affine(sid, 1)), np.asarray(eager.get_affine(sid, 1)))
        assert lazy.get_scan(sid).affine_info.keys() == eager.get_scan(sid).affine_info.keys()
        li, ei = lazy.get_scan(sid).image_info[1], eager.get_scan(sid).image_info[1]
        assert {k: v for k, v in li.items() if k != "dataobj"}.keys() == {
            k: v for k, v in ei.items() if k != "dataobj"
        }.keys()
        assert li["num_cycles"] == ei["num_cycles"]
    if _has_as_dict(lazy):
        assert _deep_equal(lazy.info(as_dict=True), eager.info(as_dict=True))


def _deep_equal(a, b):
    # numpy-aware recursive equality (info dicts hold arrays)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_deep_equal(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_deep_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        return np.array_equal(np.asarray(a), np.asarray(b))
    return a == b


def _has_as_dict(loader):
    import inspect

    return "as_dict" in inspect.signature(loader.info).parameters


def test_convert_equals_eager(study, tmp_path):
    lazy = brkraw.load(str(study))
    eager = _eager(brkraw.load(str(study)))
    for sid in SCANS:
        a = lazy.get_nifti1image(sid, 1)
        b = eager.get_nifti1image(sid, 1)
        a = a[0] if isinstance(a, (list, tuple)) else a
        b = b[0] if isinstance(b, (list, tuple)) else b
        assert np.array_equal(np.asarray(a.dataobj), np.asarray(b.dataobj))
        assert np.array_equal(a.affine, b.affine)


def test_info_dict_semantics(study):
    loader = brkraw.load(str(study))
    scan = loader.get_scan(3)
    assert isinstance(scan.image_info, dict)
    assert 1 in scan.image_info
    assert 99 not in scan.image_info
    assert scan.image_info.get(99) is None
    assert list(scan.affine_info.keys()) == [1]
    scan.image_info[1] = None
    assert scan.image_info[1] is None

def test_loader_get_nifti1image_single_pack_matches_scan(study):
    """Regression: a single-pack scan (ndarray dataobj/affine) through
    BrukerLoader.get_nifti1image equals the scan-level call."""
    loader = brkraw.load(str(study))
    scan = loader.get_scan(5)
    dataobj = scan.get_dataobj(1)
    affine = scan.get_affine(1, space="subject_ras")
    assert not isinstance(dataobj, tuple)
    direct = scan.get_nifti1image(1, (dataobj,), (affine,))
    via = loader.get_nifti1image(5, 1)
    direct = direct[0] if isinstance(direct, (list, tuple)) else direct
    via = via[0] if isinstance(via, (list, tuple)) else via
    assert np.array_equal(np.asarray(via.dataobj), np.asarray(direct.dataobj))
    assert np.array_equal(via.affine, direct.affine)


# Readers of scan.image_info/affine_info resolve per reco on first access (see notes/perf/F6-lazy-attach.md).


def _spy_resolvers(monkeypatch):
    calls = []
    orig_image, orig_affine = image_resolver.resolve, affine_resolver.resolve
    monkeypatch.setattr(
        image_resolver, "resolve", lambda scan, rid, **k: calls.append(("image", scan.scan_id, rid)) or orig_image(scan, rid, **k)
    )
    monkeypatch.setattr(
        affine_resolver, "resolve", lambda scan, rid, **k: calls.append(("affine", scan.scan_id, rid)) or orig_affine(scan, rid, **k)
    )
    return calls


def test_info_resolves_only_what_it_prints_once(study, monkeypatch):
    """Spec item 3: info() on a multi-scan study resolves image/affine info
    for no scan outside the requested ones, and each (kind, scan, reco) once."""
    calls = _spy_resolvers(monkeypatch)
    loader = brkraw.load(str(study))
    assert calls == []
    loader.info(scope="scan", scan_id=[5], as_dict=True)
    assert {c[1] for c in calls} <= {5}
    assert len(calls) == len(set(calls))
    n = len(calls)
    loader.info(scope="scan", scan_id=[5], as_dict=True)
    assert len(calls) == n  # cached on the scan, no second resolution

    loader.info(as_dict=True)
    assert {c[1] for c in calls} <= set(SCANS)
    assert len(calls) == len(set(calls))  # still once per scan/reco


def test_parameter_files_parsed_once_per_process(study, monkeypatch):
    """Spec item 3: each parameter file is parsed at most once across
    construction + info() (+ lazy resolution)."""
    from brkraw.core import parameters

    from brkraw.dataclasses import node as node_mod

    parsed = []
    current = {"path": None}
    orig_entry = node_mod.DatasetNode._resolve_entry
    orig_init = parameters.Parameters.__init__

    def entry_spy(self, relpath):
        current["path"] = relpath
        return orig_entry(self, relpath)

    def init_spy(self, source, *a, **k):
        parsed.append(current["path"])
        return orig_init(self, source, *a, **k)

    monkeypatch.setattr(node_mod.DatasetNode, "_resolve_entry", entry_spy)
    monkeypatch.setattr(parameters.Parameters, "__init__", init_spy)
    loader = brkraw.load(str(study))
    loader.info(as_dict=True)
    for sid in SCANS:
        loader.get_scan(sid).image_info  # noqa: B018
    assert parsed, "spy saw no parse"
    dup = {p for p in parsed if parsed.count(p) > 1}
    assert not dup, f"parsed more than once: {sorted(dup)}"
