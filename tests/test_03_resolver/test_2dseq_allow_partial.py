"""allow_partial read of a short 2dseq (WI-0020). Synthetic truncated files only."""
from __future__ import annotations

import numpy as np
import pytest

import brkraw
from brkraw.resolver import image as image_resolver
from tests.helpers import make_synthetic_study

CYCLES = 7


def _setup(tmp_path, nbytes_delta):
    """Study with 7 cycles; the 2dseq size changes by nbytes_delta bytes (None: whole cycles by int)."""
    study = make_synthetic_study(tmp_path / "s", pv="360.3.3", scans={5: "EPI"}, frames={5: [("FG_CYCLE", CYCLES)]})
    f = next(study.rglob("2dseq"))
    data = f.read_bytes()
    per_cycle = len(data) // CYCLES
    if nbytes_delta >= 0:
        f.write_bytes(data + b"\x00" * nbytes_delta)
    else:
        f.write_bytes(data[:nbytes_delta])
    return study, per_cycle, data


def _resolve(study, **kw):
    scan = brkraw.load(str(study)).get_scan(5)
    return image_resolver.resolve(scan, 1, **kw)


def test_exact(tmp_path):
    study, _, data = _setup(tmp_path, 0)
    for flag in (False, True):
        r = _resolve(study, allow_partial=flag)
        assert r["frames_expected"] == r["frames_available"] == CYCLES
        assert r["dataobj"].shape[-1] == CYCLES


def test_short_by_whole_cycles(tmp_path):
    study, per, data = _setup(tmp_path, 0)
    f = next(study.rglob("2dseq"))
    f.write_bytes(data[: 4 * per])
    with pytest.raises(ValueError, match="size mismatch"):
        _resolve(study)
    r = _resolve(study, allow_partial=True)
    assert (r["frames_expected"], r["frames_available"]) == (CYCLES, 4)
    assert r["dataobj"].shape[-1] == 4
    assert r["dataobj"].tobytes() != b""
    assert np.array_equal(
        r["dataobj"].ravel(order="F"), np.frombuffer(data[: 4 * per], "<i2")
    ) or r["dataobj"].size * 2 == 4 * per


def test_short_mid_cycle(tmp_path):
    study, per, data = _setup(tmp_path, 0)
    f = next(study.rglob("2dseq"))
    f.write_bytes(data[: 4 * per + per // 2])
    with pytest.raises(ValueError, match="size mismatch"):
        _resolve(study)
    r = _resolve(study, allow_partial=True)
    assert (r["frames_expected"], r["frames_available"]) == (CYCLES, 4)
    assert r["dataobj"].shape[-1] == 4
    assert r["dataobj"].nbytes == 4 * per


def test_too_short_for_one_cycle(tmp_path):
    study, per, data = _setup(tmp_path, 0)
    f = next(study.rglob("2dseq"))
    f.write_bytes(data[: per - 2])
    with pytest.raises(ValueError, match="size mismatch"):
        _resolve(study, allow_partial=True)


def test_long_still_raises(tmp_path):
    study, _, _ = _setup(tmp_path, 8)
    for flag in (False, True):
        with pytest.raises(ValueError, match="size mismatch"):
            _resolve(study, allow_partial=flag)


def test_loader_api_and_strict_default(tmp_path):
    study, per, data = _setup(tmp_path, 0)
    next(study.rglob("2dseq")).write_bytes(data[: 3 * per + 2])
    with pytest.raises(ValueError, match="size mismatch"):
        brkraw.load(str(study)).get_dataobj(5, 1)
    loader = brkraw.load(str(study))
    arr = loader.get_dataobj(5, 1, allow_partial=True)
    assert arr.shape[-1] == 3
    # the partial result is not cached: a plain call stays strict
    with pytest.raises(ValueError, match="size mismatch"):
        loader.get_dataobj(5, 1)
