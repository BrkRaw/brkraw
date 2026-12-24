#!/usr/bin/env python3
"""Refuse a release unless the tag is on the right branch (and a final one follows a TestPyPI release candidate).

Main keeps only finals: a prerelease tag must be on origin/release/X.Y.Z, never on main; a final tag may be
on origin/release/X.Y.Z or on main. A final version X.Y.Z needs an earlier
release candidate X.Y.ZrcN (a tag on that history) that is also listed on TestPyPI; an alpha or a beta does
not count.
Standard library only, Python 3.8+.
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


BASE_RE = re.compile(r"^(\d+\.\d+\.\d+)")


def ref_exists(ref):
    return git("rev-parse", "--verify", "-q", f"{ref}^{{commit}}").returncode == 0


def check(tag, main_ref, skip_testpypi, project=None, release_ref_prefix="origin/release/"):
    """Return (ok, message)."""
    ref = f"{tag}^{{commit}}"
    if git("rev-parse", "--verify", "-q", ref).returncode != 0:
        return False, f"tag {tag} not found"
    base = BASE_RE.match(tag)
    release_ref = f"{release_ref_prefix}{base.group(1)}" if base else None
    matched = None
    on_release = bool(release_ref and ref_exists(release_ref) and is_ancestor(ref, release_ref))
    on_main = ref_exists(main_ref) and is_ancestor(ref, main_ref)
    if PRE_RE.match(tag):
        if not on_release:
            if on_main:
                return False, (f"prerelease {tag} is on {main_ref}; main keeps only final releases, "
                               f"prereleases are tagged on {release_ref}")
            return False, f"prerelease {tag} is not on {release_ref}; prereleases come only from release/X.Y.Z"
        matched = release_ref
    else:
        if on_main:
            matched = main_ref
        elif on_release:
            matched = release_ref
    if matched is None:
        tried = main_ref + (f" or {release_ref}" if release_ref else "")
        return False, f"tag {tag} is on neither {tried}; finals come only from release/X.Y.Z or main"
    if PRE_RE.match(tag):
        return True, f"prerelease {tag} is on {matched}"
    if not FINAL_RE.match(tag):
        return False, f"tag {tag} is not X.Y.Z or X.Y.Z(a|b|rc)N"
    rcs = []
    for t in list_tags():
        m = PRE_RE.match(t)
        if m and m.group(1) == tag and m.group(2) == "rc" and is_ancestor(f"{t}^{{commit}}", ref):
            rcs.append(t)
    if not rcs:
        return False, f"final {tag} has no earlier release candidate {tag}rcN"
    if skip_testpypi:
        return True, f"final {tag} on {matched} accepted with release candidate {sorted(rcs)[-1]} (TestPyPI not checked)"
    try:
        listed = testpypi_versions(project or project_name())
    except (URLError, OSError, ValueError) as exc:
        return False, f"cannot read TestPyPI: {exc}"
    ok = [t for t in rcs if t in listed]
    if not ok:
        return False, f"no release candidate {tag}rcN ({', '.join(sorted(rcs))}) is listed on TestPyPI"
    return True, f"final {tag} on {matched} accepted with release candidate {sorted(ok)[-1]} on TestPyPI"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tag", required=True, help="release tag (version without v)")
    ap.add_argument("--main-ref", default="origin/main", help="main branch ref (default origin/main)")
    ap.add_argument("--release-ref-prefix", default="origin/release/",
                    help="prefix of the release branch ref, X.Y.Z is appended (default origin/release/)")
    ap.add_argument("--skip-testpypi", action="store_true", help="do not query TestPyPI")
    args = ap.parse_args(argv)
    ok, msg = check(args.tag, args.main_ref, args.skip_testpypi,
                    release_ref_prefix=args.release_ref_prefix)
    print(("OK: " if ok else "REFUSED: ") + msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
