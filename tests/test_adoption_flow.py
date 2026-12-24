"""SPEC-0039 (adoption) and SPEC-0041: what adopting and updating a repository leaves behind."""
import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_mth  # noqa: F401  (puts the plugin scripts on sys.path)

from mthlib import forge, guard, secretci, setup, update
from mthlib.config import DEFAULTS, Config, _merge
from mthlib.errors import MthError
from mthlib.gh import GitHub
from mthlib.glab import GitLab


class TempCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)

    def config(self, **data) -> Config:
        return Config(root=self.root, data=_merge(DEFAULTS, data))


class CiTemplateTests(TempCase):
    def test_the_generated_ci_runs_on_the_configured_integration_branch(self):
        # verifies: SPEC-0039/AC-08
        self.assertIn("branches: [main, dev]", secretci.render("b.json", forge.GITHUB, "dev"))
        self.assertIn('$CI_COMMIT_BRANCH == "dev"', secretci.render("b.json", forge.GITLAB, "dev"))
        self.assertEqual(secretci.install(self.root, "b.json", forge.GITHUB, "dev"), "absent")
        self.assertEqual(secretci.state(self.root, "b.json", forge.GITHUB, "development"), "stale")

    def test_an_unsafe_branch_name_never_reaches_the_workflow(self):
        # verifies: SPEC-0039/AC-08
        for name in ('dev"; rm -rf /', "dev]\nx: y", "$(id)"):
            with self.subTest(name=name), self.assertRaises(MthError):
                secretci.render("b.json", forge.GITLAB, name)


class FakeHub:
    """The GitHub client with canned API answers; records every write."""

    def __init__(self, included=(), rules=(), classic=None):
        self.client, self.writes = GitHub(Path("."), "o/r"), []
        self.failure = "gh: Not Found (HTTP 404)"
        self.answers = {"rulesets": [{"id": 7, "name": "claude-methodology"}] if included else [],
                        "rulesets/7": {"conditions": {"ref_name": {"include": list(included)}}},
                        "rules": list(rules), "protection": classic}

    def api(self, method, path, payload=None, check=True, timeout=None):
        if method != "GET":
            self.writes.append((method, path, payload))
            return mock.Mock(returncode=0, stdout="{}")
        if "/rules/branches/" in path:
            body = self.answers["rules"]
        elif path.endswith("/protection"):
            body = self.answers["protection"]
        elif path.endswith("/rulesets/7"):
            body = self.answers["rulesets/7"]
        elif path.endswith("/rulesets"):
            body = self.answers["rulesets"]
        else:
            body = {"full_name": "o/r"}
        return mock.Mock(returncode=0 if body is not None else 1, stdout=json.dumps(body),
                         stderr="" if body is not None else self.failure)

    def protected_refs(self, **kwargs) -> list[str]:
        with mock.patch.object(GitHub, "api", side_effect=self.api), mock.patch.object(GitHub, "ensure_ready"), \
                mock.patch.object(setup, "Git"), mock.patch.object(setup, "say"), mock.patch.object(setup, "warn"):
            setup.configure_github(Path("."), "main", "dev", **kwargs)
        ruleset = next(p for m, path, p in self.writes if "rulesets" in path)
        return ruleset["conditions"]["ref_name"]["include"]


