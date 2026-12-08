"""Tests for check_release_ref.py using a temporary git repository (no network)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_release_ref as crr  # noqa: E402


def run(cwd, *a):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"})


def commit(cwd, name):
    (Path(cwd) / name).write_text(name)
    run(cwd, "add", name)
    run(cwd, "commit", "-m", name)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    run(tmp_path, "init", "-b", "main")
    commit(tmp_path, "base")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def make_ref(repo, ref, target="HEAD"):
    run(repo, "update-ref", ref, target)


def test_prerelease_on_release_branch_only(repo):
    run(repo, "checkout", "-b", "release/0.5.0")
    commit(repo, "a")
    run(repo, "tag", "0.5.0b2")
    run(repo, "checkout", "main")
    make_ref(repo, "refs/remotes/origin/main", "main")
    make_ref(repo, "refs/remotes/origin/release/0.5.0", "release/0.5.0")
    ok, msg = crr.check("0.5.0b2", "origin/main", True)
    assert ok and "origin/release/0.5.0" in msg


def test_final_on_release_branch_with_prerelease(repo):
    run(repo, "checkout", "-b", "release/0.5.0")
    commit(repo, "a")
    run(repo, "tag", "0.5.0b1")
    commit(repo, "b")
    run(repo, "tag", "0.5.0")
    run(repo, "checkout", "main")
    make_ref(repo, "refs/remotes/origin/main", "main")
    make_ref(repo, "refs/remotes/origin/release/0.5.0", "release/0.5.0")
    ok, msg = crr.check("0.5.0", "origin/main", True)
    assert ok, msg


def test_prerelease_off_release_refused_names_release_ref(repo):
    make_ref(repo, "refs/remotes/origin/main", "main")
    run(repo, "checkout", "-b", "other")
    commit(repo, "x")
    run(repo, "tag", "0.5.0b1")
    make_ref(repo, "refs/remotes/origin/release/0.5.0", "main")
    ok, msg = crr.check("0.5.0b1", "origin/main", True)
    assert not ok and "origin/release/0.5.0" in msg


def test_wrong_release_branch_refused(repo):
    make_ref(repo, "refs/remotes/origin/main", "main")
    run(repo, "checkout", "-b", "release/0.6.0")
    commit(repo, "a")
    run(repo, "tag", "0.5.0b1")
    make_ref(repo, "refs/remotes/origin/release/0.6.0", "release/0.6.0")
    ok, msg = crr.check("0.5.0b1", "origin/main", True)
    assert not ok


def test_prerelease_on_main_refused(repo):
    run(repo, "tag", "0.5.0b1")
    make_ref(repo, "refs/remotes/origin/main", "main")
    ok, msg = crr.check("0.5.0b1", "origin/main", True)
    assert not ok and "main keeps only final" in msg


def test_final_on_main_accepted(repo):
    run(repo, "tag", "0.5.0b1")
    commit(repo, "b")
    run(repo, "tag", "0.5.0")
    make_ref(repo, "refs/remotes/origin/main", "main")
    ok, msg = crr.check("0.5.0", "origin/main", True)
    assert ok and "origin/main" in msg
