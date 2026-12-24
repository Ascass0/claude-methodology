"""SPEC-0039: integration is a local merge commit; only `main` is reached through a pull request."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_mth  # noqa: F401  (puts the plugin scripts on sys.path)

from mthlib import flow, integration, secretgate
from mthlib.config import DEFAULTS, Config, _merge
from mthlib.errors import MthError
from mthlib.proc import CommandTimeout
from mthlib.gh import GitHub
from mthlib.git import Git
from mthlib.glab import GitLab

GIT_ENV = test_mth.GIT_ENV


class Silent:
    def event(self, *args, **kwargs):
        pass


class RepoCase(unittest.TestCase):
    """A clone with main and development against a bare remote, and a ctx for the integration functions."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.remote, self.work = self.tmp / "remote.git", self.tmp / "work"
        patch = mock.patch.dict("os.environ", GIT_ENV)
        patch.start()
        self.addCleanup(patch.stop)
        self.git("init", "-q", "--bare", "-b", "main", str(self.remote), cwd=self.tmp)
        self.git("clone", "-q", str(self.remote), str(self.work), cwd=self.tmp)
        self.git("checkout", "-q", "-b", "main")
        self.commit("README.md", "demo\n")
        self.git("push", "-q", "-u", "origin", "main")
        self.git("checkout", "-q", "-b", "development")
        self.git("push", "-q", "-u", "origin", "development")
        cfg = SimpleNamespace(main="main", development="development", forge="github")
        self.ctx = SimpleNamespace(git=Git(self.work), cfg=cfg, tracer=Silent())

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.work, check=True, capture_output=True,
                              text=True).stdout.strip()

    def commit(self, name: str, text: str) -> None:
        (self.work / name).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"add {name}")

    def work_branch(self, name: str = "chore/tidy") -> str:
        self.git("checkout", "-q", "-b", name)
        self.commit("tidy.txt", "t")
        self.git("push", "-q", "-u", "origin", name)
        return self.git("rev-parse", "HEAD")

    def merge(self, verified: str | None = None) -> None:
        integration.merge_branch(self.ctx, "chore/tidy", "development", "chore: tidy\n",
                                 verified or self.git("rev-parse", "chore/tidy"))

    def advance_remote(self, branch: str) -> str:
        """Somebody else pushes to ``branch`` without this clone fetching it."""
        other = self.tmp / "other"
        self.git("clone", "-q", "-b", branch, str(self.remote), str(other), cwd=self.tmp)
        (other / "other.txt").write_text("o")
        self.git("add", "-A", cwd=other)
        self.git("commit", "-q", "-m", "other", cwd=other)
        self.git("push", "-q", "origin", branch, cwd=other)
        return self.git("rev-parse", "HEAD", cwd=other)


