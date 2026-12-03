"""The documentation of the reuse of clean reviews (SPEC-0036/AC-08)."""
from __future__ import annotations

import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


class DocumentationTests(unittest.TestCase):
    ROOT = HERE.parent / "plugins" / "methodology"

    def test_principles_and_the_review_skill_say_that_only_a_change_of_what_is_contributed_invalidates(self):
        # verifies: SPEC-0036/AC-08
        principles = (self.ROOT / "PRINCIPLES.md").read_text(encoding="utf-8")
        self.assertIn("Una revisión vale mientras lo aportado por la rama no cambie", principles)
        self.assertNotIn("un commit posterior la invalida", principles)
        skill = (self.ROOT / "skills/mth-review/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("reutilizadas de <sha>", skill)
        self.assertNotIn("un commit nuevo invalida", skill)


if __name__ == "__main__":
    unittest.main()
