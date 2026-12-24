"""Per-slice and per-frame VisuCoreDataSlope/VisuCoreDataOffs on every way data are read.

https://github.com/BrkRaw/brkraw/issues/226: a ParaVision 7 parameter map got
the first slope for all slices. The expected values are computed here from the
stored integers, the slopes and the offsets, without brkraw code. Synthetic
data only.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Sequence, Tuple

import nibabel as nib
import numpy as np
import pytest

import brkraw
from brkraw.api import scale_frames
from brkraw.cli.main import main

from tests.helpers import make_synthetic_study

SLICES = 5
MAPS = 3
SID = 5

LAYOUTS = {
    "slices": [("FG_SLICE", SLICES)],
    "slice-map": [("FG_SLICE", SLICES), ("FG_ISA", MAPS)],
    "map-slice": [("FG_ISA", MAPS), ("FG_SLICE", SLICES)],
}
MAP_LAYOUTS = ["slice-map", "map-slice"]


def _distinct(n_frames: int) -> Tuple[List[float], List[float]]:
    """A different slope and a different offset for every frame."""
    return [0.25 * (i + 1) for i in range(n_frames)], [100.0 * i - 250.0 for i in range(n_frames)]


def _make(
    tmp_path: Path,
    layout: str,
    slopes: Sequence[float],
    offsets: Sequence[float],
    *,
    maps: int = MAPS,
    per: str = "frame",
    pack_slices: Sequence[int] = (SLICES,),
):
    """Write the study; return (study path, stored integers, expected values).

    Both arrays are (x, y, slice) or (x, y, slice, map), slice packs joined.
    ``slopes`` and ``offsets`` hold one value, or one value per ``per``:
    "frame" (2dseq frame order, first frame group fastest), "map" or "slice".
    """
    sizes = {"FG_SLICE": SLICES, "FG_ISA": maps}
    groups = [(name, sizes[name]) for name, _ in LAYOUTS[layout]]
    n_packs = len(pack_slices)
    study = make_synthetic_study(
        tmp_path / "study", pv="7.0.0", scans={SID: "RARE"}, frames={SID: groups},
        packs={SID: n_packs}, slopes={SID: list(slopes)}, offsets={SID: list(offsets)},
    )
    method = study / str(SID) / "method"
    text = method.read_text(encoding="utf-8")
    key = "##$PVM_SPackArrNSlices=( %d )\n" % n_packs
    old = key + " ".join(["1"] * n_packs) + "\n"
    assert old in text
    new = key + " ".join(str(n) for n in pack_slices) + "\n"
    method.write_text(text.replace(old, new), encoding="utf-8")

    n_frames = int(np.prod([size for _, size in groups]))
    frames = np.random.RandomState(226).randint(-3000, 3000, size=(n_frames, 16)).astype("<i2")
    (study / str(SID) / "pdata" / "1" / "2dseq").write_bytes(frames.tobytes())

    shape = (4, 4, SLICES) if layout == "slices" else (4, 4, SLICES, maps)
    stored = np.zeros(shape, dtype=np.int16)
    expected = np.zeros(shape, dtype=float)
    for s in range(SLICES):
        for m in range(1 if layout == "slices" else maps):
            if layout == "slices":
                frame, where = s, (Ellipsis, s)
            else:
                frame = s + SLICES * m if layout == "slice-map" else m + maps * s
                where = (Ellipsis, s, m)
            values = frames[frame].reshape((4, 4), order="F")
            stored[where] = values
            i = {"frame": frame, "map": m, "slice": s}[per]
            slope = slopes[0 if len(slopes) == 1 else i]
            offset = offsets[0 if len(offsets) == 1 else i]
            expected[where] = values.astype(float) * slope + offset
    return study, stored, expected


def _scan(study: Path):
    """A scan of a fresh loader, so nothing is cached."""
    return brkraw.load(str(study)).get_scan(SID)


def _values(image) -> np.ndarray:
    """Values of an image that is not saved yet: its header scaling applies to its data."""
    data = np.asarray(image.dataobj, dtype=float)
    slope, inter = image.header.get_slope_inter()
    return data if slope is None else data * slope + (inter or 0.0)


def _join(data) -> np.ndarray:
    """One array for one or several slice packs."""
    return np.concatenate(data, axis=2) if isinstance(data, tuple) else np.asarray(data)


def _tuple(value) -> tuple:
    return value if isinstance(value, tuple) else (value,)


def _image_values(images) -> np.ndarray:
    return np.concatenate([_values(image) for image in _tuple(images)], axis=2)


def _file_values(out: Path) -> np.ndarray:
    """Values of the NIfTI files in ``out`` (one per slice pack), read with nibabel."""
    return np.concatenate([nib.load(str(p)).get_fdata() for p in sorted(out.glob("*.nii.gz"))], axis=2)


def _assert_slices(actual, expected: np.ndarray) -> None:
    actual = np.asarray(actual, dtype=float)
    assert actual.shape == expected.shape
    for s in range(expected.shape[2]):
        np.testing.assert_allclose(actual[:, :, s], expected[:, :, s], err_msg="slice %d" % s)


def _check_every_path(study: Path, stored: np.ndarray, expected: np.ndarray, out: Path) -> None:
    # get_dataobj returns the stored integers; get_nifti1image and convert give the values
    scan = _scan(study)
    data = scan.get_dataobj(1)
    np.testing.assert_array_equal(_join(data), stored)
    data = _tuple(data)

    # scan.get_nifti1image as documented: scale_frames first, then its flag
    affines = _tuple(scan.get_affine(1))
    scaled, applied = scale_frames(scan, 1, data)
    image = scan.get_nifti1image(1, scaled, affines, scaling_applied=applied)
    _assert_slices(_image_values(image), expected)
    # raw data: values per slice (or one for all) are applied, values per frame refused
    if stored.ndim == 3 or not applied:
        _assert_slices(_image_values(scan.get_nifti1image(1, data, affines)), expected)
    else:
        with pytest.raises(ValueError, match="scale_frames"):
            scan.get_nifti1image(1, data, affines)

    loader = brkraw.load(str(study))
    _assert_slices(_image_values(loader.get_nifti1image(SID, 1)), expected)

    # the files written by the API and by the command, read with nibabel
    api_out, cli_out = out / "api", out / "cli"
    api_out.mkdir(parents=True)
    cli_out.mkdir()
    for i, image in enumerate(_tuple(loader.convert(SID, reco_id=1))):
        image.to_filename(str(api_out / ("pack%d.nii.gz" % i)))
    _assert_slices(_file_values(api_out), expected)
    cli_file = cli_out / "cli.nii.gz"
    assert main(["convert", str(study), "-s", str(SID), "-r", "1", "-o", str(cli_file)]) == 0
    _assert_slices(_file_values(cli_out), expected)


def _check_frame_range(study, stored, expected, out: Path, frames, index) -> None:
    scan = _scan(study)
    part = scan.get_dataobj(1, axis="isa", frames=frames)
    np.testing.assert_array_equal(_join(part), stored[..., index])
    scaled, applied = scale_frames(scan, 1, _tuple(part), axis="isa", frames=frames)
    assert applied
    _assert_slices(_join(scaled), expected[..., index])

    out.mkdir()
    images = brkraw.load(str(study)).convert(SID, reco_id=1, axis="isa", frames=frames)
    for i, image in enumerate(_tuple(images)):
        image.to_filename(str(out / ("pack%d.nii.gz" % i)))
    _assert_slices(_file_values(out), expected[..., index])


def test_every_slice_has_its_own_slope_and_offset(tmp_path):
    study, stored, expected = _make(tmp_path, "slices", *_distinct(SLICES))
    _check_every_path(study, stored, expected, tmp_path / "out")


@pytest.mark.parametrize("layout", MAP_LAYOUTS)
def test_every_frame_of_slices_and_maps_has_its_own_slope_and_offset(tmp_path, layout):
    study, stored, expected = _make(tmp_path, layout, *_distinct(SLICES * MAPS))
    _check_every_path(study, stored, expected, tmp_path / "out")


FRAME_RANGES = [(1, 1), ([2, 0], [2, 0]), ("1:3", slice(1, 3))]


@pytest.mark.parametrize("frames,index", FRAME_RANGES)
@pytest.mark.parametrize("layout", MAP_LAYOUTS)
def test_frame_range_keeps_the_scaling_of_the_selected_frames(tmp_path, layout, frames, index):
    study, stored, expected = _make(tmp_path, layout, *_distinct(SLICES * MAPS))
    _check_frame_range(study, stored, expected, tmp_path / "out", frames, index)


def test_command_frame_range_keeps_the_scaling(tmp_path):
    study, _, expected = _make(tmp_path, "map-slice", *_distinct(SLICES * MAPS))
    path = tmp_path / "part.nii.gz"
    args = ["convert", str(study), "-s", str(SID), "-r", "1", "--axis", "isa", "--frames", "1:3"]
    assert main(args + ["-o", str(path)]) == 0
    _assert_slices(nib.load(str(path)).get_fdata(), expected[..., 1:3])


@pytest.mark.parametrize("count", ["one", "all equal"])
@pytest.mark.parametrize("layout", sorted(LAYOUTS))
def test_one_scaling_value_for_all_frames(tmp_path, layout, count):
    n_frames = SLICES if layout == "slices" else SLICES * MAPS
    n = 1 if count == "one" else n_frames
    study, stored, expected = _make(tmp_path, layout, [0.5] * n, [-12.0] * n)
    _check_every_path(study, stored, expected, tmp_path / "out")


# as many maps as slices: the number of values does not tell which axis they belong to
EQUAL = 5
BY_MAP = {
    "slopes": ([0.25, 0.5, 0.75, 1.0, 1.25], [7.0] * EQUAL, (SLICES,)),
    "offsets": ([0.5] * EQUAL, [100.0, 200.0, 300.0, 400.0, 500.0], (SLICES,)),
    "two-packs": ([0.25, 0.5, 0.75, 1.0, 1.25], [7.0] * EQUAL, (2, 3)),
}


@pytest.mark.parametrize("case", sorted(BY_MAP))
def test_values_per_map_are_not_taken_as_values_per_slice(tmp_path, case):
    slopes, offsets, pack_slices = BY_MAP[case]
    study, stored, expected = _make(
        tmp_path, "slice-map", slopes, offsets, maps=EQUAL, per="map", pack_slices=pack_slices
    )
    scan = _scan(study)
    data = _tuple(scan.get_dataobj(1))
    assert len(data) == len(pack_slices)
    with pytest.raises(ValueError, match="differs per frame.*scale_frames"):
        scan.get_nifti1image(1, data, _tuple(scan.get_affine(1)))

    _check_every_path(study, stored, expected, tmp_path / "out")
    for i, (frames, index) in enumerate(FRAME_RANGES):
        _check_frame_range(study, stored, expected, tmp_path / ("part%d" % i), frames, index)


def test_values_per_slice_behind_a_map_axis_stay_accepted(tmp_path):
    # as many maps as slices again, but here the values do belong to the slices
    study, stored, expected = _make(
        tmp_path, "map-slice", *_distinct(SLICES), maps=EQUAL, per="slice"
    )
    scan = _scan(study)
    image = scan.get_nifti1image(1, (scan.get_dataobj(1),), (scan.get_affine(1),))
    np.testing.assert_array_equal(scan.get_dataobj(1), stored)
    _assert_slices(_values(image), expected)


def test_slope_inter_override_is_used_for_values_per_frame(tmp_path):
    study, stored, _ = _make(
        tmp_path, "slice-map", *BY_MAP["slopes"][:2], maps=EQUAL, per="map"
    )
    scan = _scan(study)
    image = scan.get_nifti1image(
        1, (scan.get_dataobj(1),), (scan.get_affine(1),), override_header={"slope_inter": (2.0, 3.0)}
    )
    assert image.header.get_slope_inter() == (2.0, 3.0)
    np.testing.assert_array_equal(np.asarray(image.dataobj), stored)