class ProtectionTests(unittest.TestCase):
    BOTH = ("refs/heads/main", "refs/heads/dev")

    def test_adoption_protects_only_main(self):
        # verifies: SPEC-0039/AC-10
        self.assertEqual(FakeHub().protected_refs(), ["refs/heads/main"])

    def test_an_unreadable_ruleset_is_never_rewritten(self):
        # verifies: SPEC-0039/AC-09
        for unreadable in ("rulesets", "rulesets/7"):
            hub = FakeHub(self.BOTH)
            hub.answers[unreadable] = None
            with self.subTest(unreadable=unreadable), mock.patch.object(GitHub, "api", side_effect=hub.api), \
                    mock.patch.object(GitHub, "ensure_ready"), mock.patch.object(setup, "Git"), \
                    mock.patch.object(setup, "say"), mock.patch.object(setup, "warn"):
                setup.configure_github(Path("."), "main", "dev", unprotect=False)
                self.assertFalse([w for w in hub.writes if "rulesets" in w[1]])

    def test_removing_the_protection_keeps_what_else_is_protected(self):
        # verifies: SPEC-0039/AC-09
        refs = (*self.BOTH, "refs/heads/release")
        self.assertEqual(FakeHub(refs).protected_refs(), list(refs))
        self.assertEqual(FakeHub(refs).protected_refs(unprotect=True), ["refs/heads/main", "refs/heads/release"])

    def test_removing_it_keeps_the_rules_the_person_added(self):
        # verifies: SPEC-0039/AC-09
        hub = FakeHub(self.BOTH)
        extra = {"type": "required_status_checks", "parameters": {}}
        hub.answers["rulesets/7"]["rules"] = [extra]
        hub.protected_refs(unprotect=True)
        rules = [r["type"] for r in hub.writes[-1][2]["rules"]]
        self.assertEqual(rules, ["required_status_checks", "deletion", "non_fast_forward", "pull_request"])

    def test_a_disabled_ruleset_is_enforced_again(self):
        # verifies: SPEC-0039/AC-10
        hub = FakeHub(self.BOTH)
        hub.answers["rulesets/7"]["enforcement"] = "disabled"
        hub.protected_refs()
        self.assertEqual(hub.writes[-1][2]["enforcement"], "active")

    def test_a_removal_that_cannot_be_done_fails(self):
        # verifies: SPEC-0039/FM-14
        hub = FakeHub(self.BOTH)
        hub.answers["rulesets"] = None
        with self.assertRaisesRegex(MthError, "sigue protegida"):
            hub.protected_refs(unprotect=True)

    def test_an_unreadable_classic_protection_does_not_break_detection(self):
        # verifies: SPEC-0039/FM-12
        hub = FakeHub(rules=[{"type": "pull_request", "ruleset_id": 9}])
        hub.answers["rulesets"] = None
        with mock.patch.object(GitHub, "api", side_effect=hub.api), mock.patch("mthlib.gh.warn"):
            self.assertEqual(hub.client.protection("dev"), "other")
            hub.failure = "HTTP 502: Bad Gateway"
            self.assertEqual(hub.client.protection("dev"), "other")
            hub.answers["rules"] = []  # without a ruleset rule, a failed read is not "unprotected"
            with self.assertRaises(MthError):
                hub.client.protection("dev")
            hub.failure = "gh: Not Found (HTTP 404)"
            hub.answers["rules"] = None
            with self.assertRaises(MthError):
                hub.client.protection("dev")

    def test_gitlab_reports_a_protected_branch_it_did_not_create(self):
        # verifies: SPEC-0039/FM-13
        client = GitLab(Path("."), "https://gitlab.com/o/r.git")
        missing = mock.Mock(returncode=1, stderr="HTTP 404: 404 Branch Not Found", stdout="")
        for answer, expected in ((mock.Mock(returncode=0), "other"), (missing, None)):
            with self.subTest(expected=expected), mock.patch.object(client, "_api", side_effect=[answer]):
                self.assertEqual(client.protection("dev"), expected)

    def test_who_protects_the_branch(self):
        # verifies: SPEC-0039/FM-13
        ours = [{"type": "pull_request", "ruleset_id": 7}]
        theirs = [{"type": "pull_request", "ruleset_id": 9}]
        cases = ((FakeHub(self.BOTH, ours), "mth"), (FakeHub(self.BOTH, theirs), "other"),
                 (FakeHub(self.BOTH, classic={"required_pull_request_reviews": {"x": 1}}), "other"),
                 (FakeHub(self.BOTH), None))
        for hub, expected in cases:
            with self.subTest(expected=expected), mock.patch.object(GitHub, "api", side_effect=hub.api):
                self.assertEqual(hub.client.protection("dev"), expected)

    def test_removing_it_always_asks_the_person(self):
        # verifies: SPEC-0039/AC-15
        command = "$MTH github --unprotect-development"
        for disguised in ('mth github --unprotect-"development"', "mth github --unprotect-dev\\elopment", f"{command}>log", f"{command} 2>&1", f"bash -c '{command}'"):
            self.assertIsNotNone(guard.confirmation(disguised, "full"), disguised)
            self.assertFalse(guard.decidable_without_config(disguised), disguised)
        for autonomy in ("full", "until-pr", "supervised"):
            self.assertIn("protección", guard.confirmation(command, autonomy))
        self.assertIsNone(guard.confirmation("$MTH github", "full"))
        self.assertFalse(guard.decidable_without_config(command))


