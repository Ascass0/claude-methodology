"""The launcher and its interpreter cache (SPEC-0029, ADR-0028): fake interpreters count what the launcher starts."""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "plugins" / "methodology" / "scripts"
LAUNCHER = SCRIPTS / "mth"
UTILITIES = ("dirname", "mkdir", "mv", "rm")  # what the launcher needs besides shell builtins
MESSAGE = "✗ claude-methodology necesita Python >= 3.11 y no lo encuentra (define MTH_PYTHON).\n"
VERSION = re.compile(r"^\d+\.\d+\.\d+$")


def real_python() -> str:
    return shutil.which("python3.12") or shutil.which("python3.11") or sys.executable


def old_python() -> str | None:
    """A Python < 3.11 present on the machine, as its own absolute path."""
    for name in ("python3.10", "python3.9", "python3.8", "python3"):
        path = shutil.which(name)
        if path and subprocess.run([path, "-c", "import sys; sys.exit(sys.version_info >= (3, 11))"],
                                   capture_output=True).returncode == 0:
            return path
    return None


class LauncherCase(unittest.TestCase):
    """A scratch ``PATH`` with only the utilities the launcher needs, a temporary home and a temporary cache."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name in UTILITIES:
            (self.bin / name).symlink_to(shutil.which(name))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.cache = self.tmp / "cache" / "launcher" / "interpreter"
        self.logs = self.tmp / "logs"
        self.logs.mkdir()

    def fake(self, name: str, directory: Path | None = None, *, modern: bool = True) -> Path:
        """An interpreter that logs each start; ``modern`` False fails the version check like an old Python."""
        path = (directory or self.bin) / name
        log = self.logs / f"{path.name}.log"
        check = "exit 0" if modern else "exit 1"
        path.write_text(f'#!/bin/sh\necho "$*" >> "{log}"\nif [ "$1" = "-c" ]; then {check}; fi\n'
                        f'printf "%s %s\\n" "${{MTH_CACHED_INTERPRETER-unset}}" "${{MTH_NO_CACHE-unset}}" >> "{log}.env"\n'
                        f'exec {real_python()} "$@"\n', encoding="utf-8")
        path.chmod(0o755)
        return path

    def starts(self, name: str) -> list[str]:
        log = self.logs / f"{name}.log"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def environment(self, **extra: str) -> dict[str, str]:
        return {"PATH": str(self.bin), "HOME": str(self.home), "MTH_LAUNCHER_CACHE": str(self.cache), **extra}

    def run_mth(self, *args: str, launcher: Path = LAUNCHER, **extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(["/bin/sh", str(launcher), *(args or ("--version",))], env=self.environment(**extra),
                              capture_output=True, text=True, cwd=self.tmp)

    def without_absolute_candidates(self) -> Path:
        """A copy of the launcher whose hard-coded interpreter paths point nowhere, to test «no Python at all»."""
        scripts = self.tmp / "scripts"
        scripts.mkdir()
        text = re.sub(r"/usr(/local)?/bin/python3\.", "/nonexistent/python3.", LAUNCHER.read_text(encoding="utf-8"))
        (scripts / "mth").write_text(text, encoding="utf-8")
        shutil.copy(SCRIPTS / "mth.py", scripts / "mth.py")
        return scripts / "mth"

    def assertRan(self, result: subprocess.CompletedProcess) -> None:
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stdout.strip(), VERSION)


class LauncherTests(LauncherCase):
    def test_skips_old_python_shims(self):
        # regression: the launcher ran a pyenv shim that resolves python3 to a version older than 3.11
        for name in ("python3", "python3.12", "python3.13", "python3.14"):
            shim = self.bin / name
            shim.write_text("#!/bin/sh\nexit 1\n")  # behaves like a pyenv shim for a missing version
            shim.chmod(0o755)
        (self.bin / "python3.11").write_text(f'#!/bin/sh\nexec {real_python()} "$@"\n')
        (self.bin / "python3.11").chmod(0o755)
        self.assertRan(self.run_mth())

    def test_no_python_prints_the_message_and_exits_1(self):
        # verifies: SPEC-0029/AC-07
        # verifies: SPEC-0029/FM-03
        result = self.run_mth(launcher=self.without_absolute_candidates())
        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "", MESSAGE))
        self.assertFalse(self.cache.exists())

    def test_an_interpreter_that_is_too_old_is_not_chosen_or_cached(self):
        # verifies: SPEC-0029/AC-07
        self.fake("python3.12", modern=False)
        result = self.run_mth(launcher=self.without_absolute_candidates())
        self.assertEqual((result.returncode, result.stderr), (1, MESSAGE))
        self.assertFalse(self.cache.exists())


class CacheTests(LauncherCase):
    def test_a_valid_cache_starts_no_other_interpreter(self):
        # verifies: SPEC-0029/AC-01
        newest, other = self.fake("python3.13"), self.fake("python3.12")
        self.assertRan(self.run_mth())  # the full search runs and remembers python3.13
        self.assertEqual(self.cache.read_text(encoding="utf-8"), f"{newest}\n")
        self.assertEqual(self.starts("python3.12"), [])
        for log in self.logs.glob("*.log"):
            log.unlink()
        self.assertRan(self.run_mth())
        self.assertEqual(len(self.starts("python3.13")), 1)
        self.assertNotIn("-c", self.starts("python3.13")[0].split()[:1])
        self.assertEqual(self.starts("python3.12"), [])
        self.assertTrue(other.exists())

    def test_the_search_order_is_kept_without_a_cache(self):
        # verifies: SPEC-0029/AC-04
        for name in ("python3.11", "python3.13", "python3.12"):
            self.fake(name)
        self.assertRan(self.run_mth())
        self.assertEqual(self.cache.read_text(encoding="utf-8"), f"{self.bin / 'python3.13'}\n")

    def test_mth_python_wins_and_the_cache_is_not_read(self):
        # verifies: SPEC-0029/AC-02
        chosen, cached = self.fake("python-chosen"), self.fake("python3.12")
        self.cache.parent.mkdir(parents=True)
        self.cache.write_text(f"{cached}\n", encoding="utf-8")
        self.assertRan(self.run_mth(MTH_PYTHON=str(chosen)))
        self.assertEqual(self.starts("python3.12"), [])
        self.assertEqual(self.cache.read_text(encoding="utf-8"), f"{cached}\n")

    def test_the_cache_is_untrusted_input(self):
        # verifies: SPEC-0029/AC-03
        # verifies: SPEC-0029/FM-01
        valid = self.fake("python3.12")
        evil = self.fake("evil")  # an executable that is not a python*
        weird = self.fake("python3\x1bx")  # a python* whose name carries a control character
        folder = self.bin / "python3.13"
        folder.mkdir()  # a directory named like an interpreter
        cases = {
            "empty": b"",
            "two lines": f"{valid}\n{valid}\n".encode(),
            "no newline": str(valid).encode(),
            "relative path": b"python3.12\n",
            "leading space": f" {valid}\n".encode(),
            "missing file": f"{self.bin}/python3.99\n".encode(),
            "directory": f"{folder}\n".encode(),
            "not a python": f"{evil}\n".encode(),
            "control character": f"{weird}\n".encode(),
            "binary": b"\x00\xff\xfe\n",
        }
        for label, content in cases.items():
            with self.subTest(label):
                self.cache.parent.mkdir(parents=True, exist_ok=True)
                self.cache.write_bytes(content)
                self.assertRan(self.run_mth())
                self.assertEqual(self.cache.read_text(encoding="utf-8"), f"{valid}\n")
                self.assertEqual(self.starts("evil"), [])
                self.assertEqual(self.starts("python3\x1bx"), [])

    def test_the_cache_is_written_atomically_for_the_owner_only(self):
        # verifies: SPEC-0029/AC-04
        self.fake("python3.12")
        self.assertRan(self.run_mth())
        self.assertEqual(stat.S_IMODE(self.cache.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.cache.parent.stat().st_mode), 0o700)
        self.assertEqual([p.name for p in self.cache.parent.iterdir()], ["interpreter"])

    def test_a_cache_that_cannot_be_written_does_not_fail_the_command(self):
        # verifies: SPEC-0029/AC-05
        # verifies: SPEC-0029/FM-04
        self.fake("python3.12")
        blocker = self.tmp / "blocker"
        blocker.write_text("a file where a directory is needed")
        result = self.run_mth(MTH_LAUNCHER_CACHE=str(blocker / "launcher" / "interpreter"))
        self.assertRan(result)
        self.assertEqual(result.stderr, "")

    def test_the_default_cache_lives_in_the_user_cache_directory(self):
        # unit: the default location of the launcher cache
        self.fake("python3.12")
        env = {"PATH": str(self.bin), "HOME": str(self.home)}
        self.assertRan(subprocess.run(["/bin/sh", str(LAUNCHER), "--version"], env=env, capture_output=True, text=True))
        self.assertTrue((self.home / ".cache/claude-methodology/launcher/interpreter").is_file())
        xdg = self.tmp / "xdg"
        env["XDG_CACHE_HOME"] = str(xdg)
        self.assertRan(subprocess.run(["/bin/sh", str(LAUNCHER), "--version"], env=env, capture_output=True, text=True))
        self.assertTrue((xdg / "claude-methodology/launcher/interpreter").is_file())

    def test_no_cache_ignores_removes_and_rewrites_the_cache_without_leaking_the_switch(self):
        # unit: MTH_NO_CACHE and the marker of a cached start
        valid, cached = self.fake("python3.12"), self.fake("python3-cached")
        self.cache.parent.mkdir(parents=True)
        self.cache.write_text(f"{cached}\n", encoding="utf-8")
        self.assertRan(self.run_mth(MTH_NO_CACHE="1"))
        self.assertEqual(self.starts("python3-cached"), [])
        self.assertEqual(self.cache.read_text(encoding="utf-8"), f"{valid}\n")
        self.assertEqual((self.logs / "python3.12.log.env").read_text().splitlines()[-1], "unset unset")
        self.assertRan(self.run_mth())  # a cached start carries the marker, and only the marker
        self.assertEqual((self.logs / "python3.12.log.env").read_text().splitlines()[-1], "1 unset")

    def test_a_stale_cache_to_an_old_interpreter_is_replaced_without_an_error(self):
        # verifies: SPEC-0029/AC-06
        # verifies: SPEC-0029/FM-02
        old = old_python()
        if not old:
            self.skipTest("no Python < 3.11 on this machine")
        valid = self.fake("python3.12")
        self.cache.parent.mkdir(parents=True)
        self.cache.write_text(f"{old}\n", encoding="utf-8")
        result = self.run_mth()
        self.assertRan(result)
        self.assertEqual(result.stderr, "")
        self.assertEqual(self.cache.read_text(encoding="utf-8"), f"{valid}\n")

    def test_a_stale_cache_is_removed_even_when_nothing_else_is_found(self):
        # verifies: SPEC-0029/AC-06
        old = old_python()
        if not old:
            self.skipTest("no Python < 3.11 on this machine")
        self.cache.parent.mkdir(parents=True)
        self.cache.write_text(f"{old}\n", encoding="utf-8")
        result = self.run_mth(launcher=self.without_absolute_candidates())
        self.assertEqual((result.returncode, result.stderr), (1, MESSAGE))
        self.assertFalse(self.cache.exists())


class EntryPointTests(unittest.TestCase):
    def test_the_marker_of_a_cached_start_is_not_handed_to_child_processes(self):
        # unit: mth.py drops MTH_CACHED_INTERPRETER once the version check has passed
        code = ("import os, runpy, sys\n"
                "os.environ['MTH_CACHED_INTERPRETER'] = '1'\n"
                "sys.argv = ['mth.py', '--version']\n"
                "try:\n    runpy.run_path(%r, run_name='__main__')\n"
                "except SystemExit:\n    pass\n"
                "print('MTH_CACHED_INTERPRETER' in os.environ)\n" % str(SCRIPTS / "mth.py"))
        out = subprocess.run([real_python(), "-I", "-c", code], capture_output=True, text=True)
        self.assertEqual(out.stdout.splitlines()[-1], "False", out.stderr)

    def test_an_old_interpreter_without_the_marker_still_fails_with_the_message(self):
        # verifies: SPEC-0029/FM-02
        old = old_python()
        if not old:
            self.skipTest("no Python < 3.11 on this machine")
        out = subprocess.run([old, str(SCRIPTS / "mth.py"), "--version"], capture_output=True, text=True,
                             env={k: v for k, v in os.environ.items() if k != "MTH_CACHED_INTERPRETER"})
        self.assertEqual((out.returncode, out.stderr), (1, "✗ claude-methodology requiere Python >= 3.11.\n"))


if __name__ == "__main__":
    unittest.main()
