"""Tests of verifying before committing (SPEC-0038, ADR-0039)."""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_mth  # noqa: E402  (module import: its test classes are not collected twice)
from test_secrets import install_fake  # noqa: E402
from mthlib import flow, ready  # noqa: E402
from mthlib.errors import MthError  # noqa: E402
from mthlib.git import Git  # noqa: E402

COMMIT = ("commit", "--type", "chore", "--summary", "add file", "--body", "A file.", "--refs", "n/a")
INTEGRATE = ("integrate", "--title", "chore: add file", "--summary", "S.")


class ReadyTests(unittest.TestCase):
    setUp_base = test_mth.EndToEndTests.setUp
    tearDown = test_mth.EndToEndTests.tearDown
    git = test_mth.EndToEndTests.git
    mth = test_mth.EndToEndTests.mth
    mark_verified = test_mth.EndToEndTests.mark_verified
    report = test_mth.EndToEndTests.report

    def setUp(self):
        self.setUp_base()
        self.mth("init")
        self.cfg = self.work / ".claude/methodology.toml"
        self.cfg.write_text(test_mth.without_plan_gate(self.cfg.read_text()).replace('test = ""', 'test = "test ! -f broken"'))
        self.git("add", "-A")
        self.mth(*COMMIT)
        self.mth("integrate", "--title", "chore(methodology): adopt claude-methodology", "--summary", "Adopción.")
        self.git("checkout", "-q", "development")
        self.git("pull", "-q")
        self.mth("branch", "chore", "thing")

    def run_mth(self, *args, ok=True):
        return self.mth(*args, ok=ok, verify=False)

    def write(self, name: str, text: str = "x\n") -> None:
        (self.work / name).write_text(text)
        self.git("add", "-A")

    def test_nothing_is_committed_without_ready_and_any_later_edit_voids_it(self):
        # verifies: SPEC-0038/AC-03
        # verifies: SPEC-0038/FM-01
        self.write("a.txt")
        self.assertIn("no se ha verificado", self.run_mth(*COMMIT, ok=False))
        # verifies: SPEC-0038/AC-01
        self.run_mth("ready")
        self.write("a.txt", "edited\n")
        self.assertIn("ha cambiado", self.run_mth(*COMMIT, ok=False))

    def test_the_verified_tree_is_split_into_several_commits(self):
        # verifies: SPEC-0038/AC-05
        (self.work / "a.txt").write_text("a\n")
        (self.work / "b.txt").write_text("b\n")
        self.run_mth("ready")
        for name in ("a.txt", "b.txt"):
            self.git("add", name)
            self.run_mth(*COMMIT)
        self.run_mth(*INTEGRATE)

    def test_a_failing_step_records_nothing(self):
        # verifies: SPEC-0038/AC-02
        self.write("broken")
        self.assertIn("Los tests fallan", self.run_mth("ready", ok=False))
        self.assertIn("no se ha verificado", self.run_mth(*COMMIT, ok=False))

    def assert_refused(self, expected: str) -> None:
        self.assertIn(expected, self.run_mth("ready", ok=False))
        self.assertIn("no se ha verificado", self.run_mth(*COMMIT, ok=False))

    def test_the_pre_commit_check_and_the_traceability_are_steps(self):
        # verifies: SPEC-0038/AC-02
        self.cfg.write_text(self.cfg.read_text().replace('precommit = ""', 'precommit = "test ! -f nope"'))
        self.write("nope")
        self.assert_refused("comprobación previa")
        (self.work / "nope").unlink()
        (self.work / "docs").mkdir(exist_ok=True)
        self.write("docs/x.md", f"See SPEC-{9999}.\n")
        self.assert_refused("Trazabilidad rota")

    def test_what_is_not_committed_is_scanned_for_secrets(self):
        # verifies: SPEC-0038/AC-02
        self.cfg.write_text(re.sub(r'(\[secrets\][^\[]*?mode = )""', r'\1"block"', self.cfg.read_text(), flags=re.S))
        self.assertIn('mode = "block"', self.cfg.read_text())
        self.env = {**self.env, "PATH": f"{install_fake(self.tmp / 'fakebin')}:{self.env['PATH']}",
                    "FAKE_GITLEAKS_LOG": str(self.tmp / "gitleaks.log"), "FAKE_GITLEAKS_MODE": "leak"}
        self.write("a.txt")
        self.assert_refused("aws-access-token")

    def test_a_check_that_changes_the_tree_records_nothing(self):
        # verifies: SPEC-0038/AC-02
        self.cfg.write_text(self.cfg.read_text().replace('test = "test ! -f broken"', 'test = "echo more >> a.txt"'))
        self.write("a.txt")
        self.assert_refused("ha cambiado el árbol")

    def test_only_what_was_verified_is_integrated(self):
        # verifies: SPEC-0038/AC-04
        # verifies: SPEC-0038/FM-02
        self.write("a.txt")
        self.run_mth("ready")
        self.run_mth(*COMMIT)
        self.write("b.txt")
        self.git("commit", "-q", "--no-verify", "-m", "chore: unverified\n\nSkips the gate.\n\nRefs: n/a")
        self.assertIn("ha cambiado", self.run_mth(*INTEGRATE, ok=False))
        # verifies: SPEC-0038/FM-04
        self.write("c.txt")
        self.run_mth("ready")
        self.assertIn("sin confirmar", self.run_mth(*INTEGRATE, ok=False))

    def test_a_review_is_of_the_uncommitted_tree_and_an_edit_asks_for_a_new_one(self):
        # verifies: SPEC-0038/AC-08
        # verifies: SPEC-0038/FM-06
        self.cfg.write_text(self.cfg.read_text().replace('required_for = ["feat", "fix", "hotfix"]',
                                                         'required_for = ["chore"]'))
        self.write("a.txt")
        self.assert_refused("Faltan revisiones")
        args = ("review", "record", "verificador", "--report", self.report(), "--summary", "Sin hallazgos.")
        seen = ready.tree(Git(self.work))
        self.write("a.txt", "edited while reviewing\n")
        self.assertIn("ha cambiado desde", self.run_mth(*args, "--tree", seen, ok=False))
        self.run_mth(*args)
        self.run_mth("ready")
        self.write("a.txt", "edited\n")
        self.assertIn("Faltan revisiones", self.run_mth("ready", ok=False))

    def test_an_assume_unchanged_mark_does_not_hide_an_edit(self):
        # verifies: SPEC-0038/AC-03
        self.write("a.txt")
        self.run_mth("ready")
        self.run_mth(*COMMIT)
        self.git("update-index", "--assume-unchanged", "a.txt")
        before = ready.tree(Git(self.work))
        (self.work / "a.txt").write_text("hidden\n")
        self.assertNotEqual(ready.tree(Git(self.work)), before)

    def test_an_unreadable_record_or_a_failing_git_denies(self):
        # verifies: SPEC-0038/AC-07
        # verifies: SPEC-0038/FM-05
        self.write("a.txt")
        self.run_mth("ready")
        (self.work / ".git/mth/ready.json").write_text("{")
        self.assertIn("no se ha verificado", self.run_mth(*COMMIT, ok=False))
        # verifies: SPEC-0038/FM-03
        with mock.patch("mthlib.git.run", side_effect=MthError("git no responde")), self.assertRaises(MthError):
            ready.tree(Git(self.work))