class UpdateGapTests(TempCase):
    def repo(self, hub=None, sha="abc", **config):
        git = SimpleNamespace(root=self.root, remote_url=lambda: "https://github.com/o/r.git",
                              github_repo=lambda: "o/r", remote_has=lambda b: True, sha=lambda ref: sha,
                              remote_ref=lambda b: f"origin/{b}")
        return update.Repo(git, self.config(**config))

    def with_hub(self, hub, call):
        with mock.patch.object(forge, "open_client", return_value=hub):
            return call()

    def test_an_earlier_flow_model_is_reported(self):
        # verifies: SPEC-0039/AC-14
        self.assertIn("integración", update._flow(self.repo()))
        self.assertNotIn("a mano", update._flow(self.repo()))
        self.assertIn("a mano", update._flow(self.repo(forge="none")))
        self.assertIsNone(update._flow(self.repo(flow_model=2)))

    def test_protection_is_reported_with_how_to_remove_it(self):
        # verifies: SPEC-0039/AC-09
        # verifies: SPEC-0039/FM-05
        hub = SimpleNamespace(ensure_ready=lambda: None, protection=lambda b: "mth")
        evidence = self.with_hub(hub, lambda: update._protection(self.repo()))
        self.assertIn("--unprotect-development", evidence)
        self.assertIn("no podrá subirla", evidence)
        hub.protection = lambda b: "other"
        self.assertIn("a mano", self.with_hub(hub, lambda: update._protection(self.repo())))

    def test_a_protection_that_cannot_be_asked_is_not_reported(self):
        # verifies: SPEC-0039/FM-12
        def refuse(branch):
            raise MthError("sin sesión")

        hub = SimpleNamespace(protection=refuse)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertIsNone(self.with_hub(hub, lambda: update._protection(self.repo())))
        self.assertIn("sin sesión", err.getvalue())
        self.assertIsNone(update._protection(self.repo(forge="none")))

    def test_a_ci_that_does_not_run_on_push_is_reported_only_when_required(self):
        # verifies: SPEC-0039/AC-16
        hub = SimpleNamespace(ensure_ready=lambda: None, ci_state=lambda sha: "none")
        self.assertIn("no se ejecuta en push", self.with_hub(hub, lambda: update._ci_push(self.repo())))
        self.assertIsNone(self.with_hub(hub, lambda: update._ci_push(self.repo(ci={"required": False}))))
        hub.ci_state = lambda sha: "green"
        self.assertIsNone(self.with_hub(hub, lambda: update._ci_push(self.repo())))


class AutocompactTests(TempCase):
    def settings(self) -> dict:
        return json.loads((self.root / ".claude/settings.json").read_text())

    def write(self, text: str) -> None:
        (self.root / ".claude").mkdir(exist_ok=True)
        (self.root / ".claude/settings.json").write_text(text)

    def test_it_is_declared_without_touching_the_rest(self):
        # verifies: SPEC-0041/AC-01
        # verifies: SPEC-0041/AC-02
        self.write('{"env": {"A": "1"}, "enabledPlugins": {"x": true}}')
        self.assertTrue(setup.autocompact_missing(self.root))
        with mock.patch.object(setup, "say"):
            setup.set_autocompact(self.root)
        self.assertEqual(self.settings(), {"env": {"A": "1", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "40"},
                                           "enabledPlugins": {"x": True}})
        self.assertFalse(setup.autocompact_missing(self.root))

    def test_a_declared_value_is_the_persons_choice(self):
        # verifies: SPEC-0041/AC-03
        self.write('{"env": {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "70"}}')
        setup.set_autocompact(self.root)
        self.assertEqual(self.settings()["env"]["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"], "70")

    def test_an_unusable_settings_file_is_left_alone(self):
        # verifies: SPEC-0041/AC-04
        # verifies: SPEC-0041/FM-01
        for text in ("not json", '{"env": []}', "[]"):
            with self.subTest(text=text):
                self.write(text)
                with self.assertRaises(MthError):
                    setup.set_autocompact(self.root)
                self.assertEqual((self.root / ".claude/settings.json").read_text(), text)


