"""Tests for check_main_version.py."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_main_version as cmv  # noqa: E402


def test_final_passes():
    assert cmv.main(["--version", "0.6.1"]) == 0


@pytest.mark.parametrize("v", ["0.6.1a1", "0.6.1b2", "0.6.1rc1", "0.6.1.dev1", "0.6.1.post1"])
def test_not_final_fails(v):
    assert cmv.main(["--version", v]) == 1


def test_reads_package_version():
    assert cmv.read_version()
