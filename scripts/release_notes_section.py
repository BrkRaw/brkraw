#!/usr/bin/env python3
"""Print the section of one version from RELEASE_NOTES.md.

The section runs from the heading ``# Release vTAG`` to the line before the
next ``# Release v`` heading, and is followed by one line that links the full
RELEASE_NOTES.md at that tag. Lines inside a fenced code block are no
headings. Exit code 1 when there is no such section or it is empty.
Standard library only.
"""
import argparse
import os
import re
import sys
from pathlib import Path

HEADING_RE = re.compile(r"^# Release v(\S*)")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


class SectionError(Exception):
    pass


def extract_section(text, tag):
    """Return the section of ``tag``, heading included, without trailing blanks."""
    section = []
    found = False
    fence = ""
    for line in text.lstrip("\ufeff").splitlines():
        marker = FENCE_RE.match(line)
        if fence:
            if (marker and marker.group(1).startswith(fence)
                    and not marker.group(2).strip()):
                fence = ""
        elif marker:
            fence = marker.group(1)
        else:
            heading = HEADING_RE.match(line)
            if heading:
                if found:
                    break
                found = heading.group(1) == tag
        if found:
            section.append(line)
    if not found:
        raise SectionError(f"no section '# Release v{tag}'")
    if not any(line.strip() for line in section[1:]):
        raise SectionError(f"the section '# Release v{tag}' is empty")
    return "\n".join(section).rstrip()


def release_body(text, tag, repository):
    url = f"https://github.com/{repository}/blob/{tag}/RELEASE_NOTES.md"
    return f"{extract_section(text, tag)}\n\nAll versions: [RELEASE_NOTES.md]({url})\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tag", required=True, help="version without v, e.g. 0.6.1")
    ap.add_argument("--file", default="RELEASE_NOTES.md", help="release notes to read")
    ap.add_argument("--output", help="file to write (default: standard output)")
    args = ap.parse_args(argv)
    repository = os.environ.get("GITHUB_REPOSITORY") or "BrkRaw/brkraw"
    try:
        text = Path(args.file).read_text(encoding="utf-8")
        body = release_body(text, args.tag, repository)
    except (OSError, SectionError) as error:
        print(f"release_notes_section: {args.file}: {error}", file=sys.stderr)
        return 1
    if args.output:
        Path(args.output).write_text(body, encoding="utf-8")
    else:
        sys.stdout.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
