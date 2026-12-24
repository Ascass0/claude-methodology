"""GitLab with glab (SPEC-0034, ADR-0035): integrate, release and hotfix against a fake glab with real merge commits."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_mth  # noqa: E402
from mthlib import forge  # noqa: E402
from mthlib.errors import MthError  # noqa: E402
from mthlib.proc import CommandTimeout  # noqa: E402
from mthlib.glab import GitLab, redact  # noqa: E402

GITLAB = "https://gitlab.com/acme/app.git"


class GitLabCase(unittest.TestCase):
    """Base of the GitLab cases: an adopted repository whose forge is GitLab; every forge step goes through glab, never gh."""

    setUp_base = test_mth.EndToEndTests.setUp
    tearDown = test_mth.EndToEndTests.tearDown
    git = test_mth.EndToEndTests.git
    mth = test_mth.EndToEndTests.mth
    mark_verified = test_mth.EndToEndTests.mark_verified
    parents = test_mth.EndToEndTests.parents
    report = test_mth.EndToEndTests.report

    def setUp(self):
        self.setUp_base()
        self.mth("init")  # still GitHub: the fake gh merges the adoption
        cfg_path = self.work / ".claude/methodology.toml"
        cfg_path.write_text(test_mth.without_plan_gate(cfg_path.read_text()).replace('test = ""', 'test = "true"')
                            .replace('agents = ["verificador"]', "agents = []"))
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--scope", "methodology", "--summary", "configure repo",
                 "--body", "Set the test command.", "--refs", "n/a")
        self.mth("integrate", "--title", "chore(methodology): adopt claude-methodology", "--summary", "Adopción.")
        self.git("checkout", "-q", "development")
        self.cfg_path = cfg_path
        self.set_config('forge = "github"', 'forge = "gitlab"')
        test_mth.set_forge_url(self, GITLAB)
        self.gh_calls = self.tmp / "gh-calls.log"  # from here on, any call to gh is a failure
        bindir = self.tmp / "bin"
        (bindir / "gh").write_text(f"#!/bin/sh\necho \"$@\" >> {self.gh_calls}\nexit 1\n")
        (bindir / "glab").write_text(f"#!/bin/sh\nexec {sys.executable} {HERE / 'fake_glab.py'} \"$@\"\n")
        (bindir / "glab").chmod(0o755)
        self.glab_state = self.tmp / "glab.json"
        self.env.update({"FAKE_GLAB_STATE": str(self.glab_state), "FAKE_GLAB_REMOTE": str(self.remote)})

    def set_config(self, old: str, new: str) -> None:
        self.cfg_path.write_text(self.cfg_path.read_text().replace(old, new))
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "configure")
        self.git("push", "-q", "origin", "development")

    def glab(self) -> dict:
        return json.loads(self.glab_state.read_text()) if self.glab_state.exists() else {"mrs": [], "releases": [], "calls": []}

    def chore(self, name: str = "tidy") -> None:
        self.mth("branch", "chore", name)
        (self.work / f"{name}.txt").write_text("t")
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--summary", "tidy up", "--body", "Tidy.", "--refs", "n/a")

    def integrate(self, ok=True) -> str:
        return self.mth("integrate", "--title", "chore: tidy up", "--summary", "Orden.", ok=ok)

    def publish(self, ok=True) -> str:
        if not (self.work / "changes/feat-widget.md").exists() and not self.glab()["mrs"]:
            self.prepare_fragment()
        return self.mth("release", ok=ok)

    def prepare_fragment(self) -> None:
        test_mth._write(self.work / "changes/feat-widget.md", "---\nbump: minor\nrefs:\n---\n### Añadido\n- Widget.\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "add widget fragment")
        self.git("push", "-q", "origin", "development")


class GitLabFlowTests(GitLabCase):
    def test_integrate_merges_locally_without_a_merge_request(self):
        # verifies: SPEC-0039/AC-01
        self.chore()
        out = self.integrate()
        self.assertFalse(self.gh_calls.exists())
        self.assertIn("integrada en development", out)
        self.assertEqual(self.parents("origin/development"), 2)
        self.assertEqual(self.git("branch", "--list", "chore/tidy"), "")
        self.assertEqual(self.glab()["mrs"], [])

    def test_a_red_pipeline_of_development_blocks_the_integration(self):
        # verifies: SPEC-0039/AC-05
        self.chore()
        before = self.git("rev-parse", "origin/development")
        self.env["FAKE_GLAB_BRANCH_CI"] = "failed"
        self.integrate(ok=False)
        self.assertEqual(self.git("rev-parse", "origin/development"), before)

    def test_release_merges_through_glab_with_a_merge_commit(self):
        # verifies: SPEC-0034/AC-01
        # verifies: SPEC-0034/AC-04
        # verifies: SPEC-0034/AC-08
        self.publish()
        self.assertFalse(self.gh_calls.exists())
        self.assertEqual(self.parents("origin/main"), 2)
        state = self.glab()
        self.assertEqual([m["state"] for m in state["mrs"]], ["merged"])
        self.assertIn("PUT merge_requests/1/merge", state["calls"])

    def test_an_open_merge_request_is_reused(self):
        # verifies: SPEC-0034/AC-04
        self.env["FAKE_GLAB_PIPELINE"] = "running"
        self.publish(ok=False)
        self.env["FAKE_GLAB_PIPELINE"] = "success"
        self.publish()
        self.assertEqual(len(self.glab()["mrs"]), 1)

    def test_a_red_pipeline_never_merges(self):
        # verifies: SPEC-0034/AC-05
        self.prepare_fragment()
        before = self.git("rev-parse", "origin/main")
        for status in ("failed", "canceled", "skipped"):
            with self.subTest(status=status):
                self.env["FAKE_GLAB_PIPELINE"] = status
                self.assertIn(status, self.publish(ok=False))
                self.assertEqual(self.git("rev-parse", "origin/main"), before)
        self.assertNotIn("PUT merge_requests/1/merge", self.glab()["calls"])

    def test_no_pipeline_fails_with_ci_required(self):
        # verifies: SPEC-0034/AC-06
        self.set_config("required = false", "required = true")
        self.env["FAKE_GLAB_PIPELINE"] = "none"
        self.prepare_fragment()
        before = self.git("rev-parse", "origin/main")
        self.assertIn("ci.required = true", self.publish(ok=False))
        self.assertEqual(self.git("rev-parse", "origin/main"), before)
        self.assertNotIn("PUT merge_requests/1/merge", self.glab()["calls"])

    def test_no_pipeline_continues_without_ci_required(self):
        # verifies: SPEC-0034/AC-06
        self.env["FAKE_GLAB_PIPELINE"] = "none"
        self.assertIn("no tiene pipeline", self.publish())
        self.assertEqual(self.parents("origin/main"), 2)

    def test_the_project_must_use_merge_commits_and_require_the_pipeline(self):
        # verifies: SPEC-0034/AC-07
        self.prepare_fragment()
        before = self.git("rev-parse", "origin/main")
        self.env["FAKE_GLAB_MERGE_METHOD"] = "ff"
        self.assertIn("Merge method", self.publish(ok=False))
        self.env["FAKE_GLAB_MERGE_METHOD"] = "merge"
        self.env["FAKE_GLAB_REQUIRE_PIPELINE"] = "no"
        self.assertIn("Pipelines must succeed", self.publish(ok=False))
        self.assertEqual(self.git("rev-parse", "origin/main"), before)

    def test_without_a_usable_glab_nothing_is_modified(self):
        # verifies: SPEC-0034/AC-02
        self.prepare_fragment()
        status, head = self.git("status", "--porcelain"), self.git("rev-parse", "HEAD")
        self.env["FAKE_GLAB_AUTH"] = "no"
        self.assertIn("glab auth login --hostname gitlab.com", self.publish(ok=False))
        self.assertEqual(self.glab()["mrs"], [])
        (self.tmp / "bin" / "glab").unlink()
        self.assertIn("glab", self.publish(ok=False))
        self.assertEqual((self.git("status", "--porcelain"), self.git("rev-parse", "HEAD")), (status, head))

    def test_release_and_hotfix_finish_also_need_a_usable_glab(self):
        # verifies: SPEC-0034/AC-02
        self.prepare_fragment()
        self.env["FAKE_GLAB_AUTH"] = "no"
        status, head = self.git("status", "--porcelain"), self.git("rev-parse", "HEAD")
        self.assertIn("glab auth login", self.mth("release", ok=False))
        self.assertEqual(self.git("ls-remote", "--heads", "origin", "release/*"), "")
        self.assertEqual((self.git("status", "--porcelain"), self.git("rev-parse", "HEAD")), (status, head))
        self.git("checkout", "-q", "-b", "hotfix/leak")
        self.assertIn("glab auth login", self.mth("hotfix", "finish", ok=False))
        self.assertEqual(self.glab()["mrs"], [])

    def test_an_old_or_unreadable_glab_is_refused(self):
        # verifies: SPEC-0034/AC-02
        # verifies: SPEC-0034/FM-13
        self.prepare_fragment()
        for version, said in (("1.39.9", "1.40.0"), ("dev", "sin versión legible")):
            with self.subTest(version=version):
                self.env["FAKE_GLAB_VERSION"] = version
                self.assertIn(said, self.publish(ok=False))
                self.assertEqual(self.glab()["mrs"], [])

    def test_the_merge_is_bound_to_the_commit_whose_pipeline_passed(self):
        # verifies: SPEC-0034/AC-08
        self.publish()
        calls = [c for c in self.glab()["calls"] if c.startswith("PUT")]
        self.assertEqual(len(calls), 1)
        client = GitLab(Path("."), GITLAB)
        client._verified[7] = "abc123"
        with mock.patch("mthlib.glab.run") as run:
            run.return_value.returncode, run.return_value.stdout, run.return_value.stderr = 0, "{\"merge_method\": \"merge\", \"only_allow_merge_if_pipeline_succeeds\": true}", ""
            client.merge(7, "s", "b")
        self.assertIn("sha=abc123", run.call_args.args[0])

    def test_a_slow_pipeline_stops_the_run_without_merging(self):
        # verifies: SPEC-0034/AC-05
        self.prepare_fragment()
        self.env["FAKE_GLAB_PIPELINE"] = "running"
        self.assertIn("sigue en running", self.publish(ok=False))
        self.assertNotIn("PUT merge_requests/1/merge", self.glab()["calls"])

    def test_the_gitlab_release_is_only_published_when_configured(self):
        # verifies: SPEC-0034/AC-09
        self.set_config("github_release = true", "github_release = false")
        self.prepare_fragment()
        self.mth("release")
        self.assertEqual(self.glab()["releases"], [])
        self.git("fetch", "-q", "--tags")
        self.assertIn("v0.1.0", self.git("tag", "--list"))

    def test_errors_never_show_a_token(self):
        # verifies: SPEC-0034/AC-14
        self.prepare_fragment()
        self.env["FAKE_GLAB_FAIL"] = "merge_requests"
        out = self.publish(ok=False)
        self.assertNotIn("glpat-", out)
        self.assertNotIn("SECRET" + "1" * 12, out)

    def test_release_and_hotfix_publish_through_glab(self):
        # verifies: SPEC-0034/AC-10
        # verifies: SPEC-0034/AC-11
        self.set_config("agents = []", 'agents = ["verificador"]')
        test_mth._write(self.work / "specs/features/SPEC-0001-x.md", "# SPEC-0001 · X\n")
        self.prepare_fragment()
        self.env["FAKE_GLAB_PIPELINE"] = "failed"
        self.assertIn("failed", self.mth("release", ok=False))
        self.env["FAKE_GLAB_PIPELINE"] = "success"
        self.assertIn("Reanudando release/v0.1.0", self.mth("release"))
        self.assertFalse(self.gh_calls.exists())
        self.git("fetch", "-q", "--tags")
        self.assertIn("v0.1.0", self.git("tag", "--list"))
        self.assertEqual(self.parents("origin/main"), 2)
        self.git("merge-base", "--is-ancestor", "v0.1.0", "origin/development")
        self.assertEqual(self.glab()["releases"], ["v0.1.0"])
        self.mth("branch", "hotfix", "leak", "--spec", "SPEC-0001")
        (self.work / "leak.txt").write_text("l")
        hf = self.work / "changes/hotfix-leak.md"
        hf.write_text(hf.read_text().replace("<describe el cambio para quien usa el proyecto>", "Fuga corregida.")
)
        self.git("add", "-A")
        self.mth("commit", "--type", "fix", "--summary", "close leaked handle", "--body", "Close on exit.", "--refs", "SPEC-0001")
        self.mth("review", "record", "verificador", "--report", self.report(), "--summary", "Regresión OK.")
        self.mth("hotfix", "finish")
        self.git("fetch", "-q", "--tags")
        self.assertIn("v0.1.1", self.git("tag", "--list"))
        self.git("merge-base", "--is-ancestor", "v0.1.1", "origin/development")
        self.assertEqual(self.glab()["releases"], ["v0.1.0", "v0.1.1"])
        self.assertFalse(self.gh_calls.exists())

    def test_hotfix_finish_still_refuses_without_a_forge(self):
        # verifies: SPEC-0034/AC-11
        self.set_config('forge = "gitlab"', 'forge = "none"')
        self.git("checkout", "-q", "-b", "hotfix/leak")
        status, head = self.git("status", "--porcelain"), self.git("rev-parse", "HEAD")
        self.assertIn("forge = none", self.mth("hotfix", "finish", ok=False))
        self.assertEqual((self.git("status", "--porcelain"), self.git("rev-parse", "HEAD")), (status, head))


class GitLabClientTests(unittest.TestCase):
    def test_the_remote_is_validated_and_encoded_before_any_call(self):
        # verifies: SPEC-0034/AC-03
        for url in ("https://gitlab.com/acme/ap$p.git", "https://gitlab.com/acme/../x.git", "https://gitlab.com/solo.git",
                    "https://gitlab.com/a b/c.git", "https://-oProxy.com/acme/app.git", ""):
            with self.subTest(url=url), mock.patch("mthlib.glab.run") as run:
                with self.assertRaises(MthError):
                    GitLab(Path("."), url).ensure_ready()
                run.assert_not_called()
        with mock.patch("mthlib.glab.run") as run:
            run.return_value.returncode, run.return_value.stdout = 0, "[]"
            GitLab(Path("."), "git@gitlab.empresa.com:grupo/sub/app.git").find_mr("feat/x", "development")
        args = run.call_args.args[0]
        self.assertEqual(args[:5], ["glab", "api", "--hostname", "gitlab.empresa.com", "-X"])
        self.assertIn("projects/grupo%2Fsub%2Fapp/merge_requests?", args[6])
        self.assertIn("source_branch=feat%2Fx", args[6])

    def test_a_timeout_or_a_non_json_answer_stops_before_merging(self):
        # verifies: SPEC-0034/FM-06
        client = GitLab(Path("."), GITLAB)
        with mock.patch("mthlib.glab.run", side_effect=CommandTimeout("glab no respondió")) as run:
            with self.assertRaises(CommandTimeout):
                client.merge(1, "s", "b")
        self.assertEqual(run.call_count, 1)  # the project check timed out: no merge call followed
        with mock.patch("mthlib.glab.run") as run:
            run.return_value.returncode, run.return_value.stdout, run.return_value.stderr = 0, "<html>oops</html>", ""
            with self.assertRaises(MthError) as ctx:
                client.merge(1, "s", "b")
        self.assertIn("no es JSON", ctx.exception.message)
        self.assertEqual(run.call_count, 1)

    def test_an_unexpected_answer_or_a_failing_release_probe_is_a_clear_error(self):
        # verifies: SPEC-0034/FM-06
        client = GitLab(Path("."), GITLAB)
        with mock.patch("mthlib.glab.run") as run:
            run.return_value.returncode, run.return_value.stdout, run.return_value.stderr = 0, '{"id": 3}', ""
            with self.assertRaises(MthError) as ctx:
                client.ensure_pr("feat/x", "main", "t", "b")
        self.assertIn("forma inesperada", ctx.exception.message)
        with mock.patch("mthlib.glab.run") as run:
            run.return_value.returncode, run.return_value.stdout, run.return_value.stderr = 1, "", "502 Bad Gateway"
            with self.assertRaises(MthError) as ctx:
                client.release("v1.0.0", "notes")
        self.assertIn("No se pudo comprobar", ctx.exception.message)
        self.assertEqual(run.call_count, 1)  # no POST after an error that is not a 404

    def test_only_a_real_not_found_means_the_release_is_absent(self):
        # verifies: SPEC-0034/FM-14
        client = GitLab(Path("."), GITLAB)
        with mock.patch("mthlib.glab.run") as run:
            run.return_value.returncode, run.return_value.stdout, run.return_value.stderr = 1, "", "500 Internal error on v1.404.0"
            with self.assertRaises(MthError):
                client.release("v1.404.0", "notes")
        self.assertEqual(run.call_count, 1)

    def test_a_wrong_number_in_the_environment_is_a_clear_error(self):
        # verifies: SPEC-0034/FM-06
        for bad in ("abc", "nan", "inf", "-1"):
            with self.subTest(value=bad), mock.patch.dict("os.environ", {"MTH_CI_TIMEOUT": bad}):
                with self.assertRaises(MthError) as ctx:
                    forge.env_number("MTH_CI_TIMEOUT", "3600")
                self.assertIn("MTH_CI_TIMEOUT", ctx.exception.message)
        with mock.patch.dict("os.environ", {"MTH_CI_TIMEOUT": "0"}):
            self.assertEqual(forge.env_number("MTH_CI_TIMEOUT", "3600"), 0)

    def test_a_project_answer_that_is_not_an_object_is_a_clear_error(self):
        # verifies: SPEC-0034/FM-06
        client = GitLab(Path("."), GITLAB)
        with mock.patch("mthlib.glab.run") as run:
            run.return_value.returncode, run.return_value.stdout, run.return_value.stderr = 0, "[1]", ""
            with self.assertRaises(MthError) as ctx:
                client.merge(1, "s", "b")
        self.assertIn("forma inesperada", ctx.exception.message)
        self.assertEqual(run.call_count, 1)

    def test_a_green_pipeline_without_a_commit_is_refused(self):
        # verifies: SPEC-0034/FM-14
        client = GitLab(Path("."), GITLAB)
        with mock.patch("mthlib.glab.run") as run:
            run.return_value.returncode, run.return_value.stderr = 0, ""
            run.return_value.stdout = '{"head_pipeline": {"status": "success"}}'
            with self.assertRaises(MthError) as ctx:
                client.wait_checks(1, True)
        self.assertIn("a qué commit", ctx.exception.message)
        self.assertNotIn(1, client._verified)  # nothing to bind a merge to

    def test_a_token_cut_by_the_truncation_is_still_redacted(self):
        # verifies: SPEC-0034/AC-14
        token = "glpat-" + "x" * 20
        with mock.patch("mthlib.glab.run") as run:
            run.return_value.returncode, run.return_value.stdout = 1, ""
            run.return_value.stderr = "a" * 1495 + token  # the 1500-char tail would start inside the token
            with self.assertRaises(MthError) as ctx:
                GitLab(Path("."), GITLAB)._glab("api")
        self.assertNotIn("x" * 8, ctx.exception.hint)

    def test_tokens_are_redacted(self):
        # verifies: SPEC-0034/AC-14
        token, bearer = "glpat-" + "abc123DEF456ghi789", "eyJhbGciOi" + ".xyz"
        text = f"401 PRIVATE-TOKEN: {token} and Bearer {bearer}"
        for secret in (token, bearer):
            self.assertNotIn(secret, redact(text))
        self.assertIn("401", redact(text))

    def test_an_existing_release_is_not_created_again(self):
        # verifies: SPEC-0034/AC-09
        calls = []

        def fake_run(args, **kwargs):
            calls.append(args)
            proc = mock.Mock(returncode=0, stdout="{}", stderr="")
            return proc

        with mock.patch("mthlib.glab.run", side_effect=fake_run):
            GitLab(Path("."), GITLAB).release("v1.0.0", "notes")
        self.assertEqual([a[args_index(a)] for a in calls], ["GET"])


def args_index(args: list[str]) -> int:
    return args.index("-X") + 1


class ForgeBoundaryTests(unittest.TestCase):
    def test_flow_does_not_call_gh_or_glab(self):
        # verifies: SPEC-0034/AC-01
        source = (HERE.parent / "plugins/methodology/scripts/mthlib/flow.py").read_text()
        for needle in ('"gh"', '"glab"', "import GitHub", "import GitLab", "GitHub(", "GitLab("):
            self.assertNotIn(needle, source)
        self.assertTrue(forge.automated("gitlab") and forge.automated("github") and not forge.automated("none"))


if __name__ == "__main__":
    unittest.main()
