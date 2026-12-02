"""`mth trace` gives the same findings, in the same order, however the references are found (SPEC-0029)."""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugins" / "methodology" / "scripts"))

import test_mth  # noqa: E402
from mthlib import config, trace  # noqa: E402

REPO = HERE.parent


def ident(kind: str, number: int) -> str:
    """Fixture IDs are built here so that this file holds no ID of its own to trace."""
    return f"{kind}-{number:04d}"


def build(root: Path) -> list[str]:
    """A repository whose files have findings of every kind the references check reports."""
    spec, adr = ident("SPEC", 9001), ident("ADR", 9001)
    ghost, other = ident("SPEC", 9002), ident("ADR", 9003)
    # Line breaks that splitlines() honours but "\n" does not: the line numbers must not move.
    odd = "\r\n".join(["", f"crlf {ghost}", f"vt\x0b{other} {ghost}"]) + f"\x85nel {ghost} ls {other}\x0cff {ghost}"
    files = {
        f"specs/features/{spec}-a.md": f"# {spec} · A\n\n- Estado: implementada\n- **AC-01**: uno ver {ghost}\n- **AC-02**: dos\n",
        f"specs/features/{spec}-b.md": f"# {spec} · Repetida\n{ghost} {ghost} {other}\n",
        f"specs/adr/arq/{adr}-x.md": f"# {adr} · X\n\nVer {spec}, {adr} y {other}; no cuenta X-{ghost}, {ghost}9 ni {ghost}x.\n",
        "docs/odd.md": f"# Guía\n{odd}\n",
        "docs/code.md": f"# Código\n`{ghost}` en línea y {ghost} fuera\n```\n{ghost} en un bloque\n```\nfin {other}",
        "docs/crlf.md": f"# CRLF\r\n{ghost}\r\n\r\n{other}\r\n",
        "docs/clean.md": f"# Limpio\nSin referencias a nada, solo {spec} y {adr}.\n",
        "tests/test_a.py": f"def test_a():\n    # verifies: {spec}/AC-01\n    # verifies: {spec}/AC-09\n    pass  # {ghost}\n",
    }
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return sorted(files)


def reference_references(checker: trace.Tracer, texts: dict[str, str]) -> list[trace.Finding]:
    """The references check as it was before SPEC-0029: one regular expression call per line."""
    out = []
    for path, text in texts.items():
        for lineno, line in enumerate(text.splitlines(), 1):
            for found in checker.registry.find(line):
                if not checker.registry.is_defined(found):
                    out.append(trace.Finding(path, lineno, f"referencia a {found}, que no está definido"))
    return out


def texts_of(checker: trace.Tracer) -> dict[str, str]:
    return {f: t for f in checker.files if (t := checker._read(checker.root / f)) is not None}


class SameFindingsTests(unittest.TestCase):
    def test_the_findings_of_the_fixture_repository_keep_their_order_and_line_numbers(self):
        # verifies: SPEC-0029/AC-12
        # verifies: SPEC-0029/FM-08
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        files = build(root)
        found = [(f.path, f.line, f.message) for f in trace.check(test_mth._cfg(root), files)]
        self.assertEqual(found, expected())

    def test_the_references_check_matches_the_one_line_at_a_time_reference_on_the_fixture(self):
        # verifies: SPEC-0029/AC-12
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        checker = trace.Tracer(test_mth._cfg(root), build(root))
        texts = texts_of(checker)
        self.assertEqual(checker._references(texts), reference_references(checker, texts))
        self.assertTrue(checker._references(texts))

    def test_the_references_check_matches_the_one_line_at_a_time_reference_on_this_repository(self):
        # verifies: SPEC-0029/AC-12
        # verifies: SPEC-0029/FM-08
        cfg = config.load(REPO)
        files = sorted(str(p.relative_to(REPO)) for p in REPO.rglob("*")
                       if p.is_file() and ".git" not in p.relative_to(REPO).parts and ".work" not in p.relative_to(REPO).parts)
        checker = trace.Tracer(cfg, files)
        checker.registry.definitions = {}  # nothing is defined: every mention of an ID becomes a finding
        texts = texts_of(checker)
        self.assertGreater(len(texts), 100)
        found = checker._references(texts)
        self.assertGreater(len(found), 500)
        self.assertEqual(found, reference_references(checker, texts))

    def test_an_id_pattern_that_spans_lines_or_is_anchored_keeps_the_one_line_at_a_time_result(self):
        # verifies: SPEC-0029/AC-12
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        text = "# T\nXA-1\nXB-2 and\nXB-3\nXC\n7\nend XD-4\n"
        (root / "docs").mkdir()
        (root / "docs/a.md").write_text(text, encoding="utf-8")
        for pattern in (r"XB-\d\s+and", r"^XA-\d$", r"XC\s\d", r"XD-\d$", r"(?<=end )XD-\d"):
            with self.subTest(pattern=pattern):
                cfg = test_mth._cfg(root, ids={"X": {"pattern": pattern, "defined_in": ["nothing/**"]}})
                checker = trace.Tracer(cfg, ["docs/a.md"])
                texts = texts_of(checker)
                self.assertEqual(checker._references(texts), reference_references(checker, texts))


def expected() -> list[tuple[str, int, str]]:
    spec, adr, ghost, other = ident("SPEC", 9001), ident("ADR", 9001), ident("SPEC", 9002), ident("ADR", 9003)
    undefined_ghost, undefined_other = f"referencia a {ghost}, que no está definido", f"referencia a {other}, que no está definido"
    spec_a, spec_b = f"specs/features/{spec}-a.md", f"specs/features/{spec}-b.md"
    return [
        (spec_b, 1, f"{spec} definido dos veces (primera definición en {spec_a}:1)"),
        ("docs/code.md", 2, undefined_ghost),
        ("docs/code.md", 2, undefined_ghost),
        ("docs/code.md", 4, undefined_ghost),
        ("docs/code.md", 6, undefined_other),
        ("docs/crlf.md", 2, undefined_ghost),
        ("docs/crlf.md", 4, undefined_other),
        ("docs/odd.md", 3, undefined_ghost),
        ("docs/odd.md", 5, undefined_other),
        ("docs/odd.md", 5, undefined_ghost),
        ("docs/odd.md", 6, undefined_ghost),
        ("docs/odd.md", 7, undefined_other),
        ("docs/odd.md", 8, undefined_ghost),
        (f"specs/adr/arq/{adr}-x.md", 3, undefined_other),
        (spec_a, 4, undefined_ghost),
        (spec_b, 2, undefined_ghost),
        (spec_b, 2, undefined_ghost),
        (spec_b, 2, undefined_other),
        ("tests/test_a.py", 4, undefined_ghost),
        (spec_a, 5, f"{spec}/AC-02 no tiene ningún test con 'verifies: {spec}/AC-02'"),
        ("tests/test_a.py", 3, f"un test verifica {spec}/AC-09, que no existe en la spec"),
    ]


if __name__ == "__main__":
    unittest.main()
