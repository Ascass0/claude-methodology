"""The rejections of rules that a tool enforces say how to fix what they reject (ADR-0029, decision 4)."""
from __future__ import annotations

import io
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_mth  # noqa: E402
from mthlib import branches, changelog, commitcheck, commits, flow, guard, releaseplan, testlabels, trace  # noqa: E402
from mthlib.config import parse  # noqa: E402
from mthlib.errors import MthError  # noqa: E402
from mthlib.ids import IdRegistry  # noqa: E402

PROTECTED = {"main", "development"}
PY = r"^\s*(?:async\s+)?def\s+test\w*\s*\("
SPEC_PATTERN = r"SPEC-\d{4}"


def blocked(command: str, current: str = "feat/x") -> str:
    return guard.violation(command, PROTECTED, current) or ""


class GuardHintTests(unittest.TestCase):
    def test_a_rejected_git_command_says_what_to_do_instead(self):
        # unit: guard.violation
        cases = [
            ("git commit -n -m x", "mth commit"),
            ("git commit --no-verify -m x", "corrige lo que informa el hook"),
            ("git push --force origin feat/x", "mth sync"),
            ("git add -f .work/notes/a.md", "quita -f"),
            ("git tag -d v1.0.0", "mth release"),
        ]
        for command, hint in cases:
            with self.subTest(command=command):
                self.assertIn(hint, blocked(command))

    def test_reset_hard_on_a_protected_branch_points_to_a_branch_and_to_revert(self):
        # unit: guard.violation
        reason = blocked("git reset --hard HEAD~1", current="development")
        self.assertIn("mth branch", reason)
        self.assertIn("revert", reason)


class CommitMessageHintTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        test_mth._write(self.tmp / "specs/features/SPEC-0001-x.md", "# SPEC-0001 · X\n")
        self.cfg = test_mth._cfg(self.tmp)
        self.registry = IdRegistry(self.cfg, ["specs/features/SPEC-0001-x.md"])
        self.addCleanup(shutil.rmtree, self.tmp)

    def errors(self, message: str) -> str:
        return "\n".join(commits.validate(message, self.cfg, self.registry))

    def test_a_rewriting_commit_says_to_make_a_new_one(self):
        # unit: commits.validate
        self.assertIn("mth commit", self.errors("fixup! feat(core): add x\n"))

    def test_missing_required_refs_show_the_form_and_the_exit(self):
        # unit: commits.validate
        found = self.errors("feat(core): add x\n\nWhy.\n\nRefs: n/a\n")
        self.assertIn("Refs: SPEC-NNNN", found)
        self.assertIn("chore, docs o test", found)

    def test_a_malformed_or_undefined_reference_says_which_forms_exist(self):
        # unit: commits.validate
        self.assertIn("usa SPEC-NNNN, ADR-NNNN, #N", self.errors("chore: x\n\nWhy.\n\nRefs: lo-que-sea\n"))
        undefined = "SPEC-" + "0042"  # built at runtime: the literal would be a dangling reference of this file
        self.assertIn("mth doc", self.errors(f"chore: x\n\nWhy.\n\nRefs: {undefined}\n"))

    def test_the_commit_msg_hook_points_to_mth_commit_once(self):
        # unit: commitcheck.check_file
        message = self.tmp / "msg"
        message.write_text("malo\n", encoding="utf-8")
        err = io.StringIO()
        with mock.patch.object(commitcheck.Git, "discover", return_value=SimpleNamespace(root=self.tmp, files=lambda: [])), \
                mock.patch.object(commitcheck, "load", return_value=self.cfg), redirect_stderr(err):
            self.assertNotEqual(commitcheck.check_file(str(message)), 0)
        self.assertEqual(err.getvalue().count("mth commit"), 1)


class TestLabelHintTests(unittest.TestCase):
    def test_an_unlabelled_or_malformed_test_shows_the_valid_forms(self):
        # unit: testlabels.file_problems
        for body in ("def test_a():\n    pass\n", "def test_a():\n    # verifies: pendiente\n    pass\n"):
            with self.subTest(body=body):
                found = testlabels.file_problems(body, PY, SPEC_PATTERN)
                self.assertEqual(len(found), 1)
                self.assertIn("`verifies: SPEC-NNNN/AC-NN`, `regression: <ref>` o `unit: <símbolo>`", found[0].message)

    def test_a_test_file_without_labels_shows_the_valid_forms(self):
        # unit: testlabels.file_problems
        found = testlabels.file_problems("print(1)\n", None, SPEC_PATTERN)
        self.assertIn("`unit: <símbolo>`", found[0].message)


