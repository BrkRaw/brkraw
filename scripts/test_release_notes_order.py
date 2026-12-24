"""release_on_merge.yml checks the release notes before it makes the tag."""
import unittest
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "release_on_merge.yml"


class ReleaseNotesOrderTest(unittest.TestCase):
    def test_notes_are_checked_between_version_check_and_tag(self):
        data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        steps = data["jobs"]["tag_release"]["steps"]

        def only(text):
            found = [i for i, step in enumerate(steps) if text in step.get("run", "")]
            self.assertEqual(len(found), 1, text)
            return found[0]

        version = only("verify_release_version.py")
        notes = only("release_notes_section.py")
        tag = only("git tag ")
        self.assertLess(version, notes)
        self.assertLess(notes, tag)
        self.assertEqual(steps[notes]["if"], steps[version]["if"])
        self.assertEqual(steps[notes]["env"]["TAG"], steps[version]["env"]["TAG"])
        self.assertIn('--tag "$TAG"', steps[notes]["run"])
        self.assertIn("$RUNNER_TEMP/", steps[notes]["run"])
        self.assertFalse(steps[notes].get("continue-on-error"))


if __name__ == "__main__":
    unittest.main()
