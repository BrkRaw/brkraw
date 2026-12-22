# Handoff report (spec item 2), checked against base fa74cb9 src/brkraw/apps/loader/helper.py:
# - apply_converter_hook bound the hook get_dataobj with MethodType(plugin["get_dataobj"], scan) (line 1696),
#   so a selection reached it only if the caller passed it.
# - convert filtered kwargs by the callee signature via _filter_read_kwargs (called at 1303 for get_dataobj,
#   defined at 1534): axis/frames reached a hook only if it named them or took **kwargs; otherwise the
#   selection was dropped while scale_frames still used it.
# - No test pinned the old behaviour; the tests below pin the new behaviour.
"""Hook ``frame_range`` declaration, frame selection to hooks and public ``raw_layout`` (office#386 V1).

Synthetic data only.
"""
from __future__ import annotations

import logging

import numpy as np
import pytest

import brkraw
from brkraw.apps.loader import helper
from brkraw.resolver import image as image_resolver

from tests.helpers import make_synthetic_study, zip_synthetic_study


def _study(tmp_path, slopes=None, cycles=4):
    kwargs = {"slopes": {5: slopes}} if slopes else {}
    return make_synthetic_study(
        tmp_path / "s", pv="360.3.3", scans={5: "EPI"}, frames={5: [("FG_CYCLE", cycles)]}, **kwargs
    )


def _core_hook(calls, **flags):
    def get_dataobj(scan, reco_id=None, **kwargs):
        calls.append(dict(kwargs))
        return helper.get_dataobj(scan, reco_id)

    return {"get_dataobj": get_dataobj, **flags}


def _bind(loader, hook):
    scan = loader.get_scan(5)
    helper.apply_converter_hook(scan, hook)
    return scan


def test_supports_frame_range_no_hook_without_and_with(tmp_path):
    loader = brkraw.load(str(_study(tmp_path)))
    scan = loader.get_scan(5)
    assert helper.supports_frame_range(scan) is True
    helper.apply_converter_hook(scan, _core_hook([]))
    assert helper.supports_frame_range(scan) is False
    helper.apply_converter_hook(scan, _core_hook([], frame_range=False))
    assert helper.supports_frame_range(scan) is False
    helper.apply_converter_hook(scan, _core_hook([], frame_range=True))
    assert helper.supports_frame_range(scan) is True


def test_supports_frame_range_hook_without_get_dataobj(tmp_path):
    loader = brkraw.load(str(_study(tmp_path)))
    scan = loader.get_scan(5)
    helper.apply_converter_hook(scan, {})
    assert helper.supports_frame_range(scan) is True


def test_frame_range_flag_must_be_bool(tmp_path):
    scan = brkraw.load(str(_study(tmp_path))).get_scan(5)
    with pytest.raises(ValueError):
        helper.apply_converter_hook(scan, _core_hook([], frame_range="yes"))


def test_hook_with_frame_range_gets_the_selection_unchanged(tmp_path):
    st = _study(tmp_path)
    full = np.asarray(brkraw.load(str(st)).get_dataobj(5, 1))
    calls = []
    scan = _bind(brkraw.load(str(st)), _core_hook(calls, frame_range=True))
    out = scan.get_dataobj(1, axis="cycle", frames=[0, 2])
    assert calls == [{"axis": "cycle", "frames": [0, 2]}]
    # the hook is responsible for the cut: core returns what it returned (the full series here)
    assert np.array_equal(out, full)


def test_hook_without_frame_range_gets_no_selection_and_core_cuts(tmp_path, caplog):
    st = _study(tmp_path)
    full = np.asarray(brkraw.load(str(st)).get_dataobj(5, 1))
    calls = []
    scan = _bind(brkraw.load(str(st)), _core_hook(calls))
    with caplog.at_level(logging.DEBUG, logger="brkraw.apps.loader.helper"):
        out = scan.get_dataobj(1, axis="cycle", frames=[0, 2])
        out2 = scan.get_dataobj(1, axis="cycle", frames=1)
    assert calls == [{}, {}]
    assert np.array_equal(out, full[..., [0, 2]])
    assert np.array_equal(out2, full[..., 1])
    assert sum("has no frame_range" in r.getMessage() for r in caplog.records) == 1
    assert np.array_equal(scan.get_dataobj(1), full)
    assert calls[-1] == {}


def test_hook_without_frame_range_legacy_cycle_args_and_slice(tmp_path):
    st = _study(tmp_path)
    full = np.asarray(brkraw.load(str(st)).get_dataobj(5, 1))
    scan = _bind(brkraw.load(str(st)), _core_hook([]))
    assert np.array_equal(scan.get_dataobj(1, axis="cycle", frames="1:3"), full[..., 1:3])
    out = scan.get_dataobj(1, cycle_index=1, cycle_count=2)
    assert np.array_equal(out, full[..., 1:3])


