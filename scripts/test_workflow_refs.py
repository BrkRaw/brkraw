"""Workflows that start release.yml or publish.yml must say which ref to run.

Without --ref, "gh workflow run" runs the copy of the workflow on main, which
can be older than the released branch.
"""
import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
START_RE = re.compile(r"\bgh\s+workflow\s+run\b[^\n;&|]*?\b(?:release|publish)\.yml\b[^\n;&|]*")
REF_RE = re.compile(r"\s(?:--ref|-r)[\s=]+\S")


def starts(script):
    """Return the commands in a shell script that start release.yml or publish.yml."""
    lines = [line for line in script.splitlines() if not line.lstrip().startswith("#")]
    joined = re.sub(r"\\\n\s*", " ", "\n".join(lines))
    return START_RE.findall(joined)


def workflow_starts():
    found = []
    for path in sorted(WORKFLOWS.glob("*.y*ml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job in data["jobs"].values():
            for step in job.get("steps", []):
                found += [(path.name, command) for command in starts(step.get("run", ""))]
    return found


def test_release_and_publish_are_started_with_a_ref():
    found = workflow_starts()
    # Both known starts must be seen, so that the check below is not empty.
    assert {"release_on_merge.yml", "release.yml"} <= {name for name, _ in found}
    assert [item for item in found if not REF_RE.search(item[1])] == []


@pytest.mark.parametrize(
    "script",
    [
        'gh workflow run release.yml -f tag="$tag"',
        'gh workflow run publish.yml \\\n  -f tag="$tag"',
        'gh workflow run --repo o/r publish.yml -f tag="$tag"',
    ],
)
def test_start_without_a_ref_is_found(script):
    commands = starts(script)
    assert len(commands) == 1
    assert not REF_RE.search(commands[0])
