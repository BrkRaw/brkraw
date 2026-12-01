"""Direct tests for the resolver modules fid, shape and datatype (synthetic data only)."""
from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
import pytest

import brkraw
from brkraw.resolver import datatype, fid, shape

from tests.helpers import make_synthetic_study


def _add_acqp(study: Path, scan_id: int, *, byte_order: str = "little", word_size: str = "_16_BIT") -> None:
    """The synthetic acqp has no BYTORDA/ACQ_word_size; add them before the END line."""
    path = study / str(scan_id) / "acqp"
    text = path.read_text(encoding="utf-8")
    extra = f"##$BYTORDA={byte_order}\n##$ACQ_word_size={word_size}\n"
    path.write_text(text.replace("##END=", extra + "##END="), encoding="utf-8")


def _scan(tmp_path: Path, *, scan_id: int = 3, **kwargs):
    study = make_synthetic_study(tmp_path / "s", scans={scan_id: "RARE"}, **kwargs)
    _add_acqp(study, scan_id)
    return study, brkraw.load(str(study)).get_scan(scan_id)


# ---------------------------------------------------------------------------
# datatype
# ---------------------------------------------------------------------------


def test_get_dtype_combines_byte_order_and_word_type():
    assert datatype._get_dtype("littleEndian", "_16BIT_SGN_INT") == np.dtype("<h")
    assert datatype._get_dtype("bigEndian", "_32BIT_SGN_INT") == np.dtype(">i")
    assert datatype._get_dtype("littleEndian", "_32BIT_FLOAT") == np.dtype("<f")
    assert datatype._get_dtype("littleEndian", "_8BIT_UNSGN_INT") == np.dtype("<B")


def test_get_dtype_rejects_unknown_values():
    with pytest.raises(ValueError, match="byte order"):
        datatype._get_dtype("middleEndian", "_16BIT_SGN_INT")
    with pytest.raises(ValueError, match="word type"):
        datatype._get_dtype("littleEndian", "_12BIT_SGN_INT")


def test_resolve_rejects_other_objects():
    with pytest.raises(TypeError):
        datatype.resolve(object())


def test_resolve_reco_reads_visu_pars(tmp_path):
    study = make_synthetic_study(tmp_path / "s", scans={3: "RARE"})
    reco = brkraw.load(str(study)).get_scan(3).avail[1]
    result = datatype.resolve(reco)
    assert result["dtype"] == np.dtype("<h")
    assert result["slope"] is None
    assert result["offset"] is None


def test_resolve_reco_returns_slope_and_offset(tmp_path):
    study = make_synthetic_study(tmp_path / "s", scans={5: "EPI"}, slopes={5: [2.0]}, offsets={5: [0.5]})
    reco = brkraw.load(str(study)).get_scan(5).avail[1]
    result = datatype.resolve(reco)
    assert np.allclose(np.asarray(result["slope"], dtype=float), [2.0])
    assert np.allclose(np.asarray(result["offset"], dtype=float), [0.5])


def test_resolve_scan_reads_acqp(tmp_path):
    _, scan = _scan(tmp_path)
    assert datatype.resolve(scan)["dtype"] == np.dtype("<h")


def test_resolve_scan_big_endian_32bit(tmp_path):
    study = make_synthetic_study(tmp_path / "s", scans={3: "RARE"})
    _add_acqp(study, 3, byte_order="big", word_size="_32_BIT")
    scan = brkraw.load(str(study)).get_scan(3)
    assert datatype.resolve(scan)["dtype"] == np.dtype(">i")


def test_resolve_scan_unsupported_word_size(tmp_path):
    study = make_synthetic_study(tmp_path / "s", scans={3: "RARE"})
    _add_acqp(study, 3, word_size="_12_BIT")
    scan = brkraw.load(str(study)).get_scan(3)
    with pytest.raises(ValueError, match="word type"):
        datatype.resolve(scan)


def _missing(obj, basename):
    raise FileNotFoundError(basename)


def test_resolve_scan_without_acqp_is_none(tmp_path, monkeypatch):
    _, scan = _scan(tmp_path)
    monkeypatch.setattr(datatype, "get_file", _missing)
    assert datatype.resolve(scan) is None


def test_resolve_reco_without_visu_pars_is_none(tmp_path, monkeypatch):
    study = make_synthetic_study(tmp_path / "s", scans={3: "RARE"})
    reco = brkraw.load(str(study)).get_scan(3).avail[1]
    monkeypatch.setattr(datatype, "get_file", _missing)
    assert datatype.resolve(reco) is None


# ---------------------------------------------------------------------------
# fid
# ---------------------------------------------------------------------------


