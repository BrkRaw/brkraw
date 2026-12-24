"""Workflows that start release.yml or publish.yml must say which ref to run.

Without --ref, "gh workflow run" runs the copy of the workflow on main, which
can be older than the released branch.
"""
import importlib.util
import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
TAG_AND_PUSH = Path(__file__).resolve().parent / "tag_and_push.py"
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


def load_tag_and_push():
    spec = importlib.util.spec_from_file_location("_tag_and_push", TAG_AND_PUSH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "version, branch",
    [
        ("0.6.2b3", "release/0.6.2"),
        ("0.6.2rc1", "release/0.6.2"),
        ("0.6.2", "release/0.6.2"),
        (None, "release/<X.Y.Z>"),
    ],
)
def test_printed_start_commands_name_the_ref(version, branch, tmp_path, monkeypatch, capsys):
    module = load_tag_and_push()
    init = tmp_path / "__init__.py"
    if version is not None:
        init.write_text('__version__ = "{}"\n'.format(version), encoding="utf-8")
    monkeypatch.setattr(module, "INIT_PATH", init)
    assert module.main() == 2
    lines = [line.strip() for line in capsys.readouterr().err.splitlines()]
    commands = {}
    for name in ("release_on_merge.yml", "release.yml"):
        found = [line for line in lines if line.startswith("gh workflow run {} ".format(name))]
        assert len(found) == 1
        commands[name] = found[0]
    shown = version or "<version>"
    assert " --ref {} ".format(branch) in commands["release_on_merge.yml"]
    assert " --ref {} ".format(shown) in commands["release.yml"]
    assert commands["release.yml"].endswith("-f tag={}".format(shown))
