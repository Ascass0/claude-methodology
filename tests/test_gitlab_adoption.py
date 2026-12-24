"""GitLab in the adoption and the diagnosis (SPEC-0034/AC-16, AC-17): CI deduced from .gitlab-ci.yml, glab checked by doctor."""
from __future__ import annotations

import sys
import tomllib
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_gitlab  # noqa: E402
import test_mth  # noqa: E402


class GitlabDoctorTests(test_gitlab.GitLabCase):
    def test_doctor_checks_glab_and_ci_required_with_gitlab_but_not_with_none(self):
        # verifies: SPEC-0034/AC-17
        out = self.mth("doctor")
        self.assertIn("glab instalado y autenticado", out)
        self.assertIn("ci.required = true", out)
        self.env["FAKE_GLAB_AUTH"] = "no"
        self.assertIn("✗ glab instalado y autenticado", self.mth("doctor", ok=False))
        self.set_config('forge = "gitlab"', 'forge = "none"')
        out = self.mth("doctor")
        self.assertNotIn("glab instalado", out)
        self.assertNotIn("ci.required", out)


class GitlabSurveyTests(unittest.TestCase):
    setUp = test_mth.EndToEndTests.setUp
    tearDown = test_mth.EndToEndTests.tearDown
    git = test_mth.EndToEndTests.git
    mth = test_mth.EndToEndTests.mth
    mark_verified = test_mth.EndToEndTests.mark_verified

    def config(self) -> dict:
        return tomllib.loads((self.work / ".claude/methodology.toml").read_text())

    def test_ci_follows_the_gitlab_ci_yml_and_no_ci_is_created(self):
        # verifies: SPEC-0034/AC-16
        test_mth.set_forge_url(self, "https://gitlab.com/acme/app.git")
        self.mth("init")
        self.assertFalse(self.config()["ci"]["required"])
        self.assertFalse((self.work / ".gitlab-ci.yml").exists())
        self.assertFalse((self.work / ".github").exists())

    def test_with_a_gitlab_ci_yml_ci_is_required(self):
        # verifies: SPEC-0034/AC-16
        test_mth.set_forge_url(self, "https://gitlab.com/acme/app.git")
        (self.work / ".gitlab-ci.yml").write_text("test:\n  script: [true]\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "ci")
        self.git("push", "-q", "origin", "main")
        self.mth("init")
        self.assertTrue(self.config()["ci"]["required"])


if __name__ == "__main__":
    unittest.main()
