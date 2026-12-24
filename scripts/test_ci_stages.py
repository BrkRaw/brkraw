"""Tests for ci_stages.py and its use in ci.yml."""
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_stages  # noqa: E402

CI = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"


@pytest.mark.parametrize("base", ["release/0.6.2", "fix/x"])
def test_pull_request_without_release_label_is_small(base):
    assert ci_stages.environments("pull_request", base, ["bug"]) == [
        ("3.8", "7.4.*"),
        ("3.12", "8.*"),
    ]


@pytest.mark.parametrize(
    "event, base, labels",
    [
        ("pull_request", "release/0.6.2", ["bug", "release"]),
        ("pull_request", "main", []),
        ("push", "", []),
        ("workflow_dispatch", "", []),
    ],
)
def test_full_run_has_ten_environments(event, base, labels):
    assert len(set(ci_stages.environments(event, base, labels))) == 10


@pytest.mark.parametrize("raw", ["null", "[]", ""])
def test_matrix_line_without_labels(monkeypatch, capsys, raw):
    monkeypatch.setenv("EVENT_NAME", "push")
    monkeypatch.setenv("BASE_REF", "")
    monkeypatch.setenv("PR_LABELS", raw)
    assert ci_stages.main(["matrix"]) == 0
    key, value = capsys.readouterr().out.strip().split("=", 1)
    assert key == "matrix"
    assert len(json.loads(value)["include"]) == 10


def _needs(changed):
    results = {job: "success" for job in ci_stages.REQUIRED}
    results.update({job: "skipped" for job in ci_stages.CONDITIONAL})
    results.update(changed)
    return json.dumps({job: {"result": value} for job, value in results.items()})


@pytest.mark.parametrize(
    "changed, code",
    [
        ({}, 0),
        ({"main-final-only": "success"}, 0),
        ({"main-final-only": "failure"}, 1),
        ({"docs-deploy-credentials": "cancelled"}, 1),
        ({"pytest": "failure"}, 1),
        ({"pytest": "skipped"}, 1),
        ({"build": "cancelled"}, 1),
        ({"plan": "failure"}, 1),
    ],
)
def test_gate(monkeypatch, changed, code):
    monkeypatch.setenv("NEEDS", _needs(changed))
    assert ci_stages.main(["gate"]) == code


def test_ci_workflow_uses_the_stages():
    data = yaml.safe_load(CI.read_text(encoding="utf-8"))
    triggers = data.get("on", data.get(True))  # YAML 1.1 reads the key `on` as True
    assert triggers["push"]["branches"] == ["main", "release/**", "import/**"]
    assert "labeled" in triggers["pull_request"]["types"]
    jobs = data["jobs"]
    assert jobs["pytest"]["strategy"]["matrix"] == "${{ fromJSON(needs.plan.outputs.matrix) }}"
    gate = jobs["tests-ok"]
    assert gate["if"] == "${{ always() }}"
    assert set(gate["needs"]) == set(jobs) - {"tests-ok"}
