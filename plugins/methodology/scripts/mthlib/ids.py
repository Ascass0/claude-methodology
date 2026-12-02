"""Registry of traceable identifiers (SPEC-NNNN, ADR-NNNN, F-001...).

An ID is *defined* where a markdown heading in one of its ``defined_in``
files starts with it (``# ADR-NNNN · Título`` or ``## F-001 · Runner``).
Everything else that mentions it is a *reference*.
"""
from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Callable
from itertools import accumulate
from pathlib import Path

from . import globs
from .config import Config
from .errors import MthError

_HEADING = re.compile(r"^#{1,6}\s+(.*\S)\s*$")
_MAX_BYTES = 1_000_000
# A kind pattern with anchors or lookarounds can match differently on a whole text than on one line.
_CONTEXTUAL = re.compile(r"[\^$]|\\[AZ]|\(\?")


def read_text(path: Path) -> str | None:
    """Return the file as UTF-8 text, or None for binary/oversized files."""
    try:
        if path.stat().st_size > _MAX_BYTES:
            return None
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


class IdRegistry:
    """Index of ID definitions built from the working tree.

    Args:
        cfg: Repository configuration.
        files: Repository files (relative POSIX paths).
    """

    def __init__(self, cfg: Config, files: list[str], read: Callable[[Path], str | None] = read_text) -> None:
        self.cfg = cfg
        self.kinds: dict[str, str] = {k: v["pattern"] for k, v in cfg["ids"].items()}
        self._any = re.compile(r"(?<![\w-])(?:" + "|".join(
            f"(?:{p})" for p in self.kinds.values()) + r")(?![\w])")
        self._exact = {k: re.compile(rf"^(?:{p})$") for k, p in self.kinds.items()}
        self._bare = re.compile("|".join(f"(?:{p})" for p in self.kinds.values()))
        self._scan_whole_text = not any(_CONTEXTUAL.search(p) for p in self.kinds.values())
        self.definitions: dict[str, list[tuple[str, int]]] = {}
        for kind, spec in cfg["ids"].items():
            start = re.compile(rf"^(?:{spec['pattern']})(?![\w])")
            for rel in files:
                if not globs.match_any(rel, spec["defined_in"]):
                    continue
                text = read(cfg.root / rel)
                for lineno, line in enumerate((text or "").splitlines(), 1):
                    heading = _HEADING.match(line)
                    if heading and (m := start.match(heading.group(1))):
                        self.definitions.setdefault(m.group(0), []).append((rel, lineno))

    def find(self, text: str) -> list[str]:
        """All ID references in ``text``, in order of appearance."""
        return [m.group(0) for m in self._any.finditer(text)]

    def occurrences(self, text: str) -> list[tuple[int, str]]:
        """Every ID reference in ``text`` as ``(line, id)``, as ``find`` gives them line by line.

        The lookarounds of ``_any`` stop the regular-expression engine from skipping to the first character of an ID,
        which makes scanning a whole text several times slower. So the text is scanned once with the bare patterns to
        find the lines that mention something that looks like an ID, and only those lines go through ``find``. A line
        without such a mention has no reference, so the result is the one of scanning every line.
        """
        if not self._scan_whole_text:
            return [(n, found) for n, line in enumerate(text.splitlines(), 1) for found in self.find(line)]
        spans = [m.span() for m in self._bare.finditer(text)]
        if not spans:
            return []
        lines = text.splitlines(True)
        starts = list(accumulate(map(len, lines), initial=0))
        touched = sorted({n for start, end in spans
                          for n in range(bisect_right(starts, start) - 1, bisect_right(starts, max(end - 1, start)))})
        return [(n + 1, found) for n in touched for found in self.find(lines[n].splitlines()[0])]

    def finditer(self, text: str):
        return self._any.finditer(text)

    def kind_of(self, ident: str) -> str | None:
        return next((k for k, rx in self._exact.items() if rx.match(ident)), None)

    def is_defined(self, ident: str) -> bool:
        return ident in self.definitions

    def next_id(self, kind: str) -> str:
        """Next free identifier of ``kind`` (``SPEC-NNNN``).

        Raises:
            MthError: The pattern is not of the simple ``PREFIX\\d{N}`` form.
        """
        pattern = self.kinds[kind]
        m = re.fullmatch(r"([A-Za-z][A-Za-z_-]*)\\d\{(\d+)\}", pattern)
        if not m:
            raise MthError(f"No se puede numerar automáticamente '{kind}' (patrón {pattern}).",
                           hint="Usa un patrón de la forma PREFIJO-\\d{N} o crea el ID a mano.")
        prefix, width = m.group(1), int(m.group(2))
        numbers = [int(i[len(prefix):]) for i in self.definitions
                   if self.kind_of(i) == kind]
        return f"{prefix}{max(numbers, default=0) + 1:0{width}d}"
