#!/usr/bin/env python3
"""The stages of ci.yml: which environments a run tests, and whether it passed.

``matrix`` prints the job matrix of the pytest job as one ``matrix=...`` line
for GITHUB_OUTPUT. A pull request into a branch other than main, without the
label ``release``, gets two environments; every other run gets all of them.

``gate`` reads the ``needs`` context of the ``tests-ok`` job (environment
variable NEEDS, JSON) and fails unless every job this run should have run is
green. Standard library only.
"""
import argparse
import json
import os
import sys

ALL = [
    (python, pytest)
    for python in ("3.8", "3.9", "3.10", "3.11", "3.12")
    for pytest in ("7.4.*", "8.*")
]
SMALL = [("3.8", "7.4.*"), ("3.12", "8.*")]
# Jobs with their own `if`: skipped means this run does not need them.
CONDITIONAL = ("main-final-only", "docs-deploy-credentials")
REQUIRED = ("plan", "pytest", "build")


def environments(event, base_ref, labels):
    if event == "pull_request" and base_ref != "main" and "release" not in labels:
        return SMALL
    return ALL


def matrix(event, base_ref, labels):
    include = [
        {"python-version": python, "pytest-version": pytest}
        for python, pytest in environments(event, base_ref, labels)
    ]
    return {"include": include}


def not_green(needs):
    """Return ``job: result`` for every job that keeps the run from passing."""
    bad = []
    for job in sorted(set(needs) | set(REQUIRED)):
        result = needs.get(job, {}).get("result", "missing")
        if result == "success" or (result == "skipped" and job in CONDITIONAL):
            continue
        bad.append(f"{job}: {result}")
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["matrix", "gate"])
    args = ap.parse_args(argv)
    if args.command == "matrix":
        labels = json.loads(os.environ.get("PR_LABELS") or "null") or []
        value = matrix(os.environ["EVENT_NAME"], os.environ.get("BASE_REF", ""), labels)
        print("matrix=" + json.dumps(value, separators=(",", ":")))
        return 0
    bad = not_green(json.loads(os.environ["NEEDS"]))
    for line in bad:
        print(f"not green: {line}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