def _write_fid(study: Path, scan_id: int, values) -> None:
    (study / str(scan_id) / "fid").write_bytes(struct.pack(f"<{len(values)}h", *values))


def test_get_fid_finds_the_fid_file(tmp_path):
    _, scan = _scan(tmp_path)
    assert fid.get_fid(scan).name == "fid"


def test_get_fid_without_a_candidate_is_none(tmp_path):
    study, _ = _scan(tmp_path)
    (study / "3" / "fid").unlink()
    scan = brkraw.load(str(study)).get_scan(3)
    assert fid.get_fid(scan) is None
    assert fid.resolve(scan) is None


def test_get_fid_warns_on_several_candidates(tmp_path):
    study, _ = _scan(tmp_path)
    (study / "3" / "rawdata.job0").write_bytes(b"\x00" * 8)
    scan = brkraw.load(str(study)).get_scan(3)
    with pytest.warns(UserWarning, match="Multiple FID"):
        assert fid.get_fid(scan) is not None


def test_resolve_returns_complex_samples(tmp_path):
    study, _ = _scan(tmp_path)
    _write_fid(study, 3, list(range(8)))
    scan = brkraw.load(str(study)).get_scan(3)
    data = fid.resolve(scan)
    assert data.shape == (4,)
    assert np.iscomplexobj(data)
    assert np.allclose(data, [0 + 1j, 2 + 3j, 4 + 5j, 6 + 7j])


def test_resolve_as_complex_false_returns_raw_values(tmp_path):
    study, _ = _scan(tmp_path)
    _write_fid(study, 3, list(range(8)))
    scan = brkraw.load(str(study)).get_scan(3)
    data = fid.resolve(scan, as_complex=False)
    assert data.dtype == np.dtype("<h")
    assert data.tolist() == list(range(8))


def test_resolve_partial_read_uses_byte_offsets(tmp_path):
    study, _ = _scan(tmp_path)
    _write_fid(study, 3, list(range(8)))
    scan = brkraw.load(str(study)).get_scan(3)
    data = fid.resolve(scan, buffer_start=4, buffer_size=8, as_complex=False)
    assert data.tolist() == [2, 3, 4, 5]


def test_resolve_rejects_negative_offsets(tmp_path):
    study, _ = _scan(tmp_path)
    _write_fid(study, 3, list(range(8)))
    scan = brkraw.load(str(study)).get_scan(3)
    with pytest.raises(ValueError, match="non-negative"):
        fid.resolve(scan, buffer_start=-1)
    with pytest.raises(ValueError, match="non-negative"):
        fid.resolve(scan, buffer_size=-2)


def test_resolve_odd_sample_count_cannot_form_complex_pairs(tmp_path):
    study, _ = _scan(tmp_path)
    _write_fid(study, 3, list(range(8)))
    scan = brkraw.load(str(study)).get_scan(3)
    with pytest.raises(ValueError, match="even"):
        fid.resolve(scan, buffer_size=6)
    assert fid.resolve(scan, buffer_size=6, as_complex=False).shape == (3,)


def test_resolve_without_dtype_metadata_is_none(tmp_path, monkeypatch):
    _, scan = _scan(tmp_path)
    monkeypatch.setattr(fid, "datatype_resolver", lambda obj: None)
    assert fid.resolve(scan) is None
    monkeypatch.setattr(fid, "datatype_resolver", lambda obj: {"slope": None})
    assert fid.resolve(scan) is None


# ---------------------------------------------------------------------------
# shape: the pieces on plain mappings
# ---------------------------------------------------------------------------


def test_resolve_image_info_converts_arrays_and_computes_resolution():
    visu = {
        "VisuCoreDim": 2,
        "VisuCoreDimDesc": np.array(["spatial", "spatial"]),
        "VisuCoreExtent": np.array([20.0, 40.0]),
        "VisuCoreSize": np.array([4, 8]),
    }
    info = shape.resolve_image_info(visu)
    assert info == {
        "dim": 2,
        "dim_desc": ["spatial", "spatial"],
        "fov": [20.0, 40.0],
        "shape": [4, 8],
        "resol": [5.0, 5.0],
        "unit": "mm",
    }


def test_resolve_image_info_with_missing_values():
    info = shape.resolve_image_info({})
    assert info["dim"] is None
    assert info["shape"] is None
    assert info["resol"] is None
    assert info["unit"] == "mm"


def test_resolve_frame_group_without_description_is_none():
    assert shape.resolve_frame_group({}) is None
    assert shape.resolve_frame_group({"VisuFGOrderDescDim": 1}) is None