class MergeBranchTests(RepoCase):
    def test_a_push_refused_because_the_target_advanced_leaves_it_as_the_remote_has_it(self):
        # verifies: SPEC-0039/AC-03
        # verifies: SPEC-0039/FM-01
        head = self.work_branch()
        theirs = self.advance_remote("development")
        with self.assertRaises(MthError) as ctx:
            self.merge()
        self.assertIn("mth sync", ctx.exception.hint)
        self.assertEqual(self.git("rev-parse", "development"), theirs)
        self.assertEqual(self.git("rev-parse", "chore/tidy"), head)
        self.assertEqual(self.git("branch", "--show-current"), "chore/tidy")

    def test_a_push_refused_by_protection_names_it_instead_of_asking_to_sync(self):
        # verifies: SPEC-0039/FM-06
        head = self.work_branch()
        before = self.git("rev-parse", "origin/development")
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho 'GH006: Protected branch update failed' >&2\nexit 1\n")
        hook.chmod(0o755)
        with self.assertRaises(MthError) as ctx:
            self.merge()
        self.assertIn("protegida", ctx.exception.message)
        self.assertNotIn("mth sync", ctx.exception.hint)
        self.assertEqual(self.git("rev-parse", "development"), before)
        self.assertEqual(self.git("rev-parse", "chore/tidy"), head)

    def test_an_unpushed_merge_of_an_earlier_run_is_not_repeated(self):
        # verifies: SPEC-0039/AC-04
        # verifies: SPEC-0039/FM-04
        head = self.work_branch()
        before = self.git("rev-parse", "origin/development")
        self.git("checkout", "-q", "development")
        self.git("merge", "-q", "--no-ff", "-m", "chore: tidy", "chore/tidy")
        merged = self.git("rev-parse", "HEAD")
        integration.resume_interrupted(SimpleNamespace(git=self.ctx.git, cfg=Config(root=self.work, data=_merge(DEFAULTS, {}))))
        self.assertEqual(self.git("branch", "--show-current"), "chore/tidy")
        self.merge()
        self.assertEqual(self.git("rev-parse", "origin/development"), merged)
        self.assertEqual(self.git("rev-parse", "origin/development^1", ), before)
        self.assertEqual(self.git("rev-parse", "origin/development^2"), head)
        self.assertEqual(self.git("branch", "--list", "chore/tidy"), "")


    def test_a_commit_added_while_the_gates_ran_is_not_published(self):
        # verifies: SPEC-0039/FM-15
        verified = self.work_branch()
        self.commit("late.txt", "l")
        before = self.git("rev-parse", "origin/development")
        with self.assertRaisesRegex(MthError, "ha cambiado"):
            self.merge(verified)
        self.assertEqual(self.git("ls-remote", "origin", "development").split()[0], before)

    def test_a_target_that_advanced_while_the_gates_ran_is_not_merged(self):
        # verifies: SPEC-0039/FM-15
        head = self.work_branch()
        theirs = self.advance_remote("development")
        self.git("fetch", "-q")  # an editor or another session refreshed the remote ref
        with self.assertRaisesRegex(MthError, "ha avanzado"):
            self.merge(head)
        self.assertEqual(self.git("ls-remote", "origin", "development").split()[0], theirs)
        self.assertEqual(self.git("branch", "--show-current"), "chore/tidy")

