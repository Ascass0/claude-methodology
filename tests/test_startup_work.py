"""The work done at start-up: configuration loads, repeated git calls and what ``agents list`` prints (SPEC-0029)."""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

import catalog_support as support  # noqa: F401  (puts the scripts on sys.path)

from mthlib import catalog, cli, git as git_module, session  # noqa: E402
from mthlib.config import load  # noqa: E402

CATALOG = catalog.CATALOG_DIR
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


class StartupTestCase(unittest.TestCase):
    config_text = support.template_with_agents()

    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True, env={**os.environ, **GIT_ENV})
        config = self.root / ".claude" / "methodology.toml"
        config.parent.mkdir(parents=True)
        config.write_text(self.config_text, encoding="utf-8")

    def count_loads(self, fn) -> int:
        """How many times ``fn`` loads the configuration through the session module."""
        calls = []

        def counting(*args, **kwargs):
            calls.append(args)
            return load(*args, **kwargs)

        with mock.patch.object(session, "load", counting), contextlib.redirect_stderr(io.StringIO()):
            fn()
        return len(calls)

    def git_calls(self, fn) -> list[tuple[str, ...]]:
        """Every git command ``fn`` runs through the git wrapper."""
        calls: list[tuple[str, ...]] = []
        real = git_module.run

        def recording(args, *a, **kwargs):
            calls.append(tuple(args))
            return real(args, *a, **kwargs)

        with mock.patch.object(git_module, "run", recording), contextlib.redirect_stderr(io.StringIO()):
            fn()
        return calls


class ConfigurationLoadTests(StartupTestCase):
    def test_the_session_hook_loads_the_configuration_once(self):
        # verifies: SPEC-0029/AC-09
        self.assertEqual(self.count_loads(lambda: session.context(self.root, "mth")), 1)

    def test_status_loads_the_configuration_once(self):
        # verifies: SPEC-0029/AC-09
        self.assertEqual(self.count_loads(lambda: session._state(self.root)), 1)

    def test_the_session_hook_loads_an_invalid_configuration_once_and_still_reports_it(self):
        # verifies: SPEC-0029/AC-09
        (self.root / ".claude" / "methodology.toml").write_text("this is = not [valid\n", encoding="utf-8")
        out: list[str] = []
        self.assertEqual(self.count_loads(lambda: out.append(session.context(self.root, "mth"))), 1)
        self.assertIn("Estado:", out[0])
        self.assertIn("supervisado", out[0])  # fail-safe: the strictest autonomy, as before


class RepeatedGitCallTests(StartupTestCase):
    def assert_no_repeats(self, calls: list[tuple[str, ...]]) -> None:
        self.assertGreater(len(calls), 0)
        repeated = [" ".join(call) for call, times in Counter(calls).items() if times > 1]
        self.assertEqual(repeated, [])

    def test_the_session_hook_never_runs_the_same_git_command_twice(self):
        # verifies: SPEC-0029/AC-10
        self.assert_no_repeats(self.git_calls(lambda: session.context(self.root, "mth")))

    def test_status_never_runs_the_same_git_command_twice(self):
        # verifies: SPEC-0029/AC-10
        self.assert_no_repeats(self.git_calls(lambda: session._state(self.root)))

    def test_an_unadopted_repository_costs_one_git_command(self):
        # verifies: SPEC-0029/AC-10
        (self.root / ".claude" / "methodology.toml").unlink()
        self.assertEqual(len(self.git_calls(lambda: session.context(self.root, "mth"))), 1)


class AgentsListTests(StartupTestCase):
    def listing(self) -> str:
        cwd = os.getcwd()
        os.chdir(self.root)
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(["agents", "list"]), 0)
        finally:
            os.chdir(cwd)
        return out.getvalue()

    def test_the_listing_shows_each_agent_without_its_description(self):
        # verifies: SPEC-0029/AC-17
        text = self.listing()
        names = [name for spec in catalog.profiles(CATALOG).values() for name in spec["agents"]]
        self.assertGreater(len(names), 0)
        for name in names:
            with self.subTest(agent=name):
                meta = catalog.load_meta(CATALOG, name)
                self.assertIn(f"{name} v{meta['version']} · {meta['kind']} · modelo sugerido: {meta['model_hint']} → ", text)
                self.assertNotIn(meta["summary"], text)


if __name__ == "__main__":
    unittest.main()
