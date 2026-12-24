"""A clean review is reused while what the branch contributes stays the same (SPEC-0036, ADR-0037)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_mth  # noqa: E402
from mthlib import flow, review, reviewscope  # noqa: E402
from mthlib.errors import MthError  # noqa: E402
from mthlib.git import Git  # noqa: E402
from mthlib.proc import CommandTimeout  # noqa: E402

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


class FingerprintTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.git("init", "-q", "-b", "main")
        self.put("shared.txt", "one\n")
        self.put("mine.txt", "one\n")
        self.commit("base")
        self.git("checkout", "-q", "-b", "feat/x")
        self.put("mine.txt", "two\n")
        self.commit("feature")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, env=ENV, check=True, capture_output=True, text=True).stdout

    def put(self, name: str, text: str) -> None:
        (self.root / name).write_text(text)

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", message)

    def print_(self) -> str:
        return reviewscope.fingerprint(Git(self.root), "main")

    def test_it_ignores_the_message_and_a_merge_of_the_base_that_adds_nothing_to_the_branch(self):
        # verifies: SPEC-0036/AC-05
        # verifies: SPEC-0036/FM-07
        before = self.print_()
        self.git("commit", "-q", "--amend", "--no-verify", "-m", "another message")
        self.assertEqual(self.print_(), before)
        self.git("checkout", "-q", "main")
        self.put("other.txt", "from the base\n")
        self.commit("base moves")
        self.git("checkout", "-q", "feat/x")
        self.git("merge", "-q", "--no-verify", "-m", "Merge main", "main")
        self.assertEqual(self.print_(), before)

    def test_it_changes_with_what_the_branch_contributes(self):
        # verifies: SPEC-0036/AC-05
        before = self.print_()
        self.put("mine.txt", "three\n")
        self.commit("one more change")
        self.assertNotEqual(self.print_(), before)

    def test_it_changes_when_the_base_changes_a_file_the_branch_also_touches(self):
        # verifies: SPEC-0036/AC-05
        # verifies: SPEC-0036/FM-06
        before = self.print_()
        self.git("checkout", "-q", "main")
        self.put("mine.txt", "base edit\n")
        self.commit("base edits the same file")
        self.git("checkout", "-q", "feat/x")
        self.put("mine.txt", "two\n")
        self.git("merge", "-q", "--no-verify", "-s", "ours", "-m", "Merge main", "main")
        self.assertNotEqual(self.print_(), before)

    def test_git_failing_a_timeout_or_a_huge_diff_raise_so_nothing_is_reused(self):
        # verifies: SPEC-0036/AC-04
        # verifies: SPEC-0036/FM-03
        # verifies: SPEC-0036/FM-04
        with self.assertRaises(MthError):
            reviewscope.fingerprint(Git(self.root), "no-such-ref")
        with mock.patch("mthlib.git.run", side_effect=CommandTimeout("lento")):
            with self.assertRaises(CommandTimeout):
                reviewscope.fingerprint(Git(self.root), "main")
        with mock.patch.object(reviewscope, "MAX_RAW", 10):
            with self.assertRaises(MthError):
                reviewscope.fingerprint(Git(self.root), "main")


def entry(blocking: int = 0, fingerprint: str | None = "f1", status: str = "ok", ts: str = "2026-01-01T00:00:00") -> dict:
    out = {"status": status, "blocking": blocking, "summary": "s", "attempts": 1, "ts": ts}
    if fingerprint:
        out["fingerprint"] = fingerprint
    return out


class ReuseRuleTests(unittest.TestCase):
    """The decision of ``review.check`` on a store written by hand."""

    def setUp(self):
        self.git_dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.git_dir)

    def store(self, data: dict) -> None:
        path = self.git_dir / "mth" / "reviews.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    def check(self, fingerprint: str | None = "f1", sha: str = "new", branch: str = "feat/x", why: str | None = None):
        return review.check(self.git_dir, branch, sha, ["verificador"], fingerprint, why)

    def test_a_clean_record_of_another_commit_with_the_same_fingerprint_is_reused(self):
        # verifies: SPEC-0036/AC-02
        self.store({"feat/x": {"old": {"verificador": entry()}}})
        found = self.check()
        self.assertEqual(found["verificador"]["reused_from"], "old")
        self.assertIn("reutilizada de old", review.describe(found["verificador"])[1])

    def test_the_latest_clean_record_wins(self):
        # verifies: SPEC-0036/AC-02
        self.store({"feat/x": {"a": {"verificador": entry(ts="2026-01-01T00:00:00")},
                               "b": {"verificador": entry(ts="2026-02-01T00:00:00")}}})
        self.assertEqual(self.check()["verificador"]["reused_from"], "b")

    def test_a_record_of_the_current_commit_always_wins_even_with_blockers(self):
        # verifies: SPEC-0036/AC-02
        # verifies: SPEC-0036/FM-05
        self.store({"feat/x": {"old": {"verificador": entry()}, "new": {"verificador": entry(blocking=1)}}})
        with self.assertRaises(MthError) as ctx:
            self.check()
        self.assertIn("bloqueantes", ctx.exception.message)

    def test_it_is_never_reused_when_it_has_no_fingerprint_failed_blocks_or_belongs_to_another_branch(self):
        # verifies: SPEC-0036/AC-03
        # verifies: SPEC-0036/FM-01
        # verifies: SPEC-0036/FM-02
        for name, data in (("sin huella", {"feat/x": {"old": {"verificador": entry(fingerprint=None)}}}),
                           ("fallida", {"feat/x": {"old": {"verificador": entry(status="failed")}}}),
                           ("con bloqueantes", {"feat/x": {"old": {"verificador": entry(blocking=2)}}}),
                           ("otra huella", {"feat/x": {"old": {"verificador": entry(fingerprint="f2")}}}),
                           ("otra rama", {"feat/y": {"old": {"verificador": entry()}}})):
            with self.subTest(name), self.assertRaises(MthError) as ctx:
                self.store(data)
                self.check()
            self.assertIn("Faltan revisiones", ctx.exception.message)

    def test_a_failing_git_gives_no_fingerprint_and_a_reason_so_integration_asks_for_a_new_review(self):
        # verifies: SPEC-0036/AC-04
        # verifies: SPEC-0036/FM-03
        ctx = mock.Mock()
        ctx.cfg = {"review": {"agents": ["verificador"], "required_for": ["feat"]}}
        ctx.git.git_dir.return_value = self.git_dir
        self.store({"feat/x": {"old": {"verificador": entry()}}})
        info = mock.Mock(is_child=False, kind="feat")
        with mock.patch.object(flow.reviewscope, "fingerprint", side_effect=CommandTimeout("git no responde")):
            self.assertEqual(flow.branch_fingerprint(ctx, info, "new"), (None, "git no responde"))
            with mock.patch.object(flow, "required_reviewers", return_value=["verificador"]), \
                    mock.patch.object(flow.branches, "target_of", return_value="development"), \
                    self.assertRaises(MthError) as caught:
                flow._review(ctx, info, "feat/x", "new")
        self.assertIn("git no responde", caught.exception.hint)
        ctx.tracer.event.assert_called_with("review.fingerprint_unavailable", branch="feat/x", sha="new", reason="git no responde")

    def test_without_a_fingerprint_nothing_is_reused_and_the_reason_is_told(self):
        # verifies: SPEC-0036/AC-04
        self.store({"feat/x": {"old": {"verificador": entry()}}})
        with self.assertRaises(MthError) as ctx:
            self.check(fingerprint=None, why="git no responde")
        self.assertIn("git no responde", ctx.exception.hint)


class ReviewReuseEndToEnd(unittest.TestCase):
    """``mth review record`` and ``status`` on a real branch, a merge of development and an amend."""

    setUp_base = test_mth.EndToEndTests.setUp
    tearDown = test_mth.EndToEndTests.tearDown
    git = test_mth.EndToEndTests.git
    mth = test_mth.EndToEndTests.mth
    mark_verified = test_mth.EndToEndTests.mark_verified
    report = test_mth.EndToEndTests.report

    def setUp(self):
        self.setUp_base()
        self.mth("init")
        cfg_path = self.work / ".claude/methodology.toml"
        cfg_path.write_text(test_mth.without_plan_gate(cfg_path.read_text()).replace('test = ""', 'test = "true"'))
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--scope", "methodology", "--summary", "configure repo",
                 "--body", "Set the test command.", "--refs", "n/a")
        self.mth("integrate", "--title", "chore(methodology): adopt claude-methodology", "--summary", "Adopción.")
        self.git("checkout", "-q", "development")  # from here on a chore needs a review
        text = cfg_path.read_text()
        head, tail = text.split("\n[review]\n", 1)  # the review gate only: changelog fragments keep their own list
        cfg_path.write_text(head + "\n[review]\n" + tail.replace('required_for = ["feat", "fix", "hotfix"]', 'required_for = ["chore"]', 1))
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "chore: review chores\n\nChores need a review now.\n\nRefs: n/a")
        self.git("push", "-q", "origin", "development")
        self.mth("branch", "chore", "thing")
        (self.work / "thing.txt").write_text("t\n")
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--summary", "tidy the thing", "--body", "Tidy.", "--refs", "n/a")
        self.mth("review", "record", "verificador", "--report", self.report(), "--summary", "Sin hallazgos.")

    def entry(self) -> dict:
        data = json.loads((self.work / ".git/mth/reviews.json").read_text())
        return data["chore/thing"][self.git("rev-parse", "HEAD^{tree}")]["verificador"]

    def advance_development(self) -> None:
        self.git("checkout", "-q", "development")
        (self.work / "elsewhere.txt").write_text("e\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "development moves")
        self.git("push", "-q", "origin", "development")
        self.git("checkout", "-q", "chore/thing")

    def test_record_stores_the_fingerprint(self):
        # verifies: SPEC-0036/AC-01
        self.assertRegex(self.entry()["fingerprint"], r"^[0-9a-f]{64}$")

    def test_status_reuses_after_a_merge_of_development_and_an_amend_but_not_after_a_change(self):
        # verifies: SPEC-0038/AC-09
        # verifies: SPEC-0036/AC-02
        # verifies: SPEC-0036/AC-06
        self.assertIn("✓ verificador: 0 bloqueantes", self.mth("review", "status"))
        self.assertNotIn("reutilizada", self.mth("review", "status"))
        first = self.git("rev-parse", "HEAD^{tree}")
        self.advance_development()
        self.mth("sync")
        self.assertNotEqual(self.git("rev-parse", "HEAD^{tree}"), first)
        out = self.mth("review", "status")
        self.assertIn(f"✓ verificador: 0 bloqueantes (reutilizada de {first[:8]})", out)
        # verifies: SPEC-0038/AC-09
        self.assertIn("Revisión de verificador reutilizada de", self.mth("ready", verify=False))
        self.git("commit", "-q", "--amend", "--no-verify", "-m", "chore(x): other words\n\nRefs: n/a")
        self.assertIn("reutilizada", self.mth("review", "status"))
        (self.work / "thing.txt").write_text("changed\n")
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--summary", "change it more", "--body", "More.", "--refs", "n/a")
        self.assertIn("✗ verificador: pendiente", self.mth("review", "status"))

    def test_integrate_accepts_the_reused_review_and_marks_it_in_the_pr(self):
        # verifies: SPEC-0036/AC-02
        # verifies: SPEC-0036/AC-06
        # verifies: SPEC-0036/AC-07
        self.advance_development()
        self.mth("sync")
        out = self.mth("integrate", "--title", "chore: tidy the thing", "--summary", "Orden.")
        self.assertIn("Revisión de verificador reutilizada de", out)
        events = [json.loads(line) for line in (self.work / ".git/mth/trace.jsonl").read_text().splitlines()]
        self.assertTrue([e for e in events if e["event"] == "review.reused"])

    def test_hotfix_finish_applies_the_same_rule(self):
        # verifies: SPEC-0036/AC-07
        self.git("checkout", "-q", "development")
        cfg_path = self.work / ".claude/methodology.toml"
        cfg_path.write_text(cfg_path.read_text().replace('required_for = ["chore"]', 'required_for = ["chore", "hotfix"]', 1))
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "chore: review hotfixes\n\nHotfixes need a review too.\n\nRefs: n/a")
        self.git("push", "-q", "origin", "development")
        self.git("checkout", "-q", "-b", "hotfix/leak")
        self.mth("doc", "adr", "--title", "Close leaked handles", "--category", "process")
        (self.work / "changes/hotfix-leak.md").write_text("---\nbump: patch\nrefs: ADR-0001\n---\n### Corregido\n- Fuga corregida.\n")
        (self.work / "leak.txt").write_text("l\n")
        self.git("add", "-A")
        self.mth("commit", "--type", "fix", "--summary", "close the leak", "--body", "Close it.", "--refs", "ADR-0001")
        self.mth("review", "record", "verificador", "--report", self.report(), "--summary", "Sin hallazgos.")
        self.git("checkout", "-q", "main")  # main moves: the tree changes, what the hotfix contributes does not
        (self.work / "elsewhere.txt").write_text("e\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "chore: main moves\n\nElsewhere.\n\nRefs: n/a")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "hotfix/leak")
        self.mth("sync")
        out = self.mth("hotfix", "finish")
        self.assertIn("Revisión de verificador reutilizada de", out)
        self.git("fetch", "-q", "--tags")
        self.assertIn("v0.0.1", self.git("tag", "--list"))

    def hotfix_with_a_commit(self) -> None:
        self.git("checkout", "-q", "development")
        self.git("checkout", "-q", "-b", "hotfix/leak")
        self.mth("doc", "adr", "--title", "Close leaked handles", "--category", "process")
        (self.work / "changes/hotfix-leak.md").write_text("---\nbump: patch\nrefs: ADR-0001\n---\n### Corregido\n- Fuga corregida.\n")
        (self.work / "leak.txt").write_text("l\n")
        self.git("add", "-A")
        self.mth("commit", "--type", "fix", "--summary", "close the leak", "--body", "Close it.", "--refs", "ADR-0001")

    def unverified_commit(self) -> None:
        (self.work / "extra.txt").write_text("e\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "fix: extra\n\nSkips the gate.\n\nRefs: ADR-0001")

    def test_a_hotfix_publishes_only_what_was_verified(self):
        # verifies: SPEC-0038/AC-04
        self.hotfix_with_a_commit()
        self.mark_verified()
        self.unverified_commit()
        self.assertIn("ha cambiado", self.mth("hotfix", "finish", ok=False, verify=False))
        self.git("fetch", "-q", "--tags")
        self.assertEqual(self.git("tag", "--list"), "")

    def test_a_resumed_hotfix_refuses_commits_over_the_release_commit(self):
        # verifies: SPEC-0038/FM-07
        self.hotfix_with_a_commit()
        self.mth("hotfix", "finish", ok=False, checks="fail")
        self.unverified_commit()
        self.assertIn("no es el commit de versión", self.mth("hotfix", "finish", ok=False, verify=False))

    def test_the_pr_body_marks_a_reused_review(self):
        # verifies: SPEC-0036/AC-06
        body = flow._integration_report("Resumen.", [], None, "ok", {"verificador": {**entry(), "reused_from": "abcdef1234"}})
        self.assertIn("| s (reutilizada de abcdef12) |", body)


if __name__ == "__main__":
    unittest.main()