class GuardTests(RepoCase):
    def release_into_main(self) -> None:
        self.git("checkout", "-q", "main")
        self.commit("release.txt", "r")
        self.git("push", "-q", "origin", "main")

    def back(self) -> None:
        integration.merge_back(self.ctx, "v1.0.0", "chore(release): merge main back\n")

    def test_an_unpushed_way_back_is_redone_and_pushed(self):
        # verifies: SPEC-0039/AC-07
        self.release_into_main()
        self.git("checkout", "-q", "development")
        self.git("merge", "-q", "--no-ff", "-m", "chore: back", "origin/main")  # cut before the push
        self.back()
        self.git("merge-base", "--is-ancestor", "origin/main", "origin/development")

    def test_local_commits_are_neither_published_nor_lost_by_the_way_back(self):
        # verifies: SPEC-0039/FM-08
        self.release_into_main()
        self.git("checkout", "-q", "development")
        self.commit("by-hand.txt", "x")
        mine, before = self.git("rev-parse", "HEAD"), self.git("rev-parse", "origin/development")
        with self.assertRaises(MthError):
            self.back()
        self.assertEqual(self.git("rev-parse", "development"), mine)
        self.assertEqual(self.git("ls-remote", "--heads", "origin", "development").split()[0], before)

    def test_a_merge_altered_by_hand_is_never_published(self):
        # verifies: SPEC-0039/FM-08
        self.work_branch()
        before = self.git("rev-parse", "origin/development")
        self.git("checkout", "-q", "development")
        self.git("merge", "-q", "--no-ff", "--no-commit", "chore/tidy")
        (self.work / "slipped.txt").write_text("never reviewed")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore: tidy")
        with self.assertRaises(MthError) as ctx:
            self.merge()
        self.assertEqual(self.git("ls-remote", "--heads", "origin", "development").split()[0], before)
        self.assertIn("git checkout development && git reset --keep", ctx.exception.hint)  # not on the work branch

    def test_a_pending_merge_with_another_message_is_redone(self):
        # verifies: SPEC-0039/AC-13
        self.work_branch()
        self.git("checkout", "-q", "development")
        self.git("merge", "-q", "--no-ff", "-m", "chore: typed by hand", "chore/tidy")
        self.merge()
        self.assertEqual(self.git("log", "-1", "--format=%s", "origin/development"), "chore: tidy")

    def test_a_way_back_that_git_cannot_compare_says_so_and_publishes_nothing(self):
        # verifies: SPEC-0039/FM-08
        self.release_into_main()
        self.git("checkout", "-q", "development")
        self.git("merge", "-q", "--no-ff", "-m", "chore: back", "origin/main")
        with mock.patch.object(self.ctx.git, "merged_tree", return_value=None), self.assertRaises(MthError) as ctx:
            self.back()
        self.assertIn("git anterior a 2.38", ctx.exception.message)

    def test_a_way_back_resolved_by_hand_is_kept_and_not_published(self):
        # verifies: SPEC-0039/FM-08
        self.release_into_main()
        self.git("checkout", "-q", "development")
        self.git("merge", "-q", "--no-ff", "--no-commit", "origin/main")
        (self.work / "resolution.txt").write_text("by hand")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore: back")
        mine, before = self.git("rev-parse", "HEAD"), self.git("rev-parse", "origin/development")
        with self.assertRaises(MthError) as ctx:
            self.back()
        self.assertIn("contenido propio", ctx.exception.message)
        self.assertEqual(self.git("rev-parse", "development"), mine)
        self.assertEqual(self.git("ls-remote", "--heads", "origin", "development").split()[0], before)

    def test_a_push_that_does_not_answer_is_undone_unless_it_arrived(self):
        # verifies: SPEC-0039/FM-10
        head = self.work_branch()
        before = self.git("rev-parse", "origin/development")
        real = self.ctx.git.try_run

        def slow(*args, timeout=None):
            if args[0] == "push":
                raise CommandTimeout("git push no respondió")
            return real(*args, timeout=timeout)

        with mock.patch.object(self.ctx.git, "try_run", side_effect=slow), self.assertRaises(MthError):
            self.merge()
        self.assertEqual(self.git("rev-parse", "development"), before)
        self.assertEqual(self.git("rev-parse", "chore/tidy"), head)

        def lost_answer(*args, timeout=None):
            done = real(*args, timeout=timeout)
            if args[0] == "push":
                raise CommandTimeout("git push no respondió")
            return done

        with mock.patch.object(self.ctx.git, "try_run", side_effect=lost_answer):
            self.merge()
        self.git("merge-base", "--is-ancestor", head, "origin/development")

    def test_a_server_refusal_that_is_not_protection_never_advises_removing_it(self):
        # verifies: SPEC-0039/FM-06
        self.work_branch()
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho 'GH013: push cannot contain secrets (ruleset)' >&2\nexit 1\n")
        hook.chmod(0o755)
        with self.assertRaises(MthError) as ctx:
            self.merge()
        self.assertIn("GH013", ctx.exception.message)
        self.assertNotIn("protegida", ctx.exception.message + ctx.exception.hint)

    def test_a_merge_that_fails_without_conflict_shows_why_and_creates_no_branch(self):
        # verifies: SPEC-0039/FM-11
        self.release_into_main()
        self.git("checkout", "-q", "development")
        (self.work / "release.txt").write_text("untracked, in the way")
        with self.assertRaises(MthError) as ctx:
            self.back()
        self.assertIn("release.txt", ctx.exception.message)
        self.assertEqual(self.git("branch", "--list", "chore/merge-main-*"), "")

    def test_only_a_real_way_back_skips_the_ci_gate(self):
        # verifies: SPEC-0039/AC-05
        self.release_into_main()
        self.git("fetch", "-q", "origin")
        self.git("checkout", "-q", "-b", "chore/merge-main-v1-0-0", "development")
        self.commit("feature.txt", "anything")
        self.assertFalse(integration._is_way_back(self.ctx, "chore/merge-main-v1-0-0"))  # the name is not enough
        self.git("checkout", "-q", "-B", "chore/merge-main-v1-0-0", "development")
        self.git("merge", "-q", "--no-ff", "-m", "chore: back", "origin/main")
        self.assertTrue(integration._is_way_back(self.ctx, "chore/merge-main-v1-0-0"))
        self.commit("feature.txt", "anything")
        self.assertFalse(integration._is_way_back(self.ctx, "chore/merge-main-v1-0-0"))


class RemoteLimitTests(RepoCase):
    def test_every_remote_command_has_a_time_limit(self):
        # verifies: SPEC-0039/FM-10
        self.work_branch()
        g = self.ctx.git
        for call in (g.fetch, lambda: g.push("chore/tidy"), lambda: g.delete_branch("chore/tidy")):
            with mock.patch("mthlib.git.run") as run:
                run.return_value = SimpleNamespace(returncode=0, stdout="origin\n")
                call()
            remote = [c for c in run.call_args_list if c.args[0][1] in ("fetch", "push")]
            self.assertEqual([c.kwargs["timeout"] for c in remote], [300] * len(remote))
            self.assertTrue(remote)


