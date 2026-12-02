"""Work done by the commit-msg hook on every commit (SPEC-0029)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "plugins" / "methodology" / "scripts"
sys.path.insert(0, str(SCRIPTS))
MESSAGE = "chore(hook): check a message\n\nA body that explains the change.\n\nRefs: n/a\n"
# Runs `mth check-msg FILE` in this process and reports the modules it loaded and how many times it loaded the config.
PROBE = """
import json, runpy, sys
sys.path.insert(0, {scripts!r})
import mthlib.config as config
calls = []
original = config.load
config.load = lambda *a, **k: (calls.append(1), original(*a, **k))[1]
sys.argv = ["mth.py", "check-msg", {message!r}]
try:
    runpy.run_path({entry!r}, run_name="__main__")
except SystemExit:
    pass
print(json.dumps({{"modules": sorted(sys.modules), "loads": len(calls)}}))
"""


def probe(message: Path) -> dict:
    code = PROBE.format(scripts=str(SCRIPTS), message=str(message), entry=str(SCRIPTS / "mth.py"))
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return json.loads(out.splitlines()[-1])


class CommitMsgCostTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.message = Path(tmp.name) / "COMMIT_EDITMSG"
        self.message.write_text(MESSAGE, encoding="utf-8")
        self.report = probe(self.message)

    def test_check_msg_does_not_load_the_cli_or_the_adoption_code(self):
        # verifies: SPEC-0029/AC-08
        loaded = set(self.report["modules"])
        for module in ("mthlib.audit", "mthlib.adoption", "mthlib.survey", "mthlib.cli"):
            with self.subTest(module=module):
                self.assertNotIn(module, loaded)

    def test_check_msg_loads_the_config_once(self):
        # verifies: SPEC-0029/AC-08
        self.assertEqual(self.report["loads"], 1)


class InvalidConfigurationTests(unittest.TestCase):
    """An invalid configuration gives the same message and exit code as before the startup work."""

    CASES = {
        "version = 1\nbogus_key = 1\n": "Clave desconocida en la configuración: 'bogus_key'",
        "this is = not [valid\n": ".claude/methodology.toml no es TOML válido",
    }

    def run_mth(self, root: Path) -> subprocess.CompletedProcess:
        return subprocess.run(["sh", str(SCRIPTS / "mth"), "trace"], cwd=root, capture_output=True, text=True)

    def test_an_invalid_configuration_fails_with_its_message_and_exit_code_1(self):
        # verifies: SPEC-0029/AC-13
        # verifies: SPEC-0029/FM-07
        from mthlib.config import parse
        from mthlib.errors import EXIT_ERROR, MthError
        for text, expected in self.CASES.items():
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                subprocess.run(["git", "init", "-q"], cwd=root, check=True)
                (root / ".claude").mkdir()
                (root / ".claude" / "methodology.toml").write_text(text, encoding="utf-8")
                result = self.run_mth(root)
                with self.assertRaises(MthError) as raised:
                    parse(root, text)
                self.assertEqual(result.returncode, EXIT_ERROR)
                self.assertIn(expected, result.stdout + result.stderr)
                self.assertIn(raised.exception.message, result.stdout + result.stderr)  # the library's own message
                self.assertNotIn("Traceback", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
