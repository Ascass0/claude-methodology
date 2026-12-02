"""The principles that apply in a phase of the work (SPEC-0029, ADR-0029)."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugins" / "methodology" / "scripts"))

from mthlib import principles  # noqa: E402
from mthlib.errors import MthError  # noqa: E402

DOCUMENT = """# Principios

## Índice

## 0. Precedencia
<!-- fases: nucleo -->

Ante un choque gana el primero.

## 1. Git
<!-- fases: git, revisar -->

### Ramas

- Las ramas parten de `development`. [script]
- Una rama de trabajo PUEDE tener hijas. [GitHub + hook]

### Commits

- **Temáticos:** agrupan por relación. [criterio]
- Conventional Commits [script + hook]:

  ```
  tipo(ámbito): resumen
  ```

- Los hallazgos se resuelven con la precedencia. [script en el formato; criterio en el resto]

## 2. Hecho
<!-- fases: cerrar -->

- [ ] Cumple los criterios.
| Nivel | Exige |
|---|---|
| Feature | Spec |
"""


def run_mth(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", str(ROOT / "plugins/methodology/scripts/mth"), "principles", *args],
                          capture_output=True, text=True, cwd=ROOT)


class PhaseRenderingTests(unittest.TestCase):
    def setUp(self):
        self.sections = principles.parse(DOCUMENT)

    def render(self, phase: str) -> str:
        return principles.render(self.sections, phase)

    def test_a_phase_omits_the_rules_only_a_tool_enforces(self):
        # verifies: SPEC-0029/AC-14
        out = self.render("git")
        for omitted in ("Las ramas parten de", "PUEDE tener hijas", "Conventional Commits", "tipo(ámbito)"):
            with self.subTest(omitted=omitted):
                self.assertNotIn(omitted, out)

    def test_a_phase_keeps_judgement_rules_mixed_rules_and_what_carries_no_mark(self):
        # verifies: SPEC-0029/AC-14
        git, closing, core = self.render("git"), self.render("cerrar"), self.render("nucleo")
        self.assertIn("**Temáticos:**", git)
        self.assertIn("se resuelven con la precedencia", git)  # a mark that also names a criterion
        self.assertIn("- [ ] Cumple los criterios.", closing)  # a checklist item has no enforcement mark
        self.assertIn("| Feature | Spec |", closing)
        self.assertIn("Ante un choque gana el primero.", core)

    def test_a_sub_heading_appears_only_with_a_rule_that_stays(self):
        # verifies: SPEC-0029/AC-14
        out = self.render("git")
        self.assertIn("### Commits", out)
        self.assertNotIn("### Ramas", out)

    def test_a_section_is_printed_by_each_phase_that_declares_it(self):
        # verifies: SPEC-0029/AC-14
        self.assertIn("## 1. Git", self.render("git"))
        self.assertIn("## 1. Git", self.render("revisar"))
        self.assertNotIn("## 1. Git", self.render("nucleo"))


class UnknownPhaseTests(unittest.TestCase):
    def test_an_unknown_phase_fails_naming_the_valid_ones_without_printing_rules(self):
        # verifies: SPEC-0029/AC-15
        # verifies: SPEC-0029/FM-09
        result = run_mth("inexistente")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        for phase in principles.PHASES:
            with self.subTest(phase=phase):
                self.assertIn(phase, result.stderr)

    def test_the_library_rejects_an_unknown_phase(self):
        # verifies: SPEC-0029/AC-15
        with self.assertRaises(MthError):
            principles.render(principles.parse(DOCUMENT), "otra")


class DeclaredPhaseTests(unittest.TestCase):
    def test_a_section_without_phases_is_rejected_naming_it(self):
        # verifies: SPEC-0029/AC-18
        # verifies: SPEC-0029/FM-10
        with self.assertRaises(MthError) as caught:
            principles.parse("## 0. Precedencia\n\nSin fases.\n")
        self.assertIn("§0 Precedencia", caught.exception.message)

    def test_a_section_with_an_unknown_phase_is_rejected_naming_it(self):
        # verifies: SPEC-0029/AC-18
        with self.assertRaises(MthError) as caught:
            principles.parse("## 0. Precedencia\n<!-- fases: nucleo, inventada -->\n")
        self.assertIn("inventada", caught.exception.message)

    def test_every_section_of_the_real_document_declares_a_valid_phase(self):
        # verifies: SPEC-0029/AC-18
        sections = principles.parse(principles.PRINCIPLES.read_text(encoding="utf-8"))
        self.assertEqual([s.number for s in sections], list(range(14)))
        covered = {phase for s in sections for phase in s.phases}
        self.assertEqual(covered, set(principles.PHASES))


class RealDocumentTests(unittest.TestCase):
    def test_no_phase_prints_a_rule_that_only_a_tool_enforces(self):
        # verifies: SPEC-0029/AC-14
        sections = principles.parse(principles.PRINCIPLES.read_text(encoding="utf-8"))
        checked = 0
        for phase in principles.PHASES:
            out = principles.render(sections, phase)
            for section in (s for s in sections if phase in s.phases):
                for block in principles._blocks(section.body):
                    if principles._mechanical_only(block):
                        checked += 1
                        with self.subTest(phase=phase, rule=block[0][:50]):
                            self.assertNotIn(block[0], out)
        self.assertGreater(checked, 30)

    def test_the_command_prints_several_phases_and_fails_before_printing_if_one_does_not_exist(self):
        # verifies: SPEC-0029/AC-14
        # verifies: SPEC-0029/AC-15
        several, unknown = run_mth("testear", "documentar"), run_mth("testear", "inventada")
        self.assertEqual(several.returncode, 0)
        self.assertIn("## 6. Tests", several.stdout)
        self.assertIn("## 7. Documentación", several.stdout)
        self.assertNotEqual(unknown.returncode, 0)
        self.assertEqual(unknown.stdout, "")

    def test_the_command_prints_a_phase_and_lists_them(self):
        # verifies: SPEC-0029/AC-14
        phase, listing = run_mth("testear"), run_mth("--list")
        self.assertEqual(phase.returncode, 0)
        self.assertIn("## 6. Tests", phase.stdout)
        self.assertEqual(listing.returncode, 0)
        for name in principles.PHASES:
            self.assertIn(name, listing.stdout)


if __name__ == "__main__":
    unittest.main()
