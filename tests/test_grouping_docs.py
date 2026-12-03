"""The documentation of the commit grouping procedure (SPEC-0035/AC-11, AC-12)."""
from __future__ import annotations

import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


class DocumentationTests(unittest.TestCase):
    ROOT = HERE.parent / "plugins" / "methodology"

    def test_the_skill_links_a_guide_with_both_real_cases_and_principles_describe_the_procedure(self):
        # verifies: SPEC-0035/AC-12
        skill = (self.ROOT / "skills/mth-commit/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("mth commit --groups", skill)
        guide = (self.ROOT / "skills/mth-commit/agrupacion.md").read_text(encoding="utf-8")
        self.assertIn("(agrupacion.md)", skill)
        for case in ("Caso A", "fix(agent-guard)", "Caso B", "ADR"):
            self.assertIn(case, guide)
        principles = (self.ROOT / "PRINCIPLES.md").read_text(encoding="utf-8")
        self.assertIn("mth commit --groups", principles)

    def test_the_review_skill_hands_the_warnings_to_design_and_parsimony(self):
        # verifies: SPEC-0035/AC-11
        skill = (self.ROOT / "skills/mth-review/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("revisor-diseno", skill)
        self.assertIn("revisor-parsimonia", skill)
        self.assertIn("avisos de agrupación", skill.lower())
        self.assertIn("mth review status", skill)


if __name__ == "__main__":
    unittest.main()