def test_resolve_frame_group_parses_two_groups():
    visu = {
        "VisuFGOrderDescDim": 2,
        "VisuFGOrderDesc": [(5, "FG_SLICE", "<>", 0, 0), (3, "FG_CYCLE", "<cycle note>", 0, 1)],
        "VisuGroupDepVals": [[1.0, 2.0, 3.0]],
        "VisuCoreFrameType": np.array(["MAGNITUDE_IMAGE"] * 15),
    }
    fg = shape.resolve_frame_group(visu)
    assert fg["id"] == ["FG_SLICE", "FG_CYCLE"]
    assert fg["shape"] == [5, 3]
    assert fg["size"] == 15
    assert fg["comments"] == ["", "cycle note"]
    assert fg["dependent_vals"] == [[], [[1.0, 2.0, 3.0]]]
    assert fg["type"] == ["MAGNITUDE_IMAGE"] * 15


def test_resolve_frame_group_accepts_a_single_entry():
    visu = {"VisuFGOrderDescDim": 1, "VisuFGOrderDesc": (4, "FG_ECHO", "<>", 0, 0)}
    fg = shape.resolve_frame_group(visu)
    assert fg["id"] == ["FG_ECHO"]
    assert fg["shape"] == [4]
    assert fg["size"] == 4


def test_resolve_frame_group_rejects_a_bad_description():
    with pytest.raises(TypeError):
        shape.resolve_frame_group({"VisuFGOrderDescDim": 1, "VisuFGOrderDesc": "oops"})


def test_resolve_cycle_uses_the_cycle_group():
    fg = {"id": ["FG_SLICE", "FG_CYCLE"], "shape": [5, 3]}
    cycle = shape.resolve_cycle({"VisuAcqScanTime": 3000}, fg)
    assert cycle == {"num_cycles": 3, "time_step": 1000.0, "unit": "msec"}


def test_resolve_cycle_without_cycle_group_is_one_cycle():
    fg = {"id": ["FG_SLICE"], "shape": [5]}
    cycle = shape.resolve_cycle({"VisuAcqScanTime": 2000}, fg)
    assert cycle["num_cycles"] == 1
    assert cycle["time_step"] == 2000


def test_resolve_cycle_without_frame_groups_is_none():
    assert shape.resolve_cycle({"VisuAcqScanTime": 2000}, None) is None


# ---------------------------------------------------------------------------
# shape: whole scans
# ---------------------------------------------------------------------------


def test_resolve_scan_with_a_cycle_group(tmp_path):
    study = make_synthetic_study(tmp_path / "s", scans={5: "EPI"}, frames={5: [("FG_CYCLE", 3)]})
    scan = brkraw.load(str(study)).get_scan(5)
    result = shape.resolve(scan, 1)
    assert result["shape"] == [4, 4, 1, 3]
    assert result["shape_desc"][-2:] == ["without_slice", "cycle"]
    assert result["num_cycle"] == 3
    assert result["objs"].image["shape"] == [4, 4]
    assert result["objs"].frame_group["id"] == ["<FG_CYCLE>"]
    assert repr(result["objs"]) == "<Resolved: image, frame_group, cycle>"


def test_resolve_scan_with_a_slice_group(tmp_path):
    study = make_synthetic_study(tmp_path / "s", scans={4: "RARE"}, packs={4: 2})
    scan = brkraw.load(str(study)).get_scan(4)
    result = shape.resolve(scan, 1)
    assert result["shape"] == [4, 4, 2]
    assert "without_slice" not in result["shape_desc"]
    assert result["shape_desc"][-1] == "slice"
    assert result["num_cycle"] == 1


def test_resolve_scan_without_frame_groups(tmp_path):
    study = make_synthetic_study(tmp_path / "s", scans={3: "RARE"})
    scan = brkraw.load(str(study)).get_scan(3)
    result = shape.resolve(scan, 1)
    assert result["shape"] == [4, 4, 1]
    assert result["shape_desc"][-1] == "without_slice"
    assert result["objs"].frame_group is None
    assert result["objs"].cycle is None


def test_resolve_scan_unknown_reco_id_raises(tmp_path):
    study = make_synthetic_study(tmp_path / "s", scans={3: "RARE"})
    scan = brkraw.load(str(study)).get_scan(3)
    with pytest.raises(KeyError):
        shape.resolve(scan, 9)


def test_resolve_scan_without_parameter_files_is_none(tmp_path, monkeypatch):
    study = make_synthetic_study(tmp_path / "s", scans={3: "RARE"})
    scan = brkraw.load(str(study)).get_scan(3)
    monkeypatch.setattr(shape, "get_file", lambda obj, basename: (_ for _ in ()).throw(FileNotFoundError(basename)))
    assert shape.resolve(scan, 1) is None
