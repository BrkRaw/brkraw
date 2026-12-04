#!/usr/bin/env python3
"""Fail when the package version is not a final release (main keeps only finals).

Reads __version__ from src/brkraw/__init__.py unless --version is given.
Standard library only.
"""
import argparse
import re
import sys
from pathlib import Path

INIT = Path(__file__).resolve().parents[1] / "src" / "brkraw" / "__init__.py"
FINAL_RE = re.compile(r"^\d+\.\d+\.\d+$")


def read_version(path=INIT):
    text = Path(path).read_text(encoding="utf-8").lstrip("﻿")
    m = re.search(r"^__version__(?:\s*:\s*[^=]+)?\s*=\s*['\"]([^'\"]+)['\"]", text, re.M)
    if not m:
        raise SystemExit(f"check_main_version: no __version__ in {path}")
    return m.group(1)


def is_final(version):
    return bool(FINAL_RE.match(version))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--version", help="version to check instead of reading the package")
    args = ap.parse_args(argv)
    version = args.version or read_version()
    if not is_final(version):
        print(f"REFUSED: version {version} is not a final release; main keeps only final "
              "releases (prereleases live on release/X.Y.Z)", file=sys.stderr)
        return 1
    print(f"OK: version {version} is final")
    return 0


if __name__ == "__main__":
    sys.exit(main())
