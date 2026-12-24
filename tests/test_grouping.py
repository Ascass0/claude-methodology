"""Commit grouping aids and warnings (SPEC-0035, ADR-0036): objective signals, deterministic output, never blocking."""
from __future__ import annotations

import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_mth  # noqa: E402
from mthlib import grouping, groupingio  # noqa: E402
from mthlib.config import parse  # noqa: E402
from mthlib.git import Git  # noqa: E402
from mthlib.grouping import FileChange  # noqa: E402

CFG = parse(Path("."), 'version = 1\n[commands]\ntest = ""\n')
GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def fc(path: str, added: int = 5, removed: int = 0) -> FileChange:
    return FileChange(path, added, removed)


class ClassificationTests(unittest.TestCase):
    def test_each_path_gets_the_first_category_that_fits(self):
        # verifies: SPEC-0035/AC-02
        cases = {
            "specs/features/SPEC-0001-x.md": "spec/ADR", "specs/adr/process/ADR-0001-x.md": "spec/ADR",
            "tests/test_x.py": "tests", "pkg/x.test.ts": "tests", "changes/feat-x.md": "changelog",
            "CHANGELOG.md": "changelog", "plugins/m/catalog/agent/meta.toml": "catálogo", ".claude/agents/a.md": "catálogo",
            "plugins/m/templates/x.md": "catálogo", "plugins/m/tools/manifest.toml": "herramientas", ".github/workflows/x.yml": "herramientas",
            ".gitlab-ci.yml": "herramientas", "Makefile": "herramientas", "docs/guia.md": "docs", "README.md": "docs",
            "plugins/m/PRINCIPLES.md": "docs", "plugins/m/scripts/mthlib/x.py": "código", "src/main.go": "código",
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertEqual(grouping.categorize(path, CFG), expected)

    def test_a_test_inside_a_spec_folder_is_still_a_spec_and_a_catalog_markdown_is_not_docs(self):
        # verifies: SPEC-0035/AC-02
        self.assertEqual(grouping.categorize("specs/features/test_notes.md", CFG), "spec/ADR")
        self.assertEqual(grouping.categorize("plugins/m/catalog/a/README.md", CFG), "catálogo")


class NumstatTests(unittest.TestCase):
    def test_renames_and_binaries(self):
        # verifies: SPEC-0035/FM-02
        # verifies: SPEC-0035/FM-03
        raw = "3\t1\ta.py\0-\t-\timg.png\0" + "0\t0\t\0old.py\0new.py\0" + "7\t0\tz.py\0"
        self.assertEqual(groupingio.parse_numstat(raw), [FileChange("a.py", 3, 1), FileChange("img.png", binary=True),
                                                       FileChange("new.py"), FileChange("z.py", 7, 0)])


class ProposalTests(unittest.TestCase):
    CHANGES = [fc("plugins/m/scripts/mthlib/x.py", 40, 10), fc("tests/test_x.py", 20), fc("docs/x.md", 4),
               fc("changes/feat-x.md", 3), fc("specs/features/SPEC-0001-x.md", 50), fc("plugins/m/catalog/a/guard.toml", 2),
               fc("plugins/m/tools/t.py", 8)]

    def names(self, proposal):
        return [g.name for g in proposal.groups]

    def test_groups_and_companions(self):
        # verifies: SPEC-0035/AC-03
        proposal = grouping.propose(self.CHANGES, CFG, {})
        self.assertEqual(self.names(proposal), ["spec/ADR", "catálogo", "herramientas", "código"])
        code = next(g for g in proposal.groups if g.name == "código")
        self.assertEqual([f.path for f in code.files], ["changes/feat-x.md", "docs/x.md", "plugins/m/scripts/mthlib/x.py", "tests/test_x.py"])
        self.assertIn("Commits sugeridos: 4", grouping.render(proposal))

    def test_companions_follow_the_first_implementation_group_that_exists(self):
        # verifies: SPEC-0035/AC-03
        only_catalog = [fc("plugins/m/catalog/a/meta.toml"), fc("tests/test_c.py"), fc("docs/c.md")]
        proposal = grouping.propose(only_catalog, CFG, {})
        self.assertEqual(self.names(proposal), ["catálogo"])
        self.assertEqual(len(proposal.groups[0].files), 3)

    def test_without_implementation_companions_form_their_own_groups(self):
        # verifies: SPEC-0035/AC-03
        proposal = grouping.propose([fc("docs/a.md"), fc("tests/test_a.py"), fc("changes/fix-a.md")], CFG, {})
        self.assertEqual(self.names(proposal), ["tests", "docs", "changelog"])
        self.assertEqual(self.names(grouping.propose([fc("docs/a.md")], CFG, {})), ["docs"])

    def test_tests_are_linked_to_their_module_and_spec_without_changing_groups(self):
        # verifies: SPEC-0035/AC-04
        changes = [fc("src/mthlib/grouping.py"), fc("tests/test_grouping.py"), fc("src/other.py"), fc("tests/test_nothing.py"),
                   fc("web/app.ts"), fc("web/app.test.ts")]
        label = "# verifies" + ": "  # built, so the trace of this repository does not read the fixture as a real label
        texts = {"tests/test_grouping.py": f"{label}SPEC-0035/AC-04\n{label}spec-0035/AC-01\n{label}SPEC-0009/FM-02\n"}
        proposal = grouping.propose(changes, CFG, texts)
        self.assertEqual(proposal.relations, ["tests/test_grouping.py → SPEC-0009 (verifies)",
                                              "tests/test_grouping.py → SPEC-0035 (verifies)",
                                              "tests/test_grouping.py → src/mthlib/grouping.py (por nombre)",
                                              "web/app.test.ts → web/app.ts (por nombre)"])
        self.assertEqual(self.names(proposal), ["código"])

    def test_the_output_does_not_depend_on_the_order_of_the_input(self):
        # verifies: SPEC-0035/AC-05
        texts = {"tests/test_x.py": "# verifies" + ": SPEC-0001/AC-01\n"}
        first = grouping.render(grouping.propose(self.CHANGES, CFG, texts))
        rng = random.Random(7)
        for _ in range(10):
            shuffled = self.CHANGES[:]
            rng.shuffle(shuffled)
            self.assertEqual(grouping.render(grouping.propose(shuffled, CFG, texts)), first)


class SanitizingTests(unittest.TestCase):
    def test_control_characters_never_reach_the_terminal(self):
        # verifies: SPEC-0035/AC-13
        hostile = "src/\x1b[2Jevil\x07.py"
        text = "\n".join(grouping.render(grouping.propose([fc(hostile), fc("tests/test_" + "x\x1b[31m.py")], CFG, {})))
        for char in ("\x1b", "\x07"):
            self.assertNotIn(char, text)
        self.assertIn("src/?[2Jevil?.py", text)
        self.assertEqual(grouping.clean("ok ñ é"), "ok ñ é")


class PendingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.git("init", "-q", "-b", "main")
        (self.root / "keep.py").write_text("a\nb\n")
        (self.root / "old.py").write_text("one\ntwo\nthree\nfour\n")
        (self.root / "gone.py").write_text("x\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, env=GIT_ENV, check=True, capture_output=True, text=True).stdout

    def test_staged_modified_untracked_renamed_binary_and_deleted_files(self):
        # verifies: SPEC-0035/AC-01
        # verifies: SPEC-0035/AC-02
        (self.root / "keep.py").write_text("a\nb\nc\n")
        self.git("mv", "old.py", "renamed.py")
        (self.root / "gone.py").unlink()
        (self.root / "new.py").write_text("1\n2\n")
        (self.root / "blob.bin").write_bytes(b"\0\1\2")
        (self.root / "staged.py").write_text("s\n")
        self.git("add", "staged.py")
        (self.root / ".gitignore").write_text("ignored.txt\n")
        (self.root / "ignored.txt").write_text("no\n")
        found = {c.path: c for c in groupingio.pending(Git(self.root))}
        self.assertEqual(sorted(found), [".gitignore", "blob.bin", "gone.py", "keep.py", "new.py", "renamed.py", "staged.py"])
        self.assertEqual((found["keep.py"].added, found["keep.py"].removed), (1, 0))
        self.assertEqual((found["gone.py"].added, found["gone.py"].removed), (0, 1))
        self.assertEqual((found["new.py"].added, found["new.py"].binary), (2, False))
        self.assertTrue(found["blob.bin"].binary)
        self.assertNotIn("old.py", found)

    def test_it_changes_nothing_and_repeats(self):
        # verifies: SPEC-0035/AC-01
        # verifies: SPEC-0035/AC-05
        (self.root / "keep.py").write_text("changed\n")
        (self.root / "new.py").write_text("n\n")
        before = self.git("status", "--porcelain=v1"), self.git("diff", "--cached", "--stat"), self.git("rev-parse", "HEAD")
        first = groupingio.show_groups(Git(self.root), CFG)
        self.assertEqual(groupingio.show_groups(Git(self.root), CFG), first)
        self.assertEqual((self.git("status", "--porcelain=v1"), self.git("diff", "--cached", "--stat"), self.git("rev-parse", "HEAD")), before)

    def test_a_repository_without_commits(self):
        # verifies: SPEC-0035/FM-07
        empty = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, empty)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=empty, check=True, capture_output=True)
        (empty / "first.py").write_text("x = 1\n")
        (empty / "staged.py").write_text("y = 2\n")
        subprocess.run(["git", "add", "staged.py"], cwd=empty, check=True, capture_output=True)
        self.assertEqual([(c.path, c.added) for c in groupingio.pending(Git(empty))], [("first.py", 1), ("staged.py", 1)])

    def test_a_big_or_unreadable_file_is_not_read_and_a_link_is_never_followed(self):
        # verifies: SPEC-0035/FM-08
        # verifies: SPEC-0035/AC-14
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside)
        secret = outside / "secret.txt"
        secret.write_text("one\ntwo\nthree\n")
        (self.root / "link_test.py").symlink_to(secret)
        (self.root / "dangling.py").symlink_to(outside / "missing")
        (self.root / "big.dat").write_bytes(b"x" * 100)
        (self.root / "locked.txt").write_text("secret\n")
        (self.root / "locked.txt").chmod(0)
        self.addCleanup((self.root / "locked.txt").chmod, 0o644)
        found = {c.path: c for c in groupingio.pending(Git(self.root))}
        self.assertEqual((found["link_test.py"].added, found["link_test.py"].binary), (1, False))  # the link, not the 3 lines of its target
        self.assertEqual((found["dangling.py"].added, found["dangling.py"].binary), (1, False))
        with mock.patch.object(groupingio, "MAX_READ", 10):
            self.assertTrue({c.path: c for c in groupingio.pending(Git(self.root))}["big.dat"].binary)
        if os.access(self.root / "locked.txt", os.R_OK):  # running as root: the permission cannot be dropped
            return
        self.assertTrue(found["locked.txt"].binary)

    def test_a_pending_test_that_is_a_link_gives_no_spec_labels(self):
        # verifies: SPEC-0035/AC-14
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside)
        (outside / "t.py").write_text("# verifies" + ": SPEC-0001/AC-01\n")
        (self.root / "test_link.py").symlink_to(outside / "t.py")
        self.assertEqual(groupingio._head_of(self.root / "test_link.py"), "")
        self.assertNotIn("SPEC-0001", "\n".join(groupingio.show_groups(Git(self.root), CFG)))

    def test_a_file_named_like_a_status_entry_is_not_read_as_one(self):
        # verifies: SPEC-0035/AC-02
        self.git("mv", "old.py", "?? ghost.py")
        found = [c.path for c in groupingio.pending(Git(self.root))]
        self.assertIn("?? ghost.py", found)
        self.assertEqual(found.count("?? ghost.py"), 1)
        self.assertNotIn("ghost.py", found)

    def test_a_clean_tree(self):
        # verifies: SPEC-0035/AC-06
        # verifies: SPEC-0035/FM-01
        self.assertEqual(groupingio.show_groups(Git(self.root), CFG), ["No hay cambios pendientes."])