class ResumeTests(unittest.TestCase):
    def test_a_publication_resumes_only_over_the_release_commit(self):
        # verifies: SPEC-0038/FM-07
        git = mock.Mock()
        git.sha.return_value = "tree"
        allowed = {"CHANGELOG.md"}
        with mock.patch.object(ready, "require") as verified:
            for header, changed in (("fix: more", "CHANGELOG.md"), ("chore(release): v1.0.1", "code.py")):
                git.out.side_effect = [changed, header]
                with self.assertRaises(MthError):
                    ready.require_release_commit(git, mock.Mock(), "hotfix/x", "1.0.1", allowed)
            verified.assert_not_called()
            git.out.side_effect = ["CHANGELOG.md", "chore(release): v1.0.1"]
            ready.require_release_commit(git, mock.Mock(), "hotfix/x", "1.0.1", allowed)
            verified.assert_called_once_with(git, "hotfix/x", "tree")


class ParentReviewTests(unittest.TestCase):
    def test_a_parent_asks_only_for_the_reviewers_of_the_whole_feature(self):
        # verifies: SPEC-0038/AC-06
        ctx = mock.Mock()
        ctx.cfg = {"review": {"agents": ["verificador", "revisor-adr", "revisor-seguridad"],
                              "required_for": ["feat"], "paths": {}}}
        info = mock.Mock(is_child=False, kind="feat")
        with mock.patch.object(flow, "general_plan", return_value=(Path("p"), "")):
            self.assertEqual(flow.required_reviewers(ctx, info, "tree"), ["verificador", "revisor-seguridad"])
            ctx.cfg["review"]["agents"] = ["revisor-adr"]
            ctx.git.changed_files.return_value = ["a.py"]
            self.assertEqual(flow.required_reviewers(ctx, info, "tree"), ["revisor-adr"])


if __name__ == "__main__":
    unittest.main()