class SecretMessageTests(unittest.TestCase):
    def test_the_rules_of_the_repo_apply_to_the_message(self):
        # verifies: SPEC-0039/AC-13
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitleaks.toml").write_text("")
            done = mock.Mock(returncode=0, stdout="", stderr="")
            with mock.patch.object(secretgate, "resolve", return_value=SimpleNamespace(path="gitleaks")), \
                    mock.patch.object(secretgate, "run", return_value=done) as run:
                secretgate.enforce_text(root, DEFAULTS["secrets"], "feat: x\n")
        args = run.call_args.args[0]
        self.assertEqual(args[1], "dir")
        self.assertEqual(args[args.index("--config") + 1], str(root / ".gitleaks.toml"))

    def test_a_secret_in_the_merge_message_stops_the_integration(self):
        # verifies: SPEC-0039/AC-13
        # verifies: SPEC-0039/FM-09
        section = dict(DEFAULTS["secrets"], mode="block")
        found = [secretgate.Finding("aws-access-token", "message.txt", 3, "")]
        seen = []

        def scan(root, rev_range, baseline, directory=None, **kwargs):
            seen.append((directory / "message.txt").read_text())
            return found

        with mock.patch.object(secretgate, "scan", side_effect=scan), self.assertRaises(MthError) as ctx:
            flow._gate_secrets_text(SimpleNamespace(root=Path("."), cfg={"secrets": section}), "feat: x\n\nSECRET-VALUE\n")
        self.assertIn("SECRET-VALUE", seen[0])
        self.assertNotIn("SECRET-VALUE", ctx.exception.message)


class CiGateTests(unittest.TestCase):
    """The gate before ``development``; the forge is a stub that answers one state."""

    def gate(self, state: str, required: bool = True, branch: str = "chore/tidy", fix: bool = False,
             way_back: bool = False) -> None:
        class Cfg(dict):
            forge, development = "github", "development"

        hub = SimpleNamespace(ci_state=lambda sha: state)
        git = SimpleNamespace(sha=lambda ref: "abc", remote_ref=lambda name: f"origin/{name}")
        ctx = SimpleNamespace(cfg=Cfg(ci={"required": required}), git=git, tracer=Silent(), ready_forge=lambda: hub)
        with mock.patch.object(integration.forge, "POLL_SECONDS", 0), mock.patch.object(integration.forge, "CI_TIMEOUT", 0), \
                mock.patch.object(integration, "_is_way_back", return_value=way_back), mock.patch.object(integration, "warn"):
            integration.require_green_ci(ctx, branch, fix)

    def test_a_red_development_only_takes_a_single_fix_and_the_way_back(self):
        # verifies: SPEC-0039/AC-05
        # verifies: SPEC-0039/FM-02
        for required in (True, False):  # red does not depend on ci.required
            with self.subTest(required=required), self.assertRaises(MthError):
                self.gate("red", required)
        self.gate("red", branch="fix/leak", fix=True)
        self.gate("red", branch="chore/merge-main-v1-0-0", way_back=True)
        self.gate("green")

    def test_an_unknown_state_stops_only_when_ci_is_required(self):
        # verifies: SPEC-0039/AC-06
        # verifies: SPEC-0039/FM-03
        with self.assertRaises(MthError):
            self.gate("unknown")
        self.gate("unknown", required=False)
        self.gate("unknown", branch="chore/merge-main-v1-0-0", way_back=True)

    def test_github_states_are_read_from_checks_and_statuses(self):
        # verifies: SPEC-0039/AC-06
        cases = (({"check_runs": [{"status": "completed", "conclusion": "failure"}]}, "red"),
                 ({"check_runs": [{"status": "in_progress", "conclusion": None}]}, "pending"),
                 ({"check_runs": [{"status": "completed", "conclusion": "cancelled"}]}, "unknown"),
                 ({"check_runs": [{"status": "completed", "conclusion": "success"}]}, "green"),
                 ({"check_runs": []}, "none"))
        for checks, expected in cases:
            def fake(args, checks=checks, **kwargs):
                body = checks if "check-runs" in " ".join(args) else {"total_count": 0, "state": "pending"}
                return mock.Mock(returncode=0, stdout=json.dumps(body), stderr="")

            with self.subTest(expected=expected), mock.patch("mthlib.gh.run", side_effect=fake):
                self.assertEqual(GitHub(Path("."), "o/r").ci_state("abc"), expected)


