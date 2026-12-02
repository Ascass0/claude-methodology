"""The guard decides read-only commands without loading the configuration (SPEC-0031)."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugins" / "methodology" / "scripts"))

from mthlib import guard  # noqa: E402

CONTEXTS = [(set(), None), ({"main", "development"}, "main"), ({"main", "development"}, "feat/x")]


class FastPathTests(unittest.TestCase):
    def run_main(self, command: str) -> tuple[int, mock.Mock]:
        with mock.patch.object(guard, "_context", wraps=guard._context) as context:
            code = guard.main('{"tool_input": {"command": %s}, "cwd": "."}' % __import__("json").dumps(command))
        return code, context

    def test_read_only_git_and_unjudged_programs_are_decided_without_the_configuration(self):
        # verifies: SPEC-0031/AC-01
        for command in ("git status", "git log --oneline -5", "git -C /tmp diff HEAD~1", "git show abc | head",
                        "git status && git diff && ls", "git grep -n 'git push' src", "echo git; git rev-parse HEAD"):
            with self.subTest(command=command):
                self.assertTrue(guard.decidable_without_config(command))
                code, context = self.run_main(command)
                self.assertEqual(code, 0)
                context.assert_not_called()

    def test_no_verify_takes_the_full_path(self):
        # verifies: SPEC-0031/AC-02
        # verifies: SPEC-0031/FM-04
        self.assertFalse(guard.decidable_without_config("git log --no-verify"))

    def test_anything_that_can_be_judged_takes_the_full_path(self):
        # verifies: SPEC-0031/AC-03
        # verifies: SPEC-0031/FM-01
        # verifies: SPEC-0031/FM-02
        for command in ("git status; git push", "git log && git commit -m x", "sudo git push", "(git push)",
                        "FOO=1 git push", "env GIT_X=1 git reset --hard", "git", "git -C x", "gh pr merge 1",
                        "glab mr accept 1", "sh scripts/mth integrate", "$MTH commit", "git branch -D main",
                        "git status | xargs git push", "git status\ngit tag -d v1", "git fetch"):
            with self.subTest(command=command):
                self.assertFalse(guard.decidable_without_config(command))

    def test_the_fast_path_never_differs_from_the_full_decision(self):
        # verifies: SPEC-0031/AC-03
        pieces = ["git status", "git log", "git push origin main", "git commit -m x", "git reset --hard", "ls",
                  "git diff --no-verify", "mth integrate", "git rebase main", "git show HEAD", "git tag -d v1"]
        for first in pieces:
            for second in pieces:
                command = f"{first} && {second}"
                if not guard.decidable_without_config(command):
                    continue
                for protected, current in CONTEXTS:
                    with self.subTest(command=command, current=current):
                        self.assertIsNone(guard.violation(command, protected, current))
                        for level in guard.CONFIRM:
                            self.assertIsNone(guard.confirmation(command, level))

    def test_no_read_only_subcommand_is_judged_by_any_rule(self):
        # verifies: SPEC-0031/AC-04
        # verifies: SPEC-0031/FM-03
        judged = {sub for rules in guard.CONFIRM.values() for _, sub in rules}
        self.assertFalse(judged & guard.READ_ONLY_GIT)
        for sub in sorted(guard.READ_ONLY_GIT):
            for protected, current in CONTEXTS:
                for args in ("", " -f", " --hard", " -D main", " -d v1", " --delete", " --rebase", " -n"):
                    with self.subTest(sub=sub, current=current, args=args):
                        self.assertIsNone(guard.violation(f"git {sub}{args}", protected, current))


class ImportCostTests(unittest.TestCase):
    def test_the_guard_does_not_import_dataclasses_or_inspect(self):
        # verifies: SPEC-0031/AC-05
        code = "import sys; import mthlib.guard; print(sorted({'dataclasses', 'inspect'} & set(sys.modules)))"
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT / "plugins" / "methodology" / "scripts",
                             capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(out, "[]")


if __name__ == "__main__":
    unittest.main()
