"""Secrets CI of GitLab and its surroundings (SPEC-0034/AC-12, AC-13, AC-15, AC-16, AC-17, AC-18)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_gitlab  # noqa: E402
import test_mth  # noqa: E402
from mthlib import forge, secretci, setup  # noqa: E402
from mthlib.config import parse  # noqa: E402
from test_secrets import BASE, install_fake  # noqa: E402

TEXT = secretci.TEMPLATES[forge.GITLAB].read_text(encoding="utf-8")


class GitlabTemplateTests(unittest.TestCase):
    def test_marked_pinned_and_bounded(self):
        # verifies: SPEC-0034/AC-12
        self.assertTrue(TEXT.startswith(secretci.MARK))
        self.assertRegex(TEXT, r'GITLEAKS_VERSION: "\d+\.\d+\.\d+"')
        self.assertRegex(TEXT, r'GITLEAKS_SHA256: "[0-9a-f]{64}"')
        self.assertRegex(TEXT, r"(?m)^  image: alpine:\d+\.\d+$")
        for needle in ("sha256sum -c", "timeout: 15 minutes", "--connect-timeout", "--max-time", "--retry 3", "--redact",
                       "--exit-code 2", "--baseline-path", "merge_request_event", '"main"', '"@DEVELOPMENT@"',
                       'GIT_DEPTH: "0"', secretci.PLACEHOLDER):
            self.assertIn(needle, TEXT)
        self.assertNotIn("gitleaks-action", TEXT)


class GitlabScanStepTests(unittest.TestCase):
    """The scan script of the template run for real with a fake gitleaks."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "one"]):
            subprocess.run(["git", *args], cwd=self.repo, env=env, check=True, capture_output=True)
        self.head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True, text=True).stdout.strip()
        shutil.copy(install_fake(self.tmp / "bin") / "gitleaks", self.repo / "gitleaks")
        block = TEXT.split("    - |\n", 1)[1]
        self.script = self.tmp / "scan.sh"
        self.script.write_text("\n".join(line[6:] for line in block.splitlines()).replace(secretci.PLACEHOLDER, "b.json"))
        self.env = {**env, "FAKE_GITLEAKS_LOG": str(self.tmp / "calls.log"), "FAKE_GITLEAKS_MODE": "clean",
                    "FAKE_GITLEAKS_GITLOG": "1", "CI_COMMIT_SHA": self.head}

    def scan(self, **env) -> subprocess.CompletedProcess:
        return subprocess.run(["sh", "-eu", str(self.script)], cwd=self.repo, env={**self.env, **env}, capture_output=True, text=True)

    def calls(self) -> str:
        return (self.tmp / "calls.log").read_text()

    def test_each_event_scans_its_own_range(self):
        # verifies: SPEC-0034/AC-12
        self.assertEqual(self.scan(CI_PIPELINE_SOURCE="merge_request_event", CI_MERGE_REQUEST_DIFF_BASE_SHA=self.head,
                                   CI_COMMIT_BEFORE_SHA="0" * 40).returncode, 0)
        self.assertIn(f"--log-opts={self.head}..{self.head}", self.calls())
        self.assertEqual(self.scan(CI_PIPELINE_SOURCE="push", CI_COMMIT_BEFORE_SHA="0" * 40).returncode, 0)
        self.assertNotIn("--log-opts=" + "0" * 40, self.calls())
        self.env["FAKE_GITLEAKS_MODE"] = "error"
        self.assertNotEqual(self.scan(CI_PIPELINE_SOURCE="push", CI_COMMIT_BEFORE_SHA="0" * 40).returncode, 0)


class GitlabWriterTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)

    def test_writes_its_own_file_and_never_the_gitlab_ci_yml(self):
        # verifies: SPEC-0034/AC-12
        # verifies: SPEC-0034/AC-13
        self.assertEqual(secretci.install(self.root, "b.json", forge.GITLAB), "absent")
        written = (self.root / ".gitlab/ci/secrets.yml").read_text()
        self.assertIn("baseline='b.json'", written)
        self.assertFalse((self.root / ".gitlab-ci.yml").exists())
        self.assertFalse((self.root / ".github").exists())
        self.assertEqual(secretci.install(self.root, "b.json", forge.GITLAB), "current")
        self.assertEqual(secretci.install(self.root, "c.json", forge.GITLAB), "stale")

    def test_a_foreign_file_is_left_alone(self):
        # verifies: SPEC-0034/AC-12
        path = self.root / ".gitlab/ci/secrets.yml"
        path.parent.mkdir(parents=True)
        path.write_text("mine: {}\n")
        self.assertEqual(secretci.install(self.root, "b.json", forge.GITLAB), "foreign")
        self.assertEqual(path.read_text(), "mine: {}\n")

    def test_the_include_is_detected_and_the_file_is_never_edited(self):
        # verifies: SPEC-0034/AC-13
        self.assertTrue(secretci.gitlab_include_missing(self.root))
        ci = self.root / ".gitlab-ci.yml"
        ci.write_text("stages: [test]\n")
        self.assertTrue(secretci.gitlab_include_missing(self.root))
        ci.write_text('include:\n  - local: ".gitlab/ci/secrets.yml"\n')
        self.assertFalse(secretci.gitlab_include_missing(self.root))

    def test_it_applies_to_gitlab_only_with_the_ci_on_and_required(self):
        # verifies: SPEC-0034/AC-12
        for forge_name, ci, required, expected in (("gitlab", "on", True, True), ("gitlab", "on", False, False),
                                                   ("gitlab", "off", True, False), ("none", "on", True, False),
                                                   ("github", "on", True, True)):
            with self.subTest(forge=forge_name, ci=ci, required=required):
                cfg = parse(Path("."), BASE.replace("version = 1\n", f'version = 1\nforge = "{forge_name}"\n', 1)
                            + f'[ci]\nrequired = {str(required).lower()}\n[secrets]\nci = "{ci}"\n')
                self.assertEqual(setup.secrets_workflow_applies(cfg), expected)


class GitlabAdoptionTests(test_gitlab.GitLabCase):
    """With the harness of the GitLab flow: init, update and doctor around the secrets CI and glab."""

    def decided(self) -> None:
        self.set_config('ci = ""', 'ci = "on"')
        self.set_config("required = false", "required = true")

    def test_update_writes_the_file_and_warns_about_the_include(self):
        # verifies: SPEC-0034/AC-13
        # verifies: SPEC-0034/AC-15
        self.decided()
        self.assertIn("secretos-workflow", self.mth("update", "--plan"))
        out = self.mth("update")
        self.assertIn('include: { local: ".gitlab/ci/secrets.yml" }', out)
        self.assertFalse((self.work / ".gitlab-ci.yml").exists())
        self.assertIn(".gitlab/ci/secrets.yml", self.git("show", "--stat", "--format=", "HEAD"))
        self.assertIn(".gitlab-ci.yml incluye", self.mth("doctor"))

    def test_the_ci_decision_is_asked_with_gitlab(self):
        # verifies: SPEC-0034/AC-15
        self.set_config("required = false", "required = true")
        self.assertIn("secretos-ci", self.mth("update", "--plan"))


class GitlabInitTests(unittest.TestCase):
    setUp = test_mth.EndToEndTests.setUp
    tearDown = test_mth.EndToEndTests.tearDown
    git = test_mth.EndToEndTests.git
    mth = test_mth.EndToEndTests.mth
    mark_verified = test_mth.EndToEndTests.mark_verified

    def test_init_writes_the_secrets_ci_and_warns_about_the_include(self):
        # verifies: SPEC-0034/AC-13
        test_mth.set_forge_url(self, "https://gitlab.com/acme/app.git")
        template = (HERE.parent / "plugins/methodology/templates/methodology.toml").read_text()
        config = self.tmp / "prepared.toml"
        config.write_text(template.replace('forge = "github"', 'forge = "gitlab"').replace('\nci = ""', '\nci = "on"'))
        out = self.mth("init", "--config", str(config))
        self.assertIn('include: { local: ".gitlab/ci/secrets.yml" }', out)
        self.assertTrue((self.work / ".gitlab/ci/secrets.yml").is_file())
        self.assertFalse((self.work / ".gitlab-ci.yml").exists())


if __name__ == "__main__":
    unittest.main()
