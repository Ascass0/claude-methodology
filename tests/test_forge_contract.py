"""One contract for every forge client (SPEC-0034/AC-18, ADR-0035): the same guarantees with the fake gh and the fake glab."""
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

from mthlib import gh, glab  # noqa: E402
from mthlib.errors import MthError  # noqa: E402

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


class ForgeContract:
    """Behaviour every implementation of the forge boundary must have; subclasses bind it to a fake CLI."""

    cli = ""
    script = ""
    prefix = ""
    pipelines = {"pass": "", "fail": "", "none": ""}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.remote, self.work = self.tmp / "remote.git", self.tmp / "work"
        bindir = self.tmp / "bin"
        bindir.mkdir()
        (bindir / self.cli).write_text(f"#!/bin/sh\nexec {sys.executable} {HERE / self.script} \"$@\"\n")
        (bindir / self.cli).chmod(0o755)
        env = {"PATH": f"{bindir}:{os.environ['PATH']}", f"FAKE_{self.prefix}_STATE": str(self.tmp / "state.json"),
               f"FAKE_{self.prefix}_REMOTE": str(self.remote), **GIT_ENV}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        for module in (gh, glab):
            for name, value in (("_POLL_SECONDS", 0.0), ("_POLL_ATTEMPTS", 1), ("_CI_TIMEOUT", 0.0)):
                if not hasattr(module, name):
                    continue
                p = mock.patch.object(module, name, value)
                p.start()
                self.addCleanup(p.stop)
        self.git("init", "-q", "--bare", "-b", "main", str(self.remote), cwd=self.tmp)
        self.git("clone", "-q", str(self.remote), str(self.work), cwd=self.tmp)
        self.git("checkout", "-q", "-b", "main")
        (self.work / "a.txt").write_text("a")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "initial")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "-b", "feat/x")
        (self.work / "b.txt").write_text("b")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "work")
        self.git("push", "-q", "origin", "feat/x")
        self.client = self.make_client()

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.work, check=True, capture_output=True, text=True).stdout.strip()

    def set_pipeline(self, mode: str) -> None:
        os.environ[self.pipeline_var] = self.pipelines[mode]

    def test_the_request_is_idempotent(self):
        # verifies: SPEC-0034/AC-18
        first = self.client.ensure_pr("feat/x", "main", "title", "body")
        self.assertEqual(self.client.ensure_pr("feat/x", "main", "title", "body"), first)

    def test_a_red_pipeline_and_a_missing_one_with_ci_required_fail(self):
        # verifies: SPEC-0034/AC-18
        number = self.client.ensure_pr("feat/x", "main", "title", "body")
        self.set_pipeline("fail")
        with self.assertRaises(MthError):
            self.client.wait_checks(number, True)
        self.set_pipeline("none")
        with self.assertRaises(MthError) as ctx:
            self.client.wait_checks(number, True)
        self.assertIn("ci.required", ctx.exception.message)
        self.client.wait_checks(number, False)  # without ci.required it only warns
        self.set_pipeline("pass")
        self.client.wait_checks(number, True)

    def test_merge_makes_a_merge_commit_and_a_release_is_created_once(self):
        # verifies: SPEC-0034/AC-18
        number = self.client.ensure_pr("feat/x", "main", "title", "body")
        self.client.merge(number, "title (#1)", "Refs: n/a")
        self.git("fetch", "-q", "origin")
        self.assertEqual(len(self.git("rev-list", "--parents", "-n", "1", "origin/main").split()) - 1, 2)
        self.assertIn("title (#1)", self.git("log", "-1", "--format=%B", "origin/main"))
        self.client.release("v1.0.0", "notes")
        self.client.release("v1.0.0", "notes")
        self.assertEqual(json.loads((self.tmp / "state.json").read_text())["releases"], ["v1.0.0"])


class GitHubContract(ForgeContract, unittest.TestCase):
    cli, script, prefix, pipeline_var = "gh", "fake_gh.py", "GH", "FAKE_GH_CHECKS"
    pipelines = {"pass": "pass", "fail": "fail", "none": "none"}

    def make_client(self):
        return gh.GitHub(self.work, "o/r")


class GitLabContract(ForgeContract, unittest.TestCase):
    cli, script, prefix, pipeline_var = "glab", "fake_glab.py", "GLAB", "FAKE_GLAB_PIPELINE"
    pipelines = {"pass": "success", "fail": "failed", "none": "none"}

    def make_client(self):
        return glab.GitLab(self.work, "https://gitlab.com/acme/app.git")


if __name__ == "__main__":
    unittest.main()
