"""Tests of the measurable objectives and the continuous execution of a plan (SPEC-0040, ADR-0041)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_plan_gate as gate  # noqa: E402  (module import: its test classes are not collected twice)
from mthlib import objectives, plans, proc, stopgate  # noqa: E402


class FormatTests(unittest.TestCase):
    def test_a_phase_without_objective_or_check_is_rejected(self):
        # verifies: SPEC-0040/AC-01
        self.assertEqual(plans.check(gate.GENERAL), [])
        without_phase = gate.GENERAL.replace("| O-02 | 2 | Hay código | Los tests |\n", "")
        self.assertIn("fase 2", " ".join(map(str, plans.check(without_phase))))
        without_check = gate.GENERAL.replace("| Hay código | Los tests |", "| Hay código |  |")
        self.assertIn("incompleta", " ".join(map(str, plans.check(without_check))))

    def test_evidence_is_needed_to_meet_an_objective(self):
        # verifies: SPEC-0040/AC-04
        self.assertEqual(objectives.unmet(gate.GENERAL), ["O-01", "O-02"])
        self.assertEqual(objectives.unmet(gate.GENERAL + "\nCumplido: `O-01` — \nCumplido: `O-02` — tests\n"), ["O-01"])

    def test_a_check_that_fails_times_out_or_cannot_run_is_not_met(self):
        # verifies: SPEC-0040/FM-01
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(proc.run_check("true", Path(folder), 5))
            self.assertIn("código 3", proc.run_check("echo boom; exit 3", Path(folder), 5))
            self.assertIn("no terminó", proc.run_check("sleep 5", Path(folder), 0.2))
            self.assertIn("no se pudo lanzar", proc.run_check("true", Path(folder) / "missing", 5))
            # verifies: SPEC-0040/FM-06
            self.assertIn("más de 100 bytes", proc.run_check("yes", Path(folder), 5, max_output=100))
            self.assertIn("más de 100 bytes", proc.run_check("head -c 1000 /dev/zero", Path(folder), 5, max_output=100))
            self.assertIsNone(proc.run_check("(sleep 1; touch late) &", Path(folder), 5))
            time.sleep(1.3)
            self.assertFalse((Path(folder) / "late").exists())


    def test_a_terminated_caller_leaves_no_check_running(self):
        # verifies: SPEC-0040/FM-06
        scripts = HERE.parent / "plugins" / "methodology" / "scripts"
        code = ("import sys; from pathlib import Path; from mthlib import proc; "
                "proc.run_check('touch started; sleep 1; touch late', Path(sys.argv[1]), 30)")
        with tempfile.TemporaryDirectory() as folder:
            caller = subprocess.Popen([sys.executable, "-c", code, folder], cwd=scripts)
            deadline = time.monotonic() + 10
            while not (Path(folder) / "started").exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            caller.terminate()
            self.assertNotEqual(caller.wait(timeout=10), 0)
            time.sleep(1.3)
            self.assertFalse((Path(folder) / "late").exists())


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

    def fix(self, command: str) -> Path:
        self.mth("plan", "new", "bug", "--single")
        path = next(self.plans.glob("PLAN-*-bug.md"))
        gate.fill(path)
        path.write_text(path.read_text().replace("| `true` |", f"| `{command}` |"))
        return path

    def commit_file(self) -> None:
        (self.work / "done.txt").write_text("x")
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--summary", "add done", "--body", "A file.", "--refs", "n/a")

    def stop(self) -> dict:
        event = json.dumps({"cwd": str(self.work)})
        with mock.patch("builtins.print") as printed:
            self.assertEqual(stopgate.main(event), 0)
        return json.loads(printed.call_args.args[0]) if printed.called else {}

    def test_a_branch_needs_objectives_with_a_command(self):
        # verifies: SPEC-0040/AC-02
        path = self.fix("true")
        path.write_text(path.read_text().replace("| `true` |", "| que funcione |"))
        self.assertIn("comando", self.mth("branch", "fix", "bug", "--plan", "PLAN-0001", ok=False))
        self.assertEqual(self.git("branch", "--list", "fix/bug"), "")

    def test_a_failing_check_blocks_the_merge(self):
        # verifies: SPEC-0040/AC-03
        path = self.fix("test -f fixed.txt")
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0001")
        self.commit_file()
        self.assertIn("Objetivos sin cumplir", self.mth("integrate", "--title", "fix: bug", "--summary", "S.", ok=False))
        self.assertIn("✗ B-01", self.mth("plan", "goals", ok=False))
        path.write_text(path.read_text().replace("test -f fixed.txt", "test -f done.txt"))
        self.assertIn("✓ B-01", self.mth("plan", "goals"))
        self.mth("integrate", "--title", "fix: bug", "--summary", "S.")

    def test_a_check_the_guard_blocks_is_not_run(self):
        # verifies: SPEC-0040/AC-09
        self.fix("touch ran.txt && git push --force")
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0001")
        # verifies: SPEC-0040/FM-04
        self.assertIn("el guard lo bloquea", self.mth("plan", "goals", ok=False))
        self.assertFalse((self.work / "ran.txt").exists())

    def docs_child(self, command: str) -> Path:
        """A feature with its documentation child checked out and committed; returns the general plan."""
        path = self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        self.mth("plan", "child", "PLAN-0001", "docs-guide")
        child = next((self.plans / "PLAN-0001-demo").glob("*.md"))
        gate.fill(child)
        child.write_text(child.read_text().replace("| `true` |", f"| `{command}` |"))
        self.mth("branch", "docs", "guide", "--child")
        self.commit_file()
        return path

    def test_a_child_is_held_to_the_checks_of_its_plan(self):
        # verifies: SPEC-0040/AC-03
        self.docs_child("test -f missing.txt")
        args = ("integrate", "--title", "docs: add guide", "--summary", "S.")
        self.assertIn("Objetivos sin cumplir: B-01", self.mth(*args, ok=False))
        next((self.plans / "PLAN-0001-demo").glob("*.md")).unlink()
        self.assertIn("Falta el plan de la rama", self.mth(*args, ok=False))

    def test_the_parent_waits_for_the_evidence_of_every_objective(self):
        # verifies: SPEC-0040/AC-04
        path = self.docs_child("true")
        self.mth("integrate", "--title", "docs: add guide", "--summary", "S.")
        path.write_text(path.read_text() + "\nDescartada: `feat-code` — no hace falta\nCumplido: `O-01` — guía\n")
        args = ("integrate", "--title", "docs(x): add x", "--summary", "S.")
        self.assertIn("Objetivos sin cumplir: O-02", self.mth(*args, ok=False))
        path.write_text(path.read_text() + "Cumplido: `O-02` — descartado\n")
        self.mth(*args)

    def test_a_hotfix_is_held_to_its_checks(self):
        # verifies: SPEC-0040/AC-03
        cfg = self.work / ".claude/methodology.toml"
        cfg.write_text(gate.set_required(cfg.read_text(), "changes", '["hotfix"]'))
        spec = self.work / "specs/features/SPEC-0001-demo.md"
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text("# SPEC-0001 · Demo\n\n- Estado: borrador\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "chore: require hotfix fragments")
        self.git("push", "-q", "origin", "HEAD")
        for command in (("checkout", "-q", "main"), ("merge", "-q", "development"), ("push", "-q", "origin", "main"),
                        ("checkout", "-q", "development")):
            self.git(*command)
        self.fix("test -f missing.txt")
        self.mth("plan", "agree", "PLAN-0001")
        self.mth("branch", "hotfix", "bug", "--plan", "PLAN-0001")
        fragment = self.work / "changes/hotfix-bug.md"
        fragment.parent.mkdir(exist_ok=True)
        fragment.write_text("---\nbump: patch\nrefs: SPEC-0001\n---\n### Corregido\n- Algo.\n")
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--summary", "add note", "--body", "A note.", "--refs", "n/a")
        self.assertIn("B-01", self.mth("hotfix", "finish", ok=False))

    def test_only_full_autonomy_blocks_the_end_of_the_turn(self):
        # verifies: SPEC-0040/AC-05
        self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        cfg = self.work / ".claude/methodology.toml"
        self.assertIn('level = "full"', cfg.read_text())
        cfg.write_text(cfg.read_text().replace('level = "full"', 'level = "until-pr"'))
        self.assertEqual(self.stop(), {})

    def test_editing_a_new_file_counts_as_progress(self):
        # regression: SPEC-0040/AC-07 ignored edits of untracked files
        self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        new = self.work / "new.txt"
        for length in range(1, 6):
            new.write_text("x" * length)
            self.assertEqual(self.stop()["decision"], "block")

    def test_only_a_running_plan_is_paused(self):
        # verifies: SPEC-0040/AC-06
        self.general_plan()
        self.assertIn("en curso", self.mth("plan", "pause", "PLAN-0001", "x", "--reason", "persona", ok=False))
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        self.assertIn("explicación", self.mth("plan", "pause", "PLAN-0001", " ", "--reason", "persona", ok=False))

    def test_a_damaged_objectives_table_does_not_close_the_plan(self):
        # regression: plan done accepted a plan whose objectives could not be read
        path = self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        path.write_text(path.read_text().replace("| Objetivo funcional |", "| Meta |"))
        self.assertIn("objetivos", self.mth("plan", "done", "PLAN-0001", ok=False))

    def refused(self, command: str) -> str:
        self.fix(command)
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0001")
        self.commit_file()
        return self.mth("integrate", "--title", "fix: bug", "--summary", "S.", ok=False)

    def test_a_damaged_branch_plan_does_not_merge(self):
        # verifies: SPEC-0040/FM-05
        path = self.fix("true")
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0001")
        self.commit_file()
        good = path.read_text()
        for damaged in (good.replace("## Commits previstos", "## Commits"), good.replace("|---|---|---|\n", ""),
                        good.replace("| B-01 |", "B-01 |")):
            path.write_text(damaged)
            out = self.mth("integrate", "--title", "fix: bug", "--summary", "S.", ok=False)
            self.assertNotIn("integrada", out)

    def test_a_check_that_changes_versioned_files_does_not_merge(self):
        # verifies: SPEC-0040/FM-07
        self.assertIn("ha cambiado", self.refused("echo more >> done.txt"))

    def test_a_row_that_fell_out_of_its_table_is_not_silently_skipped(self):
        # verifies: SPEC-0040/FM-05
        path = self.fix("true")
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0001")
        path.write_text(path.read_text().replace("| B-01 | Algo | `true` |", "| B-01 | Algo | `true` |\nB-02 | Otro | `false` |"))
        self.commit_file()
        self.assertIn("objetivos", self.mth("integrate", "--title", "fix: bug", "--summary", "S.", ok=False))

    def test_damaged_general_objectives_do_not_merge_the_feature(self):
        # verifies: SPEC-0040/FM-05
        path = self.docs_child("true")
        self.mth("integrate", "--title", "docs: add guide", "--summary", "S.")
        path.write_text(path.read_text().replace("| Objetivo funcional |", "| Meta |")
                        + "\nDescartada: `feat-code` — no hace falta\n")
        out = self.mth("integrate", "--title", "docs(x): add x", "--summary", "S.", ok=False)
        self.assertIn("objetivos del plan general no sirven", out)

    def test_a_check_that_commits_does_not_merge(self):
        # verifies: SPEC-0040/FM-07
        script = self.work / ".work/tmp/move.sh"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("git commit -q --no-verify --allow-empty -m 'chore: moved'\n")
        self.assertIn("ha cambiado", self.refused("sh .work/tmp/move.sh"))

    def test_editing_a_tracked_file_or_the_plan_counts_as_progress(self):
        # verifies: SPEC-0040/AC-07
        path = self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        tracked = self.work / self.git("ls-files").split()[0]
        for edit in (tracked, path):
            for _ in range(3):
                self.stop()
            edit.write_text(edit.read_text() + "\n# progress\n")
            self.assertEqual(self.stop().get("decision"), "block", edit.name)

    def test_a_versioned_plan_is_neither_run_nor_followed(self):
        # verifies: SPEC-0040/FM-08
        path = self.fix("touch ran.txt")
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0001")
        self.git("add", "-f", path.relative_to(self.work).as_posix())
        self.assertIn("versionado", self.mth("plan", "goals", ok=False))
        self.assertFalse((self.work / "ran.txt").exists())
        self.assertIn("versionado", self.stop()["systemMessage"])

    def test_a_plan_behind_a_versioned_link_is_neither_run_nor_followed(self):
        # verifies: SPEC-0040/FM-08
        path = self.fix("touch ran.txt")
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0001")
        committed = self.work / "brought"
        path.parent.rename(committed)
        path.parent.symlink_to(committed, target_is_directory=True)
        self.git("add", "-f", "brought")
        self.assertIn("enlace simbólico", self.mth("plan", "goals", ok=False))
        self.assertFalse((self.work / "ran.txt").exists())
        self.assertIn("enlace", self.stop()["systemMessage"])

    def test_a_check_the_autonomy_level_would_confirm_is_not_run(self):
        # verifies: SPEC-0040/AC-09
        self.fix("touch ran.txt && git push")
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0001")
        cfg = self.work / ".claude/methodology.toml"
        cfg.write_text(cfg.read_text().replace('level = "full"', 'level = "supervised"'))
        self.assertIn("requiere confirmación", self.mth("plan", "goals", ok=False))
        self.assertFalse((self.work / "ran.txt").exists())

    def test_a_damaged_hook_state_is_reset(self):
        # verifies: SPEC-0040/FM-09
        self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        state = self.work / ".work/tmp/stopgate.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text("{")
        self.assertIn("reiniciado", self.stop()["systemMessage"])
        self.assertEqual(self.stop()["decision"], "block")

    def test_done_waits_for_the_general_objectives(self):
        # verifies: SPEC-0040/AC-04
        path = self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        self.assertIn("O-01", self.mth("plan", "done", "PLAN-0001", ok=False))
        self.general_plan_copy = path.read_text()
        self.mth("plan", "done", "PLAN-0001", "--abandon")
        path.write_text(self.general_plan_copy)
        path.write_text(path.read_text() + "\nCumplido: `O-01` — a\nCumplido: `O-02` — b\n")
        self.mth("plan", "done", "PLAN-0001")

    def test_a_running_plan_blocks_the_end_of_the_turn(self):
        # verifies: SPEC-0040/AC-05
        self.general_plan()
        self.assertEqual(self.stop(), {})
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        answer = self.stop()
        self.assertEqual(answer["decision"], "block")
        self.assertIn("O-01", answer["reason"])

    def test_a_paused_plan_lets_the_turn_end(self):
        # verifies: SPEC-0040/AC-06
        self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        self.mth("plan", "pause", "PLAN-0001", "nope", "--reason", "cansancio", ok=False)
        self.mth("plan", "pause", "PLAN-0001", "falta una decisión", "--reason", "persona")
        self.assertEqual(self.stop(), {})
        self.mth("plan", "resume", "PLAN-0001")
        self.assertEqual(self.stop()["decision"], "block")

    def test_three_blocks_without_progress_let_the_turn_end(self):
        # verifies: SPEC-0040/AC-07
        self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        self.assertEqual([self.stop()["decision"] for _ in range(3)], ["block"] * 3)
        # verifies: SPEC-0040/FM-03
        self.assertIn("sin progreso", self.stop()["systemMessage"])
        (self.work / "progress.txt").write_text("x")
        self.assertEqual(self.stop()["decision"], "block")

    def test_a_broken_hook_lets_the_turn_end(self):
        # verifies: SPEC-0040/AC-08
        self.general_plan()
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        (self.work / ".work/tmp/stopgate.json").mkdir(parents=True)  # the count cannot be kept
        # verifies: SPEC-0040/FM-02
        answer = self.stop()
        self.assertNotIn("decision", answer)
        self.assertIn("no disponible", answer["systemMessage"])
        logs = "".join(f.read_text() for f in (self.work / ".git").rglob("*.jsonl"))
        self.assertIn("stop.error", logs)

    def test_the_hook_is_wired(self):
        # verifies: SPEC-0040/AC-05
        hooks = json.loads((HERE.parent / "plugins/methodology/hooks/hooks.json").read_text())["hooks"]
        command = hooks["Stop"][0]["hooks"][0]["command"]
        self.assertTrue(command.endswith(" stop"))
        mth = HERE.parent / "plugins/methodology/scripts/mth"
        done = subprocess.run(["sh", str(mth), "stop"], input="{", capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0)


if __name__ == "__main__":
    unittest.main()
