"""Tests for release_notes_section.py."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_notes_section as rns  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
NOTES = """# Release v1.1.0

New.

```bash
# a comment, no heading
# Release v0.0.1
```

~~~~
~~~
# Release v0.0.2
~~~~

# A plain heading stays.

# Release v1.0.0

Old.

# Release v0.9.0

"""


def test_section_ends_before_the_next_release_heading():
    section = rns.extract_section(NOTES, "1.1.0")
    assert section.splitlines()[0] == "# Release v1.1.0"
    assert section.endswith("# A plain heading stays.")
    assert "# Release v0.0.2" in section
    assert "Old." not in section


def test_older_section():
    assert rns.extract_section(NOTES, "1.0.0") == "# Release v1.0.0\n\nOld."


@pytest.mark.parametrize("tag", ["9.9.9", "1.1", "0.0.1", "v1.0.0", "0.9.0"])
def test_missing_or_empty_section_fails(tmp_path, capsys, tag):
    notes = tmp_path / "notes.md"
    notes.write_text(NOTES, encoding="utf-8")
    out = tmp_path / "out.md"
    assert rns.main(["--tag", tag, "--file", str(notes), "--output", str(out)]) == 1
    assert not out.exists()
    assert tag in capsys.readouterr().err


def test_missing_file_fails(tmp_path):
    assert rns.main(["--tag", "1.0.0", "--file", str(tmp_path / "none.md")]) == 1


def test_link_to_the_full_notes_at_the_tag():
    body = rns.release_body(NOTES, "1.0.0", "BrkRaw/brkraw")
    assert body.splitlines()[-1] == (
        "All versions: [RELEASE_NOTES.md]"
        "(https://github.com/BrkRaw/brkraw/blob/1.0.0/RELEASE_NOTES.md)"
    )


def test_real_notes_0_6_2b1(tmp_path):
    out = tmp_path / "out.md"
    notes = REPO_ROOT / "RELEASE_NOTES.md"
    assert rns.main(["--tag", "0.6.2b1", "--file", str(notes), "--output", str(out)]) == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    headings = [line for line in lines if line.startswith("# Release v")]
    assert headings == ["# Release v0.6.2b1"]
