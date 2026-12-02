"""A wave is verified against the state recorded when it began, without a commit between waves (SPEC-0030)."""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_delegation import SPEC_ID, RepoTestCase  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEVELOP = ROOT / "plugins" / "methodology" / "skills" / "mth-develop" / "SKILL.md"


class BaselineTests(RepoTestCase):
    def setUp(self):
        super().setUp()
        with (self.work / ".git" / "info" / "exclude").open("a", encoding="utf-8") as exclude:
            exclude.write(".work/\n")  # an adopted repo excludes its local work directory
    def baseline_file(self, wave: str = "1") -> Path:
        return self.work / ".work" / "plans" / f".baseline-{SPEC_ID}-w{wave}.json"

    def begin(self, wave: str = "1", ok: bool = True) -> str:
        return self.mth("plan", "begin", SPEC_ID, "--wave", wave, ok=ok)

    def test_begin_records_the_hash_of_every_file_that_differs_from_head(self):
        # verifies: SPEC-0030/AC-01
        self.write("src/a.py", "a = 9\n")
        self.write("notes.txt", "new\n")
        self.begin()
        recorded = json.loads(self.baseline_file().read_text(encoding="utf-8"))
        self.assertEqual(sorted(recorded), ["notes.txt", "src/a.py"])
        self.assertTrue(all(len(v) == 64 for v in recorded.values()))

    def test_files_changed_before_begin_are_not_attributed_to_the_wave(self):
        # verifies: SPEC-0030/AC-02
        # verifies: SPEC-0030/FM-03
        self.write("src/c.py", "c = 1\n")  # wave 2's change, left uncommitted
        self.write("src/a.py", "a = 5\n")
        self.begin()
        manifests = self.wave_one()
        self.write("src/a.py", "a = 2\n")  # edited again during the wave, as wave_one wrote it
        out = self.verify(manifests, ok=True)
        self.assertIn(f"Oleada 1 de {SPEC_ID} verificada", out)
        self.assertNotIn("src/c.py", out)

    def test_a_file_that_returns_to_its_recorded_state_does_not_count(self):
        # verifies: SPEC-0030/FM-03
        self.write("src/c.py", "c = 1\n")
        self.begin()
        self.write("src/c.py", "c = 2\n")
        self.write("src/c.py", "c = 1\n")
        out = self.verify(self.wave_one(), ok=True)
        self.assertIn("verificada", out)

    def test_a_file_created_modified_or_deleted_after_begin_counts_as_changed(self):
        # verifies: SPEC-0030/AC-03
        self.write("src/c.py", "c = 1\n")
        self.begin()
        self.write("src/c.py", "c = 2\n")  # modified after begin, no manifest declares it
        (self.work / "src" / "a.py").unlink()  # deleted after begin
        self.write("extra.py", "x\n")  # created after begin
        out = self.verify(self.wave_one(), ok=False)
        for path in ("src/c.py", "extra.py"):
            self.assertIn(f"cambio que ningún manifiesto declara: '{path}'", out)

    def test_a_file_restored_to_head_after_begin_counts_as_changed(self):
        # verifies: SPEC-0030/AC-03
        self.write("src/a.py", "a = 7\n")
        self.begin()
        self.write("src/a.py", "a = 1\n")  # back to HEAD: differs from the baseline
        out = self.verify(self.wave_one(files=[]), ok=False)
        self.assertIn("src/a.py", out)

    def test_without_a_baseline_verify_compares_with_head(self):
        # verifies: SPEC-0030/AC-04
        self.write("src/c.py", "c = 1\n")
        out = self.verify(self.wave_one(), ok=False)
        self.assertIn("cambio que ningún manifiesto declara: 'src/c.py'", out)

    def test_without_a_baseline_verify_says_it_compares_with_head(self):
        # verifies: SPEC-0030/AC-04
        out = self.verify(self.wave_one(), ok=True)
        self.assertIn(f"Sin línea base de la oleada 1: se verifica contra HEAD (`mth plan begin {SPEC_ID} --wave 1`", out)

    def test_an_unreadable_file_is_reported_not_a_traceback(self):
        # verifies: SPEC-0030/FM-04
        if os.geteuid() == 0:
            self.skipTest("root reads any file")
        secret = self.write("locked.txt", "x\n")
        secret.chmod(0)
        out = self.begin(ok=False)
        self.assertIn("locked.txt", out)
        self.assertNotIn("Traceback", out)
        self.assertFalse(self.baseline_file().exists())

    def test_begin_leaves_no_temporary_file(self):
        # verifies: SPEC-0030/AC-01
        self.begin()
        self.assertEqual([p.name for p in self.baseline_file().parent.iterdir() if p.name.endswith(".tmp")], [])

    def test_an_invalid_baseline_fails_and_names_begin(self):
        # verifies: SPEC-0030/AC-05
        # verifies: SPEC-0030/FM-01
        for broken in ("not json", "[1, 2]", '{"src/a.py": 3}'):
            with self.subTest(broken=broken):
                self.baseline_file().parent.mkdir(parents=True, exist_ok=True)
                self.baseline_file().write_text(broken, encoding="utf-8")
                out = self.verify(self.wave_one(), ok=False)
                self.assertIn("plan begin", out)
                self.assertIn(".baseline-", out)
                self.assertNotIn("verificada", out)

    def test_begin_needs_a_wave_the_plan_has_and_writes_nothing_otherwise(self):
        # verifies: SPEC-0030/AC-06
        # verifies: SPEC-0030/FM-02
        missing = self.mth("plan", "begin", SPEC_ID, ok=False)
        unknown = self.begin(wave="7", ok=False)
        self.assertIn("--wave", missing)
        self.assertIn("--wave", unknown)
        self.assertFalse(self.baseline_file().exists())
        self.assertFalse(self.baseline_file("7").exists())

    def test_a_second_begin_replaces_the_baseline(self):
        # verifies: SPEC-0030/AC-07
        self.write("src/a.py", "a = 3\n")
        self.begin()
        first = self.baseline_file().read_text(encoding="utf-8")
        self.write("src/c.py", "c = 1\n")
        self.begin()
        second = self.baseline_file().read_text(encoding="utf-8")
        self.assertNotEqual(first, second)
        self.assertIn("src/c.py", second)


class SkillTests(unittest.TestCase):
    def test_develop_runs_begin_before_each_wave_and_does_not_commit_between_waves(self):
        # verifies: SPEC-0030/AC-08
        text = DEVELOP.read_text(encoding="utf-8")
        self.assertIn("mth plan begin", text)
        self.assertNotIn("al cerrar cada oleada", text)
        self.assertNotIn("punto de control provisional", text)


if __name__ == "__main__":
    unittest.main()