class CiAnswerTests(unittest.TestCase):
    """What an answer that does not settle the question means."""

    def state(self, answers, ready_fails: bool = False) -> str:
        replies = iter(answers)
        hub = SimpleNamespace(ci_state=lambda sha: next(replies))

        def ready():
            if ready_fails:
                raise MthError("gh no está autenticado")
            return hub

        with mock.patch.object(integration.forge, "POLL_SECONDS", 0), \
                mock.patch.object(integration.forge, "POLL_ATTEMPTS", 2), mock.patch.object(integration, "warn"):
            return integration._ci_state(SimpleNamespace(ready_forge=ready), "abc")

    def test_a_running_ci_is_waited_for_and_a_silent_forge_is_unknown(self):
        # verifies: SPEC-0039/AC-06
        # verifies: SPEC-0039/FM-03
        with mock.patch.object(integration.forge, "CI_TIMEOUT", 60):
            self.assertEqual(self.state(["pending", "pending", "green"]), "green")
            self.assertEqual(self.state(["none", "none"]), "unknown")  # never ran: not waited for the whole timeout
        self.assertEqual(self.state([], ready_fails=True), "unknown")
        with mock.patch("mthlib.gh.run", return_value=mock.Mock(returncode=1, stdout="", stderr="502")) as run, \
                self.assertRaises(MthError):
            GitHub(Path("."), "o/r").ci_state("abc")
        self.assertIsNotNone(run.call_args.kwargs["timeout"])  # a hung gh never blocks for ever
        many = {"total_count": 101, "check_runs": [{"status": "completed", "conclusion": "success"}]}
        answers = [mock.Mock(returncode=0, stdout=json.dumps(a), stderr="") for a in (many, {"total_count": 0})]
        with mock.patch("mthlib.gh.run", side_effect=answers):
            self.assertEqual(GitHub(Path("."), "o/r").ci_state("abc"), "unknown")  # unread runs are not green

    def test_gitlab_pipeline_states(self):
        # verifies: SPEC-0039/AC-06
        client = GitLab(Path("."), "https://gitlab.com/o/r.git")
        for status, expected in (("success", "green"), ("failed", "red"), ("running", "pending"),
                                 ("canceled", "unknown"), ("skipped", "unknown"), ("manual", "unknown")):
            with self.subTest(status=status), mock.patch.object(client, "_json", return_value=[{"status": status}]):
                self.assertEqual(client.ci_state("abc"), expected)
        with mock.patch.object(client, "_json", return_value=[]):
            self.assertEqual(client.ci_state("abc"), "none")
        broken = mock.Mock(side_effect=MthError("500"))
        with mock.patch.object(integration, "warn") as warned:
            self.assertEqual(integration._ci_state(SimpleNamespace(ready_forge=lambda: SimpleNamespace(ci_state=broken)),
                                                   "abc"), "unknown")
        self.assertIn("500", warned.call_args.args[0])  # the cause is not swallowed


class MergeBackRetryTests(RepoCase):
    def test_a_development_that_moves_while_merging_is_merged_again(self):
        # verifies: SPEC-0039/AC-07
        self.git("checkout", "-q", "main")
        self.commit("release.txt", "r")
        self.git("push", "-q", "origin", "main")
        real, moved = integration._push_or_undo, []

        def push(ctx, target):
            if not moved:
                moved.append(self.advance_remote("development"))
            return real(ctx, target)

        with mock.patch.object(integration, "_push_or_undo", side_effect=push), \
                mock.patch.object(integration, "_PUSH_BACKOFF_SECONDS", 0):
            integration.merge_back(self.ctx, "v1.0.0", "chore(release): merge main back\n")
        self.git("merge-base", "--is-ancestor", moved[0], "origin/development")
        self.git("merge-base", "--is-ancestor", "origin/main", "origin/development")

    def test_a_protected_development_is_named_without_retrying(self):
        # verifies: SPEC-0039/FM-06
        self.git("checkout", "-q", "main")
        self.commit("release.txt", "r")
        self.git("push", "-q", "origin", "main")
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho 'GH006: Protected branch update failed' >&2\nexit 1\n")
        hook.chmod(0o755)
        with mock.patch.object(integration, "_push_or_undo", wraps=integration._push_or_undo) as push, \
                self.assertRaises(MthError) as ctx:
            integration.merge_back(self.ctx, "v1.0.0", "chore(release): merge main back\n")
        self.assertIn("protegida", ctx.exception.message)
        self.assertEqual(push.call_count, 1)