class AdoptionTests(test_mth.EndToEndTests):
    """``mth init`` and ``mth update`` for real, against the fake forge."""

    test_full_flow = test_fork_mode = test_parent_blocked_by_open_child = None

    def settings(self, ref: str = "") -> dict:
        path = ".claude/settings.json"
        return json.loads(self.git("show", f"{ref}:{path}") if ref else (self.work / path).read_text())

    def test_adopting_declares_the_autocompaction_and_the_current_flow(self):
        # verifies: SPEC-0041/AC-01
        self.mth("init")
        self.assertEqual(self.settings()["env"]["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"], "40")
        self.assertIn("flow_model = 2", (self.work / ".claude/methodology.toml").read_text())
        self.assertNotIn("flujo:", self.mth("update", "--plan"))

    def test_the_ci_of_a_repository_with_dev_runs_on_dev(self):
        # verifies: SPEC-0039/AC-08
        template = (setup.TEMPLATES / "methodology.toml").read_text(encoding="utf-8")
        config = self.tmp / "methodology.toml"
        config.write_text(template.replace('development = "development"', 'development = "dev"')
                          .replace('ci = ""', 'ci = "on"'))
        self.mth("init", "--config", str(config))
        self.assertIn("branches: [main, dev]", (self.work / ".github/workflows/secrets.yml").read_text())

    def test_an_adopted_repository_is_brought_to_the_current_flow(self):
        # verifies: SPEC-0039/AC-09
        # verifies: SPEC-0039/AC-14
        # verifies: SPEC-0039/AC-16
        # verifies: SPEC-0041/AC-02
        self.mth("init")
        cfg = self.work / ".claude/methodology.toml"
        cfg.write_text(cfg.read_text().replace("flow_model = 2\n", "").replace("required = false", "required = true"))
        (self.work / ".claude/settings.json").write_text('{"env": {"A": "1"}}\n')
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "an earlier adoption")
        self.git("push", "-q", "origin", "HEAD:development")
        self.git("checkout", "-q", "-B", "development")
        self.git("branch", "-q", "-D", "chore/adopt-methodology")
        state = self.tmp / "ruleset.json"
        state.write_text('["refs/heads/main", "refs/heads/development"]')
        self.env.update({"FAKE_GH_RULESET": str(state), "FAKE_GH_BRANCH_CI": "none"})
        both = json.loads(state.read_text())

        plan = self.mth("update", "--plan")
        for gap in ("flujo:", "proteccion-development:", "ci-push:", "autocompactado:"):
            self.assertIn(gap, plan)
        self.assertIn("no se ejecuta en push", self.mth("doctor"))
        self.mth("update")
        updated = self.settings("origin/chore/update-methodology")
        self.assertEqual(updated["env"], {"A": "1", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "40"})
        self.assertEqual(json.loads(state.read_text()), both)  # updating never touches the forge
        self.mth("github")
        self.assertEqual(json.loads(state.read_text()), both)
        self.mth("github", "--unprotect", ok=False)  # no abbreviation slips past the guard
        self.assertEqual(json.loads(state.read_text()), both)
        self.mth("github", "--unprotect-development")
        self.assertEqual(json.loads(state.read_text()), ["refs/heads/main"])


if __name__ == "__main__":
    unittest.main()