def test_convert_selection_reaches_hook_without_named_params(tmp_path):
    st = _study(tmp_path)
    calls = []

    def get_dataobj(scan, reco_id=None):
        calls.append("called")
        return helper.get_dataobj(scan, reco_id)

    loader = brkraw.load(str(st))
    _bind(loader, {"get_dataobj": get_dataobj})
    img = loader.convert(5, reco_id=1, axis="cycle", frames=[0, 2])
    ref = brkraw.load(str(st)).convert(5, reco_id=1, axis="cycle", frames=[0, 2])
    assert calls == ["called"]
    assert img.shape == ref.shape
    assert np.array_equal(np.asarray(img.dataobj), np.asarray(ref.dataobj))


def test_plain_scan_selection_unchanged(tmp_path):
    st = _study(tmp_path)
    loader = brkraw.load(str(st))
    full = np.asarray(loader.get_dataobj(5, 1))
    assert np.array_equal(loader.get_dataobj(5, 1, axis="cycle", frames=[3, 1]), full[..., [3, 1]])


# ---------------------------------------------------------------------------
# raw_layout
# ---------------------------------------------------------------------------


def test_raw_layout_is_public():
    from brkraw import api

    assert api.raw_layout is image_resolver.raw_layout
    assert api.supports_frame_range is helper.supports_frame_range
    assert "raw_layout" in api.__all__ and "supports_frame_range" in api.__all__


def test_raw_layout_int16_single_frame(tmp_path):
    st = make_synthetic_study(tmp_path / "s", pv="360.3.3", scans={1: "FLASH"})
    scan = brkraw.load(str(st)).get_scan(1)
    lay = image_resolver.raw_layout(scan, 1)
    assert lay["dtype"] == "<i2"
    assert lay["order"] == "F" and lay["offset"] == 0 and lay["source"] == "2dseq"
    assert lay["frame_axis"] is None and lay["num_frames"] == 1
    assert lay["bytes_per_frame"] == int(np.prod(lay["shape"])) * 2
    assert lay["source_member"] is None
    path = lay["source_path"]
    assert path.endswith("2dseq") and path.startswith("/")
    import os

    assert lay["source_size"] == os.stat(path).st_size == lay["bytes_per_frame"]
    assert lay["source_mtime_ns"] == os.stat(path).st_mtime_ns
    mm = np.memmap(path, dtype=lay["dtype"], mode="r", offset=lay["offset"], shape=tuple(lay["shape"]), order=lay["order"])
    raw = np.asarray(brkraw.load(str(st)).get_dataobj(1, 1))
    assert np.array_equal(np.squeeze(np.asarray(mm)), np.squeeze(raw))


def test_raw_layout_multi_frame_per_frame_slope(tmp_path):
    slopes = [1.0, 2.0, 3.0, 4.0]
    st = _study(tmp_path, slopes=slopes, cycles=4)
    loader = brkraw.load(str(st))
    scan = loader.get_scan(5)
    lay = image_resolver.raw_layout(scan)
    assert lay["frame_axis"] == 3 and lay["shape"][3] == 4
    assert lay["num_frames"] == 4
    assert lay["slope"] == slopes
    assert lay["offset_value"] == [0.0] * 4
    assert lay["bytes_per_frame"] * 4 == lay["source_size"]
    mm = np.memmap(lay["source_path"], dtype=lay["dtype"], mode="r", offset=lay["offset"],
                   shape=tuple(lay["shape"]), order=lay["order"])
    raw = np.asarray(loader.get_dataobj(5, 1))
    assert np.array_equal(np.asarray(mm), raw)
    scaled = np.asarray(mm, dtype=float) * np.asarray(lay["slope"]) + np.asarray(lay["offset_value"])
    ref = brkraw.load(str(st)).convert(5, reco_id=1)
    assert np.allclose(np.asarray(ref.get_fdata()), scaled)
    for k in range(4):
        sel = np.take(np.asarray(mm), k, axis=lay["frame_axis"])
        assert np.array_equal(sel, np.take(raw, k, axis=-1))


def test_raw_layout_zip_study(tmp_path):
    st = _study(tmp_path, slopes=[1.0, 2.0, 3.0, 4.0])
    zipped = zip_synthetic_study(st, tmp_path / "study.zip")
    plain = image_resolver.raw_layout(brkraw.load(str(st)).get_scan(5), 1)
    lay = image_resolver.raw_layout(brkraw.load(str(zipped)).get_scan(5), 1)
    assert lay["source_path"] is None
    assert lay["source_member"].endswith("5/pdata/1/2dseq")
    for key in ("dtype", "shape", "order", "offset", "frame_axis", "num_frames", "bytes_per_frame",
                "slope", "offset_value", "source"):
        assert lay[key] == plain[key]
    import os
    import zipfile

    assert lay["source_size"] == os.stat(zipped).st_size
    assert lay["source_mtime_ns"] == os.stat(zipped).st_mtime_ns
    with zipfile.ZipFile(zipped) as zf:
        info = zf.getinfo(lay["source_member"])
    assert lay["source_member_crc"] == info.CRC and lay["source_member_size"] == info.file_size