class CommandTests(test_mth.EndToEndTests):
    """The same behaviour through the ``mth`` commands."""

    test_full_flow = test_fork_mode = test_parent_blocked_by_open_child = None

    def adopt(self, reviewers: str = "[]") -> None:
        self.mth("init")
        cfg = self.work / ".claude/methodology.toml"
        cfg.write_text(test_mth.without_plan_gate(cfg.read_text()).replace('agents = ["verificador"]', f"agents = {reviewers}")
                       .replace('test = ""', 'test = "true"'))
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "adopt")
        self.git("push", "-q", "origin", "HEAD:development")
        self.git("fetch", "-q", "origin")
        self.git("checkout", "-q", "-B", "development", "origin/development")

    def chore(self, name: str = "tidy", kind: str = "chore") -> None:
        self.mth("branch", kind, name)
        (self.work / f"{name}.txt").write_text("t")
        if (frag := self.work / f"changes/{kind}-{name}.md").exists():
            frag.write_text(frag.read_text().replace("<describe el cambio para quien usa el proyecto>", "Arreglo.")
                            .replace("refs:", "refs: SPEC-0001"))
            test_mth._write(self.work / "specs/features/SPEC-0001-x.md", "# SPEC-0001 · X\n")
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--summary", "tidy up", "--body", "Tidy.", "--refs", "n/a")

    def integrate(self, ok=True) -> str:
        return self.mth("integrate", "--title", "chore: tidy up", "--summary", "Orden.", ok=ok)

    def merge_by_hand(self) -> str:
        self.git("checkout", "-q", "development")
        self.git("merge", "-q", "--no-ff", "--no-verify", "-m", "chore: tidy up", "chore/tidy")
        return self.git("rev-parse", "HEAD")

    def test_repeating_after_the_push_only_cleans_up(self):
        # verifies: SPEC-0039/AC-04
        # verifies: SPEC-0039/FM-04
        self.adopt()
        self.chore()
        self.git("push", "-q", "origin", "chore/tidy")
        merged = self.merge_by_hand()
        self.git("push", "-q", "--no-verify", "origin", "development")
        self.git("push", "-q", "origin", "--delete", "chore/tidy")  # cut before the local branch was deleted
        self.git("checkout", "-q", "chore/tidy")
        self.integrate()
        self.assertEqual(self.git("rev-parse", "origin/development"), merged)
        self.assertEqual(self.git("branch", "--list", "chore/tidy"), "")

    def test_an_unpushed_merge_over_an_advanced_development_is_redone(self):
        # verifies: SPEC-0039/AC-04
        self.adopt()
        self.chore()
        self.merge_by_hand()
        other = self.tmp / "other"
        self.git("clone", "-q", "-b", "development", str(self.remote), str(other), cwd=self.tmp)
        (other / "other.txt").write_text("o")
        self.git("add", "-A", cwd=other)
        self.git("commit", "-q", "-m", "chore: other", "-m", "Other.", "-m", "Refs: n/a", cwd=other)
        self.git("push", "-q", "origin", "development", cwd=other)
        self.assertIn("mth sync", self.integrate(ok=False))  # still on development when repeating
        self.mth("sync")
        self.integrate()
        self.git("merge-base", "--is-ancestor", "origin/development^2", "origin/development")
        self.assertEqual(self.git("ls-tree", "--name-only", "origin/development", "tidy.txt", "other.txt").split(),
                         ["other.txt", "tidy.txt"])

    def test_cleaning_up_never_deletes_commits_somebody_else_pushed_to_the_branch(self):
        # verifies: SPEC-0039/AC-04
        self.adopt()
        self.chore()
        self.git("push", "-q", "origin", "chore/tidy")
        self.merge_by_hand()
        self.git("push", "-q", "--no-verify", "origin", "development")
        other = self.tmp / "other"
        self.git("clone", "-q", "-b", "chore/tidy", str(self.remote), str(other), cwd=self.tmp)
        (other / "theirs.txt").write_text("o")
        self.git("add", "-A", cwd=other)
        self.git("commit", "-q", "-m", "chore: theirs", cwd=other)
        self.git("push", "-q", "origin", "chore/tidy", cwd=other)
        theirs = self.git("rev-parse", "HEAD", cwd=other)
        self.git("checkout", "-q", "chore/tidy")
        self.assertIn("no se borra", self.integrate(ok=False))
        self.assertIn(theirs, self.git("ls-remote", "--heads", "origin", "chore/tidy"))

    def test_local_commits_of_the_target_are_never_published_with_a_merge(self):
        # verifies: SPEC-0039/FM-08
        self.adopt()
        self.chore()
        before = self.git("rev-parse", "origin/development")
        self.git("checkout", "-q", "development")
        self.git("commit", "-q", "--no-verify", "--allow-empty", "-m", "by hand")
        self.git("checkout", "-q", "chore/tidy")
        self.assertIn("no están en", self.integrate(ok=False))
        self.assertEqual(self.git("ls-remote", "--heads", "origin", "development").split()[0], before)

    def test_only_a_single_fix_enters_a_red_development(self):
        # verifies: SPEC-0039/AC-05
        # verifies: SPEC-0039/AC-02
        # verifies: SPEC-0039/AC-12
        self.adopt('["verificador"]')
        self.env["FAKE_GH_BRANCH_CI"] = "fail"
        self.chore()
        self.assertIn("en rojo", self.integrate(ok=False))
        self.git("checkout", "-q", "development")
        self.chore("leak", "fix")
        self.mth("review", "record", "verificador", "--report", self.report(), "--summary", "Sin hallazgos.")
        self.mth("integrate", "--title", "fix: close leak", "--summary", "Arreglo.")
        self.assertEqual(self.git("ls-tree", "--name-only", "origin/development", "leak.txt"), "leak.txt")
        message = self.git("log", "-1", "--format=%B", "origin/development").splitlines()
        self.assertEqual(message[0], "fix: close leak")  # the same format as before, without a PR number
        self.assertEqual(message[2], "Merge fix/leak into development.")
        for expected in ("- Tests: `true` en verde", "| verificador | 0 | Sin hallazgos. |"):
            self.assertIn(expected, message)

    def test_repeating_the_release_completes_it_after_a_conflicting_way_back(self):
        # verifies: SPEC-0039/AC-11
        # verifies: SPEC-0039/FM-07
        self.adopt()
        test_mth._write(self.work / "changes/feat-widget.md", "---\nbump: minor\nrefs:\n---\n### Añadido\n- Widget.\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "chore: add widget", "-m", "Widget.", "-m", "Refs: n/a")
        self.git("push", "-q", "origin", "development")
        self.mth("release", ok=False, checks="fail")  # the release branch is cut and waits for CI
        self.git("checkout", "-q", "development")
        (self.work / "CHANGELOG.md").write_text("# Changelog\n\nNota de development.\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "chore: note", "-m", "Note.", "-m", "Refs: n/a")
        self.git("push", "-q", "origin", "development")
        self.assertIn("conflictos", self.mth("release", ok=False))
        branch = "chore/merge-main-v0-1-0"
        self.assertEqual(self.git("branch", "--show-current"), branch)
        self.assertIn(branch, self.git("ls-remote", "--heads", "origin"))
        self.assertEqual(self.git("status", "--porcelain", "--untracked-files=no"), "")  # the merge was aborted

        subprocess.run(["git", "merge", "origin/main"], cwd=self.work, env=self.env, capture_output=True)
        resolved = self.git("show", "origin/main:CHANGELOG.md") + "\nNota de development.\n"
        (self.work / "CHANGELOG.md").write_text(resolved)
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--summary", "merge main back", "--body", "Keep both.", "--refs", "n/a")
        self.mth("integrate", "--title", "chore: merge main back", "--summary", "Vuelta.")
        self.mth("release")
        self.git("fetch", "-q", "--prune", "--tags")
        self.assertIn("v0.1.0", self.git("tag", "--list"))
        self.assertNotIn("release/", self.git("ls-remote", "--heads", "origin"))
        self.git("merge-base", "--is-ancestor", "origin/main", "origin/development")


if __name__ == "__main__":
    unittest.main()
