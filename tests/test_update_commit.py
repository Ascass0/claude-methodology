"""``mth update`` commits every file it writes (regression: the secrets workflow was left out of its commit)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_mth  # noqa: E402


class UpdateCommitTests(unittest.TestCase):
    setUp_base = test_mth.EndToEndTests.setUp
    tearDown = test_mth.EndToEndTests.tearDown
    git = test_mth.EndToEndTests.git
    mth = test_mth.EndToEndTests.mth
    mark_verified = test_mth.EndToEndTests.mark_verified

    def setUp(self):
        self.setUp_base()
        self.mth("init")
        cfg_path = self.work / ".claude/methodology.toml"
        text = test_mth.without_plan_gate(cfg_path.read_text()).replace('test = ""', 'test = "true"')
        cfg_path.write_text(text.replace('agents = ["verificador"]', "agents = []"))
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--scope", "methodology", "--summary", "configure repo",
                 "--body", "Set the test command.", "--refs", "n/a")
        self.mth("integrate", "--title", "chore(methodology): adopt claude-methodology", "--summary", "Adopción.")
        self.git("checkout", "-q", "development")

    def test_the_secrets_workflow_it_writes_is_in_its_commit(self):
        # regression: mth update wrote .github/workflows/secrets.yml but left it out of its own commit
        cfg_path = self.work / ".claude/methodology.toml"
        text = cfg_path.read_text().replace('\nci = ""', '\nci = "on"').replace("required = false  # TODO: activar cuando el repo tenga CI", "required = true")
        cfg_path.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "decide the secrets workflow")
        self.git("push", "-q", "origin", "development")
        self.mth("update")
        self.assertEqual(self.git("branch", "--show-current"), "chore/update-methodology")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn(".github/workflows/secrets.yml", self.git("show", "--stat", "--format=", "HEAD"))


if __name__ == "__main__":
    unittest.main()