class FlowCase(unittest.TestCase):
    """Base of the end-to-end cases: an adopted repository with the fake gh; it has no tests of its own."""

    setUp_base = test_mth.EndToEndTests.setUp
    tearDown = test_mth.EndToEndTests.tearDown
    git = test_mth.EndToEndTests.git
    mth = test_mth.EndToEndTests.mth
    mark_verified = test_mth.EndToEndTests.mark_verified
    report = test_mth.EndToEndTests.report

    def setUp(self):
        self.setUp_base()
        self.mth("init")
        cfg_path = self.work / ".claude/methodology.toml"
        cfg_path.write_text(test_mth.without_plan_gate(cfg_path.read_text()).replace('test = ""', 'test = "true"')
                            .replace('agents = ["verificador"]', "agents = []"))
        self.git("add", "-A")
        self.mth("commit", "--type", "chore", "--scope", "methodology", "--summary", "configure repo",
                 "--body", "Set the test command.", "--refs", "n/a")
        self.mth("integrate", "--title", "chore(methodology): adopt claude-methodology", "--summary", "Adopción.")
        self.git("checkout", "-q", "development")


class GroupFlowTests(FlowCase):
    def test_groups_rejects_the_commit_options_and_changes_nothing(self):
        # verifies: SPEC-0035/AC-01
        # verifies: SPEC-0035/FM-05
        self.mth("branch", "chore", "tidy")
        (self.work / "x.py").write_text("x = 1\n")
        before = self.git("status", "--porcelain"), self.git("rev-parse", "HEAD")
        out = self.mth("commit", "--groups")
        self.assertIn("Grupo 1 · código", out)
        self.assertIn("x.py  +1 −0", out)
        self.assertEqual((self.git("status", "--porcelain"), self.git("rev-parse", "HEAD")), before)
        self.assertIn("no se combina", self.mth("commit", "--groups", "--type", "chore", ok=False))
        self.assertIn("necesita --type", self.mth("commit", "--summary", "x", ok=False))
        self.git("stash", "-u", "-q")
        self.assertIn("No hay cambios pendientes", self.mth("commit", "--groups"))


if __name__ == "__main__":
    unittest.main()
