"""How the context reaches the model: by phase, with core.md as the part that applies in every phase (SPEC-0029, ADR-0029)."""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "plugins" / "methodology"
sys.path.insert(0, str(PLUGIN / "scripts"))

from mthlib import principles  # noqa: E402

CORE = (PLUGIN / "context" / "core.md").read_text(encoding="utf-8")
DECLARATION = re.compile(r"^Principios: `mth principles ([a-z ]+)` antes de empezar\.$", re.MULTILINE)
# Skills that apply no judgement rule of PRINCIPLES.md: they conduct an adoption or a hardening audit, or only run `mth`.
WITHOUT_PRINCIPLES = {
    "mth-audit": "audits the hardening of the repo against a baseline",
    "mth-branch": "the branch rules are enforced by `mth branch`, which explains each rejection",
    "mth-init": "conducts the adoption interview",
    "mth-reconfigure": "repeats the adoption interview",
    "mth-update": "updates an adopted repo to the new plugin",
}
# What the always-loaded context weighs when SPEC-0029 closes, in characters. It is a ratchet against regression, not
# the goal of the design: a piece that must grow has to say why, here.
CAP = {"core.md": 1541, "claude-block.md": 453, "skills": 3257, "agents": 5193}


def description(path: Path) -> str:
    found = re.search(r"^description:\s*(.*)$", path.read_text(encoding="utf-8"), re.MULTILINE)
    return found.group(1).strip().strip('"') if found else ""


def lead_words(text: str) -> list[str]:
    """The bold lead of every rule of a section, such as «Parsimonia.» in «- **Parsimonia.** Lo más simple…»."""
    return [m for m in re.findall(r"^\s*- \*\*([^*]{8,})\*\*", text, re.MULTILINE)]


class CoreTests(unittest.TestCase):
    def test_core_remits_to_the_phases_and_does_not_order_reading_the_whole_document(self):
        # verifies: SPEC-0029/AC-19
        self.assertIn("principles <fase>", CORE)
        for phase in principles.PHASES:
            if phase != "nucleo":
                with self.subTest(phase=phase):
                    self.assertIn(f"`{phase}`", CORE)
        for ordered in ("léelos antes de la primera tarea", "Principios completos"):
            with self.subTest(ordered=ordered):
                self.assertNotIn(ordered, CORE)

    def test_core_does_not_repeat_the_rules_of_the_other_phases(self):
        # verifies: SPEC-0029/AC-19
        sections = principles.parse((PLUGIN / "PRINCIPLES.md").read_text(encoding="utf-8"))
        repeated = []
        for section in (s for s in sections if "nucleo" not in s.phases):
            repeated += [lead for lead in lead_words("\n".join(section.body)) if lead in CORE]
        self.assertEqual(repeated, [])
        for keyword in ("SOLID", "STUPID", "nunca se traga un error", "Sin spec no hay feature"):
            with self.subTest(keyword=keyword):
                self.assertNotIn(keyword, CORE)


class SkillTests(unittest.TestCase):
    def skills(self) -> dict[str, str]:
        return {p.parent.name: p.read_text(encoding="utf-8") for p in sorted(PLUGIN.glob("skills/*/SKILL.md"))}

    def test_each_skill_declares_the_phases_it_loads_or_says_why_it_has_none(self):
        # verifies: SPEC-0029/AC-20
        declared = {name: DECLARATION.search(text) for name, text in self.skills().items()}
        self.assertEqual(sorted(n for n, found in declared.items() if not found), sorted(WITHOUT_PRINCIPLES),
                         "a skill without a «Principios:» line must be listed with its reason, and vice versa")
        for name, found in declared.items():
            if found:
                with self.subTest(skill=name):
                    phases = found.group(1).split()
                    self.assertTrue(phases)
                    self.assertEqual([p for p in phases if p not in principles.PHASES], [])

    def test_a_skill_that_declares_an_unknown_phase_is_detected(self):
        # verifies: SPEC-0029/FM-11
        found = DECLARATION.search("Principios: `mth principles planificar inventada` antes de empezar.")
        self.assertEqual([p for p in found.group(1).split() if p not in principles.PHASES], ["inventada"])


class AlwaysLoadedTests(unittest.TestCase):
    def sizes(self) -> dict[str, int]:
        return {
            "core.md": len(CORE),
            "claude-block.md": len((PLUGIN / "templates/claude-block.md").read_text(encoding="utf-8")),
            "skills": sum(len(description(p)) for p in PLUGIN.glob("skills/*/SKILL.md")),
            "agents": sum(len(description(p)) for p in [*PLUGIN.glob("agents/*.md"), *PLUGIN.glob("catalog/*/agent.md.tmpl")]),
        }

    def test_what_is_always_loaded_does_not_grow_past_its_size_at_close(self):
        # verifies: SPEC-0029/AC-21
        # verifies: SPEC-0029/FM-06
        for name, size in self.sizes().items():
            with self.subTest(piece=name):
                self.assertLessEqual(size, CAP[name])


if __name__ == "__main__":
    unittest.main()
