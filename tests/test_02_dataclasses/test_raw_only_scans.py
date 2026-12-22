"""Raw-data-only scans: discovery, info listing and conversion refusal (G-0013 C1-C3)."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

import pytest

import brkraw
from brkraw.apps.loader.helper import RawOnlyScanError, apply_converter_hook
from brkraw.cli.main import main
from brkraw.core.fs import DatasetFS
from brkraw.dataclasses import Study

from tests.helpers import make_synthetic_study


def _raw_study(tmp_path: Path, name: str = "study") -> Path:
    """Scan 1 (FLASH, image) and scan 3 (RARE) reduced to fid + method + acqp."""
    path = make_synthetic_study(tmp_path / name)
    shutil.rmtree(path / "3" / "pdata")
    return path


def test_discover_finds_raw_only_scan_next_to_image_scan(tmp_path):
    path = _raw_study(tmp_path)
    (study,) = Study.discover(DatasetFS.from_path(path))
    assert sorted(study.scans) == [1, 3]
    assert not study.scans[1].raw_only
    assert study.scans[3].raw_only
    assert study.get_scan(3).raw_only is True
    assert study.get_scan(3).avail == {}
    assert study.get_scan(1).raw_only is False


def test_discover_study_made_only_of_raw_scans(tmp_path):
    path = _raw_study(tmp_path)
    shutil.rmtree(path / "1" / "pdata")
    study = Study.from_path(path)
    assert sorted(study.scans) == [1, 3]
    assert all(lazy.raw_only for lazy in study.scans.values())


def test_discover_accepts_rawdata_job_and_ignores_scan_without_raw_files(tmp_path):
    path = _raw_study(tmp_path)
    (path / "3" / "fid").rename(path / "3" / "rawdata.job0")
    assert Study.from_path(path).scans[3].raw_only
    (path / "3" / "rawdata.job0").unlink()
    assert sorted(Study.from_path(path).scans) == [1]


def test_discover_ignores_scan_without_method_or_acqp(tmp_path):
    path = _raw_study(tmp_path)
    (path / "3" / "method").unlink()
    assert sorted(Study.from_path(path).scans) == [1]


def test_image_scan_discovery_unchanged(tmp_path):
    path = make_synthetic_study(tmp_path / "plain")
    study = Study.from_path(path)
    assert sorted(study.scans) == [1, 3]
    assert not any(lazy.raw_only for lazy in study.scans.values())


def test_info_lists_raw_only_scan_without_reco_entry(tmp_path):
    loader = brkraw.load(str(_raw_study(tmp_path)))
    scans = loader.info(scope="scan", as_dict=True)
    assert scans[3]["Raw data only"].startswith("yes")
    assert scans[3]["Protocol"] == "RARE_proto"
    assert "Reco(s)" not in scans[3]
    assert "Raw data only" not in scans[1]
    assert 1 in scans[1]["Reco(s)"]


def test_convert_raw_only_scan_without_hook_is_refused(tmp_path):
    loader = brkraw.load(str(_raw_study(tmp_path)))
    with pytest.raises(RawOnlyScanError) as err:
        loader.convert(3)
    assert "scan 3" in str(err.value)
    assert "reconstruction hook" in str(err.value)


def test_convert_raw_only_scan_with_hook_calls_the_hook(tmp_path):
    loader = brkraw.load(str(_raw_study(tmp_path)))
    scan = loader.get_scan(3)
    calls = []

    def hook_convert(scan, dataobj, affine, reco_id=None, **kwargs):
        calls.append((scan.scan_id, dataobj, affine, reco_id))
        return "reconstructed"

    apply_converter_hook(scan, {"convert": hook_convert, "raw_only": True})
    scan._hook_resolved = True
    assert loader.convert(3) == "reconstructed"
    assert calls == [(3, None, None, None)]


def test_convert_raw_only_scan_with_hook_not_declaring_raw_only_is_refused(tmp_path):
    loader = brkraw.load(str(_raw_study(tmp_path)))
    scan = loader.get_scan(3)
    calls = []

    def hook_convert(scan, dataobj, affine, reco_id=None, **kwargs):
        calls.append(1)
        return "reconstructed"

    apply_converter_hook(scan, {"convert": hook_convert})
    scan._hook_resolved = True
    with pytest.raises(RawOnlyScanError):
        loader.convert(3)
    assert calls == []


def test_cli_convert_raw_only_scan_is_refused(tmp_path, caplog):
    path = _raw_study(tmp_path)
    out = tmp_path / "out"
    caplog.set_level(logging.INFO)
    assert main(["convert", str(path), "-s", "3", "-o", str(out)]) != 0
    assert "scan 3 has raw data only" in caplog.text
    assert "reconstruction hook" in caplog.text
    assert not out.exists() or not any(out.rglob("*.nii*"))


def test_cli_convert_all_writes_others_then_exits_2_naming_raw_only_scan(tmp_path, caplog):
    path = _raw_study(tmp_path)
    out = tmp_path / "out"
    caplog.set_level(logging.INFO)
    assert main(["convert", str(path), "-o", str(out) + "/"]) == 2
    assert "scan 3 has raw data only" in caplog.text
    assert len(list(out.rglob("*.nii*"))) == 1


def test_cli_info_marks_raw_only_scan(tmp_path, capsys):
    assert main(["info", str(_raw_study(tmp_path)), "--scope", "scan"]) == 0
    assert "Raw data only" in capsys.readouterr().out
