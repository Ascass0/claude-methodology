"""Warnings about badly grouped commits (SPEC-0035, ADR-0036): heuristic, never blocking."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_grouping  # noqa: E402
import test_mth  # noqa: E402
from mthlib import flow, grouping, groupingio  # noqa: E402
from mthlib.config import parse  # noqa: E402
from mthlib.errors import MthError  # noqa: E402
from mthlib.grouping import CommitInfo, FileChange  # noqa: E402
from mthlib.proc import CommandTimeout  # noqa: E402

CFG = parse(Path("."), 'version = 1\n[commands]\ntest = ""\n')


def fc(path: str, added: int = 5, removed: int = 0) -> FileChange:
    return FileChange(path, added, removed)


def commit(sha: str, header: str, *files: FileChange) -> CommitInfo:
    return CommitInfo(sha * 8, header, tuple(files))


class WarningTests(unittest.TestCase):
    def test_signal_a_spec_or_adr_mixed_with_implementation(self):
        # verifies: SPEC-0035/AC-07
        for impl in ("src/a.py", "plugins/m/catalog/a/meta.toml", "plugins/m/tools/t.py"):
            with self.subTest(impl=impl):
                found = grouping.commit_warnings([commit("a", "feat(x): mix", fc("specs/features/SPEC-0001-x.md"), fc(impl))], CFG)
                self.assertEqual(len(found), 1)
                self.assertIn("aaaaaaaa", found[0])
                self.assertIn("mezcla spec o ADR con implementación", found[0])

    def test_signal_a_ignores_tests_docs_and_changelog_next_to_a_spec(self):
        # verifies: SPEC-0035/AC-07
        files = [fc("specs/adr/process/ADR-0001-x.md"), fc("tests/test_a.py"), fc("docs/a.md"), fc("changes/feat-a.md")]
        self.assertEqual(grouping.commit_warnings([commit("a", "docs(adr): record", *files)], CFG), [])

    def test_signal_b_a_small_commit_over_files_already_touched(self):
        # verifies: SPEC-0035/AC-08
        first = commit("a", "feat(x): add x", fc("src/x.py", 80), fc("tests/test_x.py", 60), fc("docs/x.md", 5))
        fix = commit("b", "fix(x): handle empty", fc("src/x.py", 3, 1), fc("tests/test_x.py", 6))
        found = grouping.commit_warnings([first, fix], CFG)
        self.assertEqual(len(found), 1)
        self.assertIn("bbbbbbbb", found[0])
        self.assertIn("corrección del commit aaaaaaaa", found[0])

    def test_signal_b_names_the_latest_commit_that_touched_the_files(self):
        # verifies: SPEC-0035/AC-08
        a = commit("a", "feat: a", fc("src/a.py", 30), fc("src/b.py", 30))
        b = commit("b", "feat: b", fc("src/c.py", 30), fc("src/b.py", 30))
        c = commit("c", "fix: b again", fc("src/b.py", 2))
        found = grouping.commit_warnings([a, b, c], CFG)
        self.assertEqual(len(found), 1)
        self.assertIn("corrección del commit bbbbbbbb", found[0])

    def test_signal_b_does_not_fire_on_obvious_non_fixups(self):
        # verifies: SPEC-0035/AC-09
        first = commit("a", "feat: a", fc("src/a.py", 30), fc("docs/a.md", 4))
        cases = {
            "a new file": commit("b", "feat: b", fc("src/a.py", 2), fc("src/new.py", 2)),
            "over the line threshold": commit("b", "refactor: a", fc("src/a.py", 30, 11)),
            "over the file threshold": commit("b", "refactor: a", fc("src/a.py"), fc("docs/a.md"), fc("src/a.py"), fc("a1"), fc("a2")),
            "only the changelog": commit("b", "docs(changelog): fragment", fc("changes/feat-a.md")),
        }
        for name, second in cases.items():
            with self.subTest(case=name):
                self.assertEqual(grouping.commit_warnings([first, second], CFG), [])

    def test_the_first_commit_and_release_commits_are_never_flagged(self):
        # verifies: SPEC-0035/AC-09
        only = commit("a", "fix: small", fc("src/a.py", 1))
        self.assertEqual(grouping.commit_warnings([only], CFG), [])
        release = commit("b", "chore(release): v1.0.0", fc("src/a.py", 1), fc("specs/features/SPEC-0001-x.md"), fc("src/b.py"))
        self.assertEqual(grouping.commit_warnings([only, release], CFG), [])

    def test_empty_commits_and_no_commits(self):
        # verifies: SPEC-0035/FM-04
        self.assertEqual(grouping.commit_warnings([], CFG), [])
        self.assertEqual(grouping.commit_warnings([commit("a", "chore: empty")], CFG), [])


class ContainmentTests(unittest.TestCase):
    """A problem computing the warnings becomes a warning: it never stops integrate or review status."""

    def ctx(self):
        return SimpleNamespace(git=SimpleNamespace(), cfg=CFG)

    def test_a_failing_or_slow_git_degrades_to_a_warning(self):
        # verifies: SPEC-0035/FM-06
        # verifies: SPEC-0035/AC-10
        for error in (MthError("Falló: git show", hint="boom"), CommandTimeout("git no respondió"), OSError("sin permiso")):
            with self.subTest(error=type(error).__name__), mock.patch.object(groupingio, "commit_infos", side_effect=error):
                found = flow.grouping_warnings(self.ctx(), [("a" * 40, "feat: x")])
            self.assertEqual(len(found), 1)
            self.assertIn("No se pudieron calcular los avisos de agrupación", found[0])

    def test_a_missing_external_ref_degrades_review_status_to_a_warning(self):
        # verifies: SPEC-0035/FM-06
        git = SimpleNamespace(remote_ref=lambda branch: f"origin/{branch}", ok=lambda *args: True)
        ctx = SimpleNamespace(git=git, cfg=CFG, own_commits=mock.Mock(side_effect=MthError("No existe la referencia externa x.")))
        info = SimpleNamespace(flow="feature", kind="feat", is_child=False)
        with mock.patch.object(flow.branches, "target_of", return_value="development"):
            found = flow.branch_grouping_warnings(ctx, info)
        self.assertEqual(len(found), 1)
        self.assertIn("No existe la referencia externa", found[0])

    def test_a_subject_with_control_characters_is_cleaned(self):
        # verifies: SPEC-0035/AC-13
        first = commit("a", "feat: add", fc("src/x.py", 50))
        fix = commit("b", "fix: \x1b[2Jfix", fc("src/x.py", 1))
        found = grouping.commit_warnings([first, fix], CFG)
        self.assertEqual(len(found), 1)
        self.assertNotIn("\x1b", found[0])


class WarningFlowTests(test_grouping.FlowCase):
    """The commands against a real repository and the fake gh of the end-to-end tests."""

    def make_branch(self):
        self.mth("branch", "chore", "mixed")
        test_mth._write(self.work / "specs/features/SPEC-0001-x.md", "# SPEC-0001 · X\n")
        (self.work / "impl.py").write_text("x = 1\n")
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--summary", "spec and code together", "--body", "Mixed.", "--refs", "n/a")
        (self.work / "impl.py").write_text("x = 2\n")
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--summary", "tweak the code", "--body", "Tweak.", "--refs", "n/a")

    def test_integrate_warns_and_still_integrates(self):
        # verifies: SPEC-0035/AC-07
        # verifies: SPEC-0035/AC-08
        # verifies: SPEC-0035/AC-10
        self.make_branch()
        out = self.mth("integrate", "--title", "chore: mixed", "--summary", "Mezcla.")
        self.assertIn("mezcla spec o ADR con implementación", out)
        self.assertIn("puede ser una corrección del commit", out)
        self.assertIn("integrada en development", out)
        self.assertEqual(self.git("branch", "--list", "chore/mixed"), "")

    def test_a_branch_without_own_commits_has_no_warnings(self):
        # verifies: SPEC-0035/AC-10
        # verifies: SPEC-0035/FM-04
        self.mth("branch", "chore", "empty")
        self.assertNotIn("mezcla", self.mth("review", "status"))

    def test_a_merge_commit_is_not_flagged(self):
        # verifies: SPEC-0035/AC-09
        # verifies: SPEC-0035/FM-04
        self.mth("branch", "chore", "tidy")
        (self.work / "tidy.txt").write_text("t\n")
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--summary", "tidy up", "--body", "Tidy.", "--refs", "n/a")
        self.git("checkout", "-q", "development")
        test_mth._write(self.work / "specs/features/SPEC-0001-x.md", "# SPEC-0001 · X\n")
        (self.work / "dev.py").write_text("x = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "dev: spec and code together")
        self.git("push", "-q", "origin", "development")
        self.git("checkout", "-q", "chore/tidy")
        self.mth("sync")
        self.assertEqual(len(self.git("rev-list", "--merges", "origin/development..HEAD").split()), 1)  # the sync merge
        out = self.mth("review", "status")
        self.assertNotIn("mezcla", out)
        self.assertNotIn("corrección", out)

    def test_review_status_shows_the_warnings_for_the_reviewers(self):
        # verifies: SPEC-0035/AC-11
        self.make_branch()
        out = self.mth("review", "status")
        self.assertIn("mezcla spec o ADR con implementación", out)
        self.assertIn("puede ser una corrección del commit", out)


if __name__ == "__main__":
    unittest.main()
