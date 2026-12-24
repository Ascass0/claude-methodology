"""Tests of the two-level plans (SPEC-0037, ADR-0038): formats and the gates of branch, commit and integrate."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_plan_gate as gate  # noqa: E402  (module import: its test classes are not collected twice)
from mthlib import planflow, plans  # noqa: E402
from mthlib.errors import MthError  # noqa: E402
from mthlib.git import Git  # noqa: E402


def filled(template: str) -> str:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "p.md"
        path.write_text(template.format(ident="PLAN-0001", title="Demo", today="2026-12-24"), encoding="utf-8")
        gate.fill(path)
        return path.read_text(encoding="utf-8")


class FormatTests(unittest.TestCase):
    def test_a_general_plan_starts_with_documentation(self):
        # verifies: SPEC-0037/AC-01
        self.assertEqual(plans.check(gate.GENERAL), [])
        swapped = gate.GENERAL.replace("`docs-guide`", "`feat-first`")
        self.assertIn("documentación", " ".join(map(str, plans.check(swapped))))
        empty = "\n".join(line for line in gate.GENERAL.splitlines() if not line.startswith(("| 1 |", "| 2 |")))
        self.assertIn("documentación", " ".join(map(str, plans.check(empty))))

    def test_an_oversized_or_outside_plan_is_rejected(self):
        # verifies: SPEC-0037/AC-09
        with tempfile.TemporaryDirectory() as folder:
            big = Path(folder) / "PLAN-0001-big.md"
            big.write_text("x" * (plans.MAX_BYTES + 1), encoding="utf-8")
            with self.assertRaises(MthError):
                plans.raw(big)
            with self.assertRaises(MthError):
                plans.find(Path(folder), "../escape")
            general = Path(folder) / "PLAN-0002-demo.md"
            general.write_text(gate.GENERAL, encoding="utf-8")
            for name in ("docs-../../x", "../docs-x", "docs-x/y", "docs-x\n"):
                with self.subTest(name=name), self.assertRaises(MthError):
                    planflow.create_child(general, name)
            self.assertEqual(sorted(p.name for p in Path(folder).rglob("*")), [big.name, general.name])

    def test_a_merge_made_outside_mth_counts_only_as_subject(self):
        # regression: SPEC-0037/AC-04 only recognised the merge line of mth
        child = "feat/x--docs-guide"
        for subject in (f"Merge pull request #2 from o/{child}", f"Merge branch '{child}' into 'feat/x'",
                        f"Merge branch '{child}' into feat/x", f"docs: add guide (#3)\n\nMerge {child} into feat/x."):
            with self.subTest(subject=subject):
                self.assertEqual(planflow.integrated_children(f"\0{subject}\n", "feat/x"), ["docs-guide"])
                quoted = f"\0chore: other\n\nNote.\n{subject}\n"
                self.assertEqual(planflow.integrated_children(quoted, "feat/x"), [])


class FlowTests(unittest.TestCase):
    setUp_gate = gate.GateFlowTests.setUp
    setUp_e2e = gate.GateFlowTests.setUp_e2e
    tearDown = gate.GateFlowTests.tearDown
    git = gate.GateFlowTests.git
    mth = gate.GateFlowTests.mth
    mark_verified = gate.GateFlowTests.mark_verified
    general_plan = gate.GateFlowTests.general_plan

    def setUp(self):
        self.setUp_gate()

    def feature(self) -> Path:
        path = self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        return path

    def child_plan(self, name: str) -> None:
        self.mth("plan", "child", "PLAN-0001", name)
        gate.fill(next((self.plans / "PLAN-0001-demo").glob(f"*-{name}.md")))

    def commit_file(self, name: str) -> None:
        (self.work / name).write_text("x")
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--summary", f"add {name}", "--body", "A file.", "--refs", "n/a")

    def test_a_feature_needs_a_general_plan(self):
        # verifies: SPEC-0037/AC-02
        self.mth("plan", "new", "solo", "--single")
        path = next(self.plans.glob("PLAN-*-solo.md"))
        gate.fill(path)
        self.mth("plan", "agree", "PLAN-0001")
        self.assertIn("plan general", self.mth("branch", "feat", "x", "--plan", "PLAN-0001", ok=False))

    def test_the_parent_is_born_clean_and_documentation_brings_the_fragment(self):
        # verifies: SPEC-0037/AC-10
        self.require_fragments()
        self.feature()
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.child_plan("docs-guide")
        self.mth("branch", "docs", "guide", "--child")
        self.assertTrue((self.work / "changes/feat-x.md").is_file())

    def test_a_child_needs_its_plan_and_documentation_goes_first(self):
        # verifies: SPEC-0037/AC-03
        self.feature()
        self.assertIn("Falta el plan", self.mth("branch", "docs", "guide", "--child", ok=False))
        # verifies: SPEC-0037/AC-04
        self.child_plan("feat-code")
        self.assertIn("docs-guide", self.mth("branch", "feat", "code", "--child", ok=False))
        self.assertEqual(self.git("branch", "--list", "feat/x--*"), "")

    def test_the_parent_takes_no_commits(self):
        # verifies: SPEC-0037/AC-11
        self.feature()
        (self.work / "own.txt").write_text("x")
        self.git("add", "-A")
        out = self.mth("commit", "--type", "chore", "--summary", "add own", "--body", "A file.", "--refs", "n/a", ok=False)
        self.assertIn("rama padre", out)

    def test_the_parent_waits_for_every_phase(self):
        # verifies: SPEC-0037/AC-06
        path = self.feature()
        self.child_plan("docs-guide")
        self.mth("branch", "docs", "guide", "--child")
        self.commit_file("guide.txt")
        self.mth("integrate", "--title", "docs: add guide", "--summary", "S.")
        self.assertIn("feat-code", self.mth("integrate", "--title", "feat(x): add x", "--summary", "S.", ok=False))
        path.write_text(path.read_text() + "\nDescartada: `feat-code` — no hace falta\nCumplido: `O-01` — guía\nCumplido: `O-02` — descartado\n")
        self.assertNotIn("Faltan fases", self.mth("integrate", "--title", "docs(x): add x", "--summary", "S."))

    def test_a_fix_needs_a_plan_but_no_agreement(self):
        # verifies: SPEC-0037/AC-05
        self.mth("plan", "new", "bug", "--single")
        self.assertIn("incompleto", self.mth("branch", "fix", "bug", "--plan", "PLAN-0001", ok=False))
        gate.fill(next(self.plans.glob("PLAN-*-bug.md")))
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0001")
        self.assertIn("en curso", next(self.plans.glob("PLAN-*-bug.md")).read_text())
        # verifies: SPEC-0037/AC-07
        self.assertIn("feat/", self.mth("branch", "test", "more", "--child", ok=False))

    def test_a_hotfix_needs_an_agreed_plan(self):
        # verifies: SPEC-0037/AC-12
        self.mth("plan", "new", "urgent", "--single")
        gate.fill(next(self.plans.glob("PLAN-*-urgent.md")))
        self.assertIn("«borrador»", self.mth("branch", "hotfix", "urgent", "--plan", "PLAN-0001", ok=False))

    def test_an_old_work_plan_in_a_spec_is_still_validated(self):
        # verifies: SPEC-0037/AC-08
        spec = self.work / "specs/features/SPEC-0001-demo.md"
        spec.parent.mkdir(parents=True, exist_ok=True)
        table = "## Plan de trabajo\n\n| Tarea | Oleada | Ficheros | Criterios |\n|---|---|---|---|\n| T-01 | 1 | `a.py` | AC-01 |\n"
        spec.write_text("# SPEC-0001 · Demo\n\n- Estado: borrador\n\n## Criterios\n\n- **AC-01**: algo.\n\n" + table)
        self.mth("trace")
        spec.write_text(spec.read_text() + "| T-02 | 1 | `a.py` | AC-01 |\n")
        self.assertIn("mismo fichero", self.mth("trace", ok=False))

    def test_an_incomplete_child_plan_is_rejected(self):
        # verifies: SPEC-0037/FM-01
        self.feature()
        self.mth("plan", "child", "PLAN-0001", "docs-guide")
        self.assertIn("incompleto", self.mth("branch", "docs", "guide", "--child", ok=False))

    def test_an_unreadable_plan_closes_the_gates(self):
        # verifies: SPEC-0037/FM-04
        path = self.feature()
        path.write_text(path.read_text().replace("- Estado: en curso", "- Estado: roto"))
        self.assertIn("ilegibles", self.mth("branch", "feat", "code", "--child", ok=False))
        (self.work / "own.txt").write_text("x")
        self.git("add", "-A")
        self.assertIn("ilegibles", self.mth("commit", "--type", "chore", "--summary", "add own", "--body", "B.", "--refs", "n/a", ok=False))

    def test_a_general_plan_is_not_a_branch_plan_and_old_plans_keep_their_rules(self):
        # regression: verifier findings on SPEC-0037 (general plan for a hotfix, old plan read as a branch plan)
        self.general_plan()
        self.assertIn("plan general", self.mth("branch", "hotfix", "u", "--plan", "PLAN-0001", ok=False))
        old = "## Idea\n\n## Tareas\n\n## Agentes a instalar\n\n## Commits previstos\n"
        self.assertFalse(planflow.is_branch_plan(old))

    def integrate_docs(self) -> None:
        self.child_plan("docs-guide")
        self.mth("branch", "docs", "guide", "--child")
        self.commit_file("guide.txt")
        self.mth("integrate", "--title", "docs: add guide", "--summary", "S.")

    def require_fragments(self) -> None:
        cfg = self.work / ".claude/methodology.toml"
        cfg.write_text(gate.set_required(cfg.read_text(), "changes", '["feat"]'))
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "chore: require fragments")
        self.git("push", "-q", "origin", "HEAD")

    def test_a_child_without_commits_is_not_integrated(self):
        # regression: SPEC-0037/AC-04
        self.feature()
        self.child_plan("docs-guide")
        self.mth("branch", "docs", "guide", "--child")
        self.git("checkout", "-q", "feat/x")
        self.child_plan("feat-code")
        self.assertIn("docs-guide", self.mth("branch", "feat", "code", "--child", ok=False))

    def test_a_filled_fragment_is_not_overwritten(self):
        # regression: verifier finding on SPEC-0037/AC-10
        self.require_fragments()
        self.feature()
        self.integrate_docs()
        fragment = self.work / "changes/feat-x.md"
        fragment.write_text("filled\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "docs: fill fragment")
        self.mth("branch", "docs", "guide", "--child")
        self.assertEqual(fragment.read_text(), "filled\n")

    def test_a_general_feature_rejects_a_spec_before_writing(self):
        # regression: verifier finding on SPEC-0037/AC-10
        spec = self.work / "specs/features/SPEC-0001-demo.md"
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text("# SPEC-0001 · Demo\n\n- Estado: borrador\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "docs: add spec")
        self.git("push", "-q", "origin", "HEAD")
        path = self.general_plan()
        before = path.read_text()
        self.assertIn("--spec", self.mth("branch", "feat", "x", "--plan", "PLAN-0001", "--spec", "SPEC-0001", ok=False))
        self.assertEqual((path.read_text(), self.git("branch", "--list", "feat/x")), (before, ""))

    def test_without_required_plans_the_parent_gets_its_fragment(self):
        # regression: verifier finding on SPEC-0037/AC-10
        self.require_fragments()
        cfg = self.work / ".claude/methodology.toml"
        cfg.write_text(gate.set_required(cfg.read_text(), "plans", "[]"))
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "chore: no plans")
        self.git("push", "-q", "origin", "HEAD")
        self.mth("branch", "feat", "x")
        self.assertTrue((self.work / "changes/feat-x.md").is_file())

    def test_the_parent_only_concludes_a_merge_of_development(self):
        # regression: SPEC-0037/AC-11 must let the conflicts of `mth sync` be committed
        for source, allowed in (("other", False), ("development", True)):
            with self.subTest(source=source):
                if not allowed:
                    self.feature()
                self.git("checkout", "-q", "-b", f"tmp-{source}", "development")
                (self.work / f"{source}.txt").write_text("x")
                self.git("add", "-A")
                self.git("commit", "-q", "--no-verify", "-m", "chore: advance")
                if allowed:
                    self.git("push", "-q", "origin", "HEAD:development")
                self.git("checkout", "-q", "feat/x")
                self.git("merge", "-q", "--no-ff", "--no-commit", f"tmp-{source}")
                out = self.mth("commit", "--type", "chore", "--summary", "merge it", "--body", "B.", "--refs", "n/a",
                               ok=allowed)
                if not allowed:
                    self.assertIn("rama padre", out)
                    self.git("merge", "--abort")

    def test_a_damaged_phase_table_closes_the_gates(self):
        # verifies: SPEC-0037/FM-05
        path = self.feature()
        good = path.read_text()
        rows = [line for line in good.splitlines() if line.startswith("| 2 |")]
        for damaged in (good.replace("Rama hija", "Rama"), good.replace("|---|---|---|---|\n", ""),
                        good.replace(rows[0], "| 2 | `feat-code` |"), good.replace(rows[0], rows[0].lstrip("| "))):
            path.write_text(damaged)
            self.assertIn("tabla de fases", self.mth("branch", "docs", "guide", "--child", ok=False))

    def test_a_feature_without_a_running_plan_closes_the_gates(self):
        # verifies: SPEC-0037/FM-06
        path = self.feature()
        path.write_text(path.read_text().replace("- Estado: en curso", "- Estado: ejecutado"))
        self.assertIn("Ningún plan en curso", self.mth("branch", "docs", "guide", "--child", ok=False))
        (self.work / "own.txt").write_text("x")
        self.git("add", "-A")
        out = self.mth("commit", "--type", "chore", "--summary", "add own", "--body", "B.", "--refs", "n/a", ok=False)
        self.assertIn("Ningún plan en curso", out)

    def test_commit_outside_the_branch_model_still_works(self):
        # regression: mth commit failed on a branch outside the model
        self.git("checkout", "-q", "-b", "spike/try")
        self.commit_file("spike.txt")


if __name__ == "__main__":
    unittest.main()
