#!/usr/bin/env python3
"""Refuse a release unless the tag is on main (and a final one follows a TestPyPI prerelease).

Only code merged to main is released. A final version X.Y.Z needs an earlier
prerelease tag X.Y.Z(a|b|rc)N on main history that is also listed on TestPyPI.
Standard library only, Python 3.9+.
"""
import argparse
import json
import re
import subprocess
import sys
from urllib import request
from urllib.error import URLError

PRE_RE = re.compile(r"^(\d+\.\d+\.\d+)(a|b|rc)(\d+)$")
FINAL_RE = re.compile(r"^\d+\.\d+\.\d+$")


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def is_ancestor(commit_ish, ancestor_of):
    return git("merge-base", "--is-ancestor", commit_ish, ancestor_of).returncode == 0


def list_tags():
    return git("tag", "--list").stdout.split()


def testpypi_versions(project):
    url = f"https://test.pypi.org/pypi/{project}/json"
    with request.urlopen(url, timeout=30) as resp:
        return set(json.loads(resp.read().decode("utf-8")).get("releases", {}))


def project_name():
    with open("pyproject.toml", encoding="utf-8") as fh:
        m = re.search(r'^name\s*=\s*["\']([^"\']+)["\']', fh.read(), re.M)
    if not m:
        raise SystemExit("check_release_ref: cannot read project name from pyproject.toml")
    return m.group(1)


def check(tag, main_ref, skip_testpypi, project=None):
    """Return (ok, message)."""
    ref = f"{tag}^{{commit}}"
    if git("rev-parse", "--verify", "-q", ref).returncode != 0:
        return False, f"tag {tag} not found"
    if not is_ancestor(ref, main_ref):
        return False, f"tag {tag} is not on {main_ref}; releases come only from main"
    if PRE_RE.match(tag):
        return True, f"prerelease {tag} is on {main_ref}"
    if not FINAL_RE.match(tag):
        return False, f"tag {tag} is not X.Y.Z or X.Y.Z(a|b|rc)N"
    pres = []
    for t in list_tags():
        m = PRE_RE.match(t)
        if m and m.group(1) == tag and is_ancestor(f"{t}^{{commit}}", ref):
            pres.append(t)
    if not pres:
        return False, f"final {tag} has no earlier prerelease tag {tag}(a|b|rc)N"
    if skip_testpypi:
        return True, f"final {tag} accepted with prerelease {sorted(pres)[-1]} (TestPyPI not checked)"
    try:
        listed = testpypi_versions(project or project_name())
    except (URLError, OSError, ValueError) as exc:
        return False, f"cannot read TestPyPI: {exc}"
    ok = [t for t in pres if t in listed]
    if not ok:
        return False, f"no prerelease of {tag} ({', '.join(sorted(pres))}) is listed on TestPyPI"
    return True, f"final {tag} accepted with prerelease {sorted(ok)[-1]} on TestPyPI"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tag", required=True, help="release tag (version without v)")
    ap.add_argument("--main-ref", default="origin/main", help="main branch ref (default origin/main)")
    ap.add_argument("--skip-testpypi", action="store_true", help="do not query TestPyPI")
    args = ap.parse_args(argv)
    ok, msg = check(args.tag, args.main_ref, args.skip_testpypi)
    print(("OK: " if ok else "REFUSED: ") + msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
