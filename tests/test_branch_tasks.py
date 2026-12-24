"""Tests of the delegation over the tasks of a branch plan (SPEC-0037, ADR-0038)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_plan_gate as gate  # noqa: E402  (module import: its test classes are not collected twice)
from mthlib import planflow  # noqa: E402

ROW = "| T-01 | 1 | `a.txt` | AC-01 |  | Hecho |"


def body(*rows: str) -> str:
    return ("## Objetivos\n\n| ID | Objetivo | Comprobación |\n|---|---|---|\n| B-01 | Algo | `true` |\n\n"
            "## Tareas\n\n| Tarea | Oleada | Ficheros | Criterios | Modelo | Hecho cuando |\n|---|---|---|---|---|---|\n"
            + "\n".join(rows) + "\n")


def problems(*rows: str) -> str:
    return " ".join(p.message for p in planflow.branch_tasks(body(*rows))[1])


class FormatTests(unittest.TestCase):
    def test_tasks_cite_objectives_or_criteria(self):
        # verifies: SPEC-0037/AC-14
        self.assertEqual(problems("| T-01 | 1 | `a` | B-01, SPEC-0037/AC-03, FM-01 | sonnet | x |"), "")
        self.assertIn("criterio inválido", problems("| T-01 | 1 | `a` | algo |  | x |"))
        self.assertIn("no es un objetivo", problems("| T-01 | 1 | `a` | B-09 |  | x |"))

    def test_an_unknown_objective_is_rejected_without_an_objectives_table(self):
        # verifies: SPEC-0037/AC-14
        text = body("| T-01 | 1 | `a` | B-01 |  | x |").replace("| Comprobación |\n|---|---|---|\n", "| Comprobación |\n")
        self.assertIn("no es un objetivo", " ".join(p.message for p in planflow.branch_tasks(text)[1]))

    def test_the_configured_ladder_decides_the_models(self):
        # verifies: SPEC-0037/AC-14
        text = body("| T-01 | 1 | `a` | B-01 | fable | x |")
        self.assertEqual(planflow.branch_tasks(text)[1], [])
        self.assertEqual(planflow.branch_tasks(text, ["fable"])[1], [])
        self.assertIn("fuera de models.ladder", planflow.branch_tasks(text, ["haiku"])[1][0].message)

    def test_an_unusable_row_is_reported(self):
        # verifies: SPEC-0037/AC-14
        self.assertIn("cuándo está hecha", problems("| T-01 | 1 | `a` | AC-01 |  |  |"))
        self.assertIn("mismo fichero", problems("| T-01 | 1 | `a` | AC-01 |  | x |", "| T-02 | 1 | `a` | AC-01 |  | x |"))
        self.assertIn("dañada", problems(ROW, "T-02 | 1 | `b` | AC-01 |  | x |"))


class CommandTests(unittest.TestCase):
    setUp = gate.GateFlowTests.setUp
    setUp_e2e = gate.GateFlowTests.setUp_e2e
    tearDown = gate.GateFlowTests.tearDown
    git = gate.GateFlowTests.git
    mth = gate.GateFlowTests.mth
    mark_verified = gate.GateFlowTests.mark_verified
    general_plan = gate.GateFlowTests.general_plan

    def manifest(self) -> str:
        path = self.work / ".work/tmp/t01.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"task": "T-01", "status": "done", "files": ["a.txt"], "criteria": ["AC-01"],
                                    "tests": [{"name": "t", "result": "pass"}], "decisions": [], "deviations": [],
                                    "questions": []}))
        return str(path)

    def test_the_wave_of_a_single_branch_plan_is_checked_and_verified(self):
        # verifies: SPEC-0037/AC-13
        self.mth("plan", "new", "bug", "--single")
        gate.fill(next(self.plans.glob("PLAN-*-bug.md")))
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0001")
        self.assertIn("1 tareas", self.mth("plan", "check"))
        self.assertIn("1 tareas", self.mth("plan", "check", "PLAN-0001"))
        self.assertIn("no es el plan", self.mth("plan", "check", "PLAN-0009", ok=False))
        self.assertEqual(self.mth("plan", "model", "PLAN-0001", "T-01").strip(), "sonnet")
        manifest = self.manifest()
        self.assertIn("no es el plan", self.mth("plan", "begin", "PLAN-0009", "--wave", "1", ok=False))
        (self.work / "before.txt").write_text("changed before the wave")
        self.mth("plan", "begin", "PLAN-0001", "--wave", "1")
        (self.work / "a.txt").write_text("x")
        out = self.mth("plan", "verify", "PLAN-0001", "--wave", "1", "--manifest", manifest)
        self.assertIn("verificada", out)
        self.assertNotIn("Sin línea base", out)
        self.assertIn("sonnet", self.mth("plan", "stats", "--spec", "PLAN-0001"))
        self.assertIn("No hay datos", self.mth("plan", "stats", "--spec", "PLAN-0009"))

    def test_a_child_uses_the_tasks_of_its_own_plan(self):
        # verifies: SPEC-0037/AC-13
        self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        self.mth("plan", "child", "PLAN-0001", "docs-guide")
        gate.fill(next((self.plans / "PLAN-0001-demo").glob("*.md")))
        self.mth("branch", "docs", "guide", "--child")
        self.assertIn("PLAN-0001-01-docs-guide", self.mth("plan", "check", "PLAN-0001"))
        out = self.mth("plan", "verify", "PLAN-0001", "--wave", "1", "--manifest", self.manifest(), ok=False)
        self.assertIn("mth plan begin PLAN-0001 --wave 1", out)

    def test_an_unreadable_plan_is_named(self):
        # verifies: SPEC-0037/FM-04
        self.mth("plan", "new", "bug", "--single")
        path = next(self.plans.glob("PLAN-*-bug.md"))
        gate.fill(path)
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0001")
        path.write_bytes(b"\xff\xfe")
        self.assertIn(path.name, self.mth("plan", "check", ok=False))

    def test_a_branch_without_a_branch_plan_is_told_so(self):
        # verifies: SPEC-0037/AC-13
        self.assertIn("no tiene un plan de rama", self.mth("plan", "check", ok=False))


if __name__ == "__main__":
    unittest.main()
