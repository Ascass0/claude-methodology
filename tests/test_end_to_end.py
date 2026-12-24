"""The whole flow on a test repository: a feature, a fix, a release and a hotfix, with no shortcut.

Unlike the other end-to-end tests, plans are required and every commit goes through a real ``mth ready``.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_mth  # noqa: E402  (module import: its test classes are not collected twice)
import test_plan_gate as gate  # noqa: E402

TEXT = "<describe el cambio para quien usa el proyecto>"


class JourneyTests(unittest.TestCase):
    setUp = test_mth.EndToEndTests.setUp
    tearDown = test_mth.EndToEndTests.tearDown
    git = test_mth.EndToEndTests.git
    run_mth = test_mth.EndToEndTests.mth
    mark_verified = test_mth.EndToEndTests.mark_verified
    report = test_mth.EndToEndTests.report

    def mth(self, *args, ok=True):
        return self.run_mth(*args, ok=ok, verify=False)

    @property
    def plans(self) -> Path:
        return self.work / ".work" / "plans"

    def branch(self) -> str:
        return self.git("branch", "--show-current")

    def plan(self, pattern: str) -> Path:
        path = next(self.plans.glob(pattern))
        gate.fill(path)
        return path

    def fragment(self, name: str, text: str, refs: str = "") -> None:
        path = self.work / "changes" / name
        content = path.read_text().replace(TEXT, text)
        if refs:
            content = content.replace("refs: \n", f"refs: {refs}\n").replace("refs:\n", f"refs: {refs}\n")
        path.write_text(content)

    def verified_commit(self, name: str, kind: str, reviewed: bool = True) -> None:
        """Develop, review, verify and only then commit."""
        (self.work / name).write_text("x\n")
        self.git("add", "-A")
        commit = ("commit", "--type", kind, "--summary", f"add {name}", "--body", "A file.", "--refs", "SPEC-0001" if kind in ("feat", "fix") else "n/a")
        self.assertIn("no se ha verificado", self.mth(*commit, ok=False))
        if reviewed:
            self.mth("review", "record", "verificador", "--report", self.report(), "--summary", "Sin hallazgos.")
        self.mth("ready")
        self.mth(*commit)

    def integrate(self, title: str, into: str) -> None:
        self.mth("integrate", "--title", title, "--summary", "S.")
        self.assertEqual(self.branch(), into)

    def test_a_feature_a_fix_a_release_and_a_hotfix(self):
        # verifies: SPEC-0039/AC-07
        self.mth("init")
        cfg = self.work / ".claude/methodology.toml"
        cfg.write_text(cfg.read_text().replace('test = ""', 'test = "true"'))
        self.git("add", "-A")
        self.mth("ready")
        self.mth("commit", "--type", "chore", "--summary", "set test command", "--body", "Enable tests.")
        self.integrate("chore(methodology): adopt claude-methodology", "development")

        # Feature: one agreed general plan, documentation first, then code, each child with its own plan.
        self.mth("plan", "new", "demo")
        general = next(self.plans.glob("PLAN-*-demo.md"))
        general.write_text(gate.GENERAL, encoding="utf-8")
        self.mth("plan", "agree", "PLAN-0001")
        self.mth("branch", "feat", "x", "--plan", "PLAN-0001")
        for kind, slug, name in (("docs", "guide", "docs/guide.md"), ("feat", "code", "code.txt")):
            self.mth("plan", "child", "PLAN-0001", f"{kind}-{slug}")
            self.plan(f"PLAN-0001-demo/*-{kind}-{slug}.md")
            self.mth("branch", kind, slug, "--child")
            if kind == "docs":
                self.fragment("feat-x.md", "Guía y código de x.")
                self.mth("doc", "spec", "--title", "Feature x")  # linked to the feature's fragment
                # regression: a spec created in a child branch was not linked to the fragment
                self.assertIn("refs: SPEC-0001", (self.work / "changes/feat-x.md").read_text())
            self.verified_commit(name, kind)
            self.integrate(f"{kind}(x): add {slug}", "feat/x")
        general.write_text(general.read_text() + "\nCumplido: `O-01` — guía\nCumplido: `O-02` — código\n")
        self.mth("review", "record", "verificador", "--report", self.report(), "--summary", "Sin hallazgos.")
        self.mth("ready")  # the whole feature is verified once more on the parent
        self.integrate("feat(x): add x", "development")

        # A small fix: one branch, its own plan, no approval asked.
        self.mth("plan", "new", "bug", "--single")
        self.plan("PLAN-*-bug.md")
        self.mth("branch", "fix", "bug", "--plan", "PLAN-0002")
        self.fragment("fix-bug.md", "Corregido el fallo.", refs="SPEC-0001")
        self.verified_commit("bug.txt", "fix")
        self.integrate("fix: correct the bug", "development")

        self.mth("release")
        self.git("fetch", "-q", "--tags")
        self.assertIn("v0.1.0", self.git("tag", "--list"))
        self.git("merge-base", "--is-ancestor", "v0.1.0", "origin/development")

        # Hotfix: the only other way into main, with an agreed plan.
        self.mth("plan", "new", "leak", "--single")
        self.plan("PLAN-*-leak.md")
        self.mth("plan", "agree", "PLAN-0003")
        self.mth("branch", "hotfix", "leak", "--plan", "PLAN-0003")
        self.fragment("hotfix-leak.md", "Fuga corregida.", refs="SPEC-0001")
        self.verified_commit("leak.txt", "fix")
        self.mth("hotfix", "finish")

        self.git("fetch", "-q", "--tags")
        self.assertIn("v0.1.1", self.git("tag", "--list"))
        self.git("merge-base", "--is-ancestor", "v0.1.1", "origin/development")
        requests = json.loads((self.tmp / "gh.json").read_text())["prs"]
        self.assertEqual([p["base"] for p in requests], ["main", "main"])  # the release and the hotfix
        self.assertEqual(self.git("ls-remote", "--heads", "origin", "feat/*", "fix/*"), "")


if __name__ == "__main__":
    unittest.main()
