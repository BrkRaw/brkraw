"""Pre-command cache check: throttle, time budget, cheap walk (office#379 F1)."""
import io
import os

import pytest

from brkraw.cli import cache_check
from brkraw.core import cache as cache_core
from brkraw.core import config as config_core

KB = 1024
TINY_GB = 1 / (1024 * 1024)


def _config(warn_gb=TINY_GB, extra=""):
    root = config_core.resolve_root(None)
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.yaml").write_text(
        f"config_version: 0\ncache:\n  warn_size_gb: {warn_gb}\n{extra}", encoding="utf-8")


def _cache():
    base = config_core.cache_dir(None)
    (base / "sordino").mkdir(parents=True, exist_ok=True)
    (base / "sordino" / "a.bin").write_bytes(b"s" * 8 * KB)
    (base / "loose.txt").write_bytes(b"l" * KB)
    return base


def _count_walks(monkeypatch):
    calls = []
    real = cache_core.scan_entries

    def spy(*a, **k):
        calls.append(1)
        return real(*a, **k)

    monkeypatch.setattr(cache_core, "scan_entries", spy)
    return calls


def _check(stamp, now, **kw):
    err = io.StringIO()
    res = cache_check.check_cache("info", stderr=err, interactive=False,
                                  stamp_path=stamp, now=lambda: now, **kw)
    return res, err.getvalue()


def test_second_command_within_interval_does_not_walk(monkeypatch, tmp_path):
    _config()
    _cache()
    calls = _count_walks(monkeypatch)
    stamp = tmp_path / "stamp"
    r1, _ = _check(stamp, 1000.0)
    r2, text = _check(stamp, 1000.0 + 3600)
    assert r1["checked"] and not r2["checked"] and len(calls) == 1 and text == ""
    r3, _ = _check(stamp, 1000.0 + 25 * 3600)
    assert r3["checked"] and len(calls) == 2


def test_interval_zero_walks_every_time(monkeypatch, tmp_path):
    _config(extra="  check_interval_hours: 0\n")
    _cache()
    calls = _count_walks(monkeypatch)
    stamp = tmp_path / "stamp"
    _check(stamp, 1000.0)
    _check(stamp, 1000.0)
    assert len(calls) == 2


@pytest.mark.parametrize("content", [None, "garbage", "", "nan", "99999999999"])
def test_missing_corrupt_or_future_stamp_walks(monkeypatch, tmp_path, content):
    _config()
    _cache()
    calls = _count_walks(monkeypatch)
    stamp = tmp_path / "stamp"
    if content is not None:
        stamp.write_text(content, encoding="utf-8")
    _check(stamp, 1000.0)
    assert len(calls) == 1


def test_unwritable_stamp_never_fails(tmp_path):
    _config()
    _cache()
    res, _ = _check(tmp_path / "no" / "such" / "stamp", 1000.0)
    assert res["checked"] and res["warned"]


def test_budget_stops_the_walk_quietly(tmp_path):
    _config(warn_gb=1)             # limit far above the cache: no warning
    base = _cache()
    ticks = iter(range(0, 1000))
    stamp = tmp_path / "stamp"
    res, text = _check(stamp, 1000.0, clock=lambda: float(next(ticks)))
    assert res["checked"] and not res["warned"] and text == ""
    assert stamp.exists()          # next command within the interval does not pay again
    assert sorted(p.name for p in base.iterdir()) == ["loose.txt", "sordino"]


def test_partial_walk_over_the_limit_warns_as_partial_and_never_asks(tmp_path):
    _config()
    base = _cache()
    (base / "zzz").mkdir()
    (base / "zzz" / "z.bin").write_bytes(b"z" * KB)
    # deadline set at 0 + 2.0; the clock jumps past it after the first entry
    t = iter([0.0, 0.0, 0.0, 0.0, 100.0] + [100.0] * 100)
    err = io.StringIO()

    class Tty(io.StringIO):
        def isatty(self):
            return True

        def readline(self, *a):
            raise AssertionError("asked")

    res = cache_check.check_cache("info", stdin=Tty(), stderr=err, interactive=True,
                                  stamp_path=tmp_path / "s", now=lambda: 1000.0,
                                  clock=lambda: next(t))
    text = err.getvalue()
    assert res["warned"] and res["partial"] and res["asked"] == [] and res["cleared"] == []
    assert "at least" in text and "Nothing was deleted" in text and "brkraw cache" in text
    assert sorted(p.name for p in base.iterdir()) == ["loose.txt", "sordino", "zzz"]


def test_check_walk_does_not_follow_links(tmp_path):
    base = _cache()
    big = tmp_path / "elsewhere"
    big.mkdir()
    (big / "huge.bin").write_bytes(b"h" * 100 * KB)
    os.symlink(big, base / "linked")
    os.symlink(big, base / "sordino" / "inner")
    info, partial = cache_core.scan_entries(path=base)
    assert not partial
    by = {e["name"]: e for e in info["entries"]}
    assert "linked" not in by
    assert by["sordino"]["size"] == 8 * KB
    assert info["size"] < 100 * KB


def test_get_info_totals_unchanged_for_nested_folder_and_link(tmp_path):
    base = tmp_path / "c"
    (base / "d" / "e").mkdir(parents=True)
    (base / "d" / "e" / "f.bin").write_bytes(b"x" * 3 * KB)
    (base / "d" / "g.bin").write_bytes(b"x" * KB)
    (base / "top.bin").write_bytes(b"x" * 2 * KB)
    other = tmp_path / "other"
    other.mkdir()
    (other / "o.bin").write_bytes(b"x" * 10 * KB)
    os.symlink(other, base / "lnk")
    info = cache_core.get_info(path=base, by_entry=True)
    assert info["count"] == 4 and info["size"] == 16 * KB     # total follows folder links
    by = {e["name"]: e for e in info["entries"]}
    assert by["d"]["size"] == 4 * KB and by["d"]["count"] == 2
    assert by[cache_core.FILES_ENTRY]["size"] == 2 * KB
    scan, _ = cache_core.scan_entries(path=base)
    sby = {e["name"]: (e["size"], e["count"]) for e in scan["entries"]}
    assert sby["d"] == (4 * KB, 2) and sby[cache_core.FILES_ENTRY] == (2 * KB, 1)


def test_bad_interval_or_budget_uses_default(capsys):
    _config(extra="  check_interval_hours: -3\n  check_budget_s: abc\n")
    assert cache_check._cache_number("check_interval_hours", 24.0) == 24.0
    assert cache_check._cache_number("check_budget_s", 2.0) == 2.0
    assert "check_interval_hours" in capsys.readouterr().err