class DocumentHintTests(unittest.TestCase):
    def findings(self, files: dict[str, str]) -> str:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        for rel, text in files.items():
            test_mth._write(root / rel, text)
        names = [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()]
        return "\n".join(str(f) for f in trace.check(test_mth._cfg(root), names))

    def test_broken_links_say_how_to_fix_them(self):
        # unit: trace.Tracer
        found = self.findings({"docs/a.md": "# A\n\n[x](nada.md) [y](../../fuera.md) [z](a.md#no-existe)\n"})
        self.assertIn("enlace roto: nada.md (corrige la ruta relativa)", found)
        self.assertIn("apuntan dentro del repo", found)
        self.assertIn("ancla inexistente: a.md#no-existe (corrige el título", found)

    def test_a_failure_mode_row_without_id_says_where_the_id_goes(self):
        # unit: compact.failure_modes
        spec = ("# SPEC-0001 · A\n- Estado: aprobada\n- Formato: compacto\n## Modos de fallo\n"
                "| ID | Causa | Respuesta | Cubierto por |\n|---|---|---|---|\n| libre | x | y | AC-01 |\n"
                "## Criterios de aceptación\n- **AC-01**: CUANDO pasa algo, el sistema DEBE responder.\n")
        self.assertIn("pon el ID FM-NN en la primera columna", self.findings({"specs/features/SPEC-0001-a.md": spec}))


class FlowHintTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.cfg = test_mth._cfg(self.tmp)

    def git(self, **overrides):
        base = dict(require_clean=lambda: None, fetch=lambda: None, current_branch=lambda: "feat/x",
                    remote_branches=lambda: [], checkout_synced=lambda branch: None)
        return SimpleNamespace(**{**base, **overrides})

    def test_a_branch_outside_the_model_says_to_create_it_with_mth_branch(self):
        # unit: branches.parse
        with self.assertRaises(MthError) as caught:
            branches.parse("libre", self.cfg)
        self.assertIn("mth branch", caught.exception.hint)

    def test_an_unknown_branch_kind_says_how_to_create_one(self):
        # unit: flow.start
        ctx = SimpleNamespace(git=self.git(), cfg=self.cfg)
        with self.assertRaises(MthError) as top:
            flow.start(ctx, "zzz", "x", False, None)
        self.assertIn("mth branch <tipo> <slug>", top.exception.hint)
        with self.assertRaises(MthError) as child:
            flow.start(ctx, "zzz", "x", True, None)
        self.assertIn("--child", child.exception.hint)

    def test_failing_tests_name_the_command_to_read_and_repeat(self):
        # unit: flow._gate_tests
        cfg = SimpleNamespace(test_command="false")
        with self.assertRaises(MthError) as caught:
            flow._gate_tests(SimpleNamespace(cfg=cfg, root=self.tmp))
        self.assertIn("`false`", caught.exception.hint)
        self.assertIn("repite", caught.exception.hint)

    def test_a_feature_without_spec_says_to_add_it_to_the_fragment_refs(self):
        # unit: flow._fragment
        info = branches.parse("feat/x", self.cfg)
        fragment = changelog.Fragment(path=Path("feat-x.md"), bump="minor", refs=[], sections={"Añadido": ["x"]})
        ctx = SimpleNamespace(cfg=self.cfg, path=lambda name: self.tmp / name, registry=lambda: IdRegistry(self.cfg, []),
                              git=SimpleNamespace(latest_version=lambda prefix: None))
        with mock.patch.object(flow.changelog, "parse", return_value=fragment), \
                mock.patch.object(flow.changelog, "validate", return_value=[]), \
                mock.patch.object(flow.changelog, "bump_errors", return_value=[]):
            with self.assertRaises(MthError) as caught:
                flow._fragment(ctx, info)
        self.assertIn("añade su ID a `refs:` del fragmento", caught.exception.message)

    def test_release_rejections_say_what_to_do(self):
        # unit: flow.release
        two = SimpleNamespace(cfg=self.cfg, git=self.git(remote_branches=lambda: ["release/v1.0.0", "release/v1.1.0"]))
        with self.assertRaises(MthError) as several:
            flow.release(two)
        self.assertIn("mth release", several.exception.hint)
        none = SimpleNamespace(cfg=self.cfg, git=self.git(), path=lambda name: self.tmp / name, ready_forge=lambda: None)
        with mock.patch.object(flow, "_decide_release", return_value=SimpleNamespace(decision=releaseplan.SKIP)):
            with self.assertRaises(MthError) as nothing:
                flow.release(none)
        self.assertIn("mth integrate", nothing.exception.hint)


if __name__ == "__main__":
    unittest.main()
