"""The text format of a plan (ADR-0021, ADR-0038): sections, tables and problems, plus the size-limited read.

Shared by ``plans`` and ``planflow``; it depends on neither.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .errors import MthError

MAX_BYTES = 256 * 1024  # a plan is a short working document: anything bigger is not read
MAX_LISTED = 30  # problems shown in one error


@dataclass(frozen=True)
class Problem:
    """A plan error. ``line`` is the line of the plan, or 0 when it concerns the plan as a whole."""

    line: int
    message: str

    def __str__(self) -> str:
        return f"línea {self.line}: {self.message}" if self.line else self.message


def sections(text: str) -> dict[str, tuple[int, list[tuple[int, str]]]]:
    """The ``## `` sections of ``text``: name to its line number and numbered body lines."""
    found: dict[str, tuple[int, list[tuple[int, str]]]] = {}
    current: list[tuple[int, str]] | None = None
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            name = line[3:].strip()
            current = []
            found[name] = (number, current)
        elif current is not None:
            current.append((number, line))
    return found


def listing(problems: list) -> str:
    """The first ``MAX_LISTED`` problems, one per line."""
    return "\n".join(f"  - {p}" for p in problems[:MAX_LISTED])


def ident_of(path: Path) -> str:
    """``PLAN-NNNN`` of the plan file or plan folder at ``path``."""
    return path.name[:9]


def cells(line: str) -> list[str]:
    """The stripped cells of one table row."""
    body = line.strip()
    body = body[1:] if body.startswith("|") else body
    body = body[:-1] if body.endswith("|") else body
    return [c.strip() for c in body.split("|")]


def table(rows: list[tuple[int, str]]) -> tuple[list[str], list[tuple[int, list[str]]]]:
    """Header and numbered rows of the first table in ``rows``; both empty without header and separator."""
    lines = [(n, s) for n, s in rows if s.strip().startswith("|")]
    if len(lines) < 2:
        return [], []
    return cells(lines[0][1]), [(n, cells(s)) for n, s in lines[2:]]


def damaged_table(rows: list[tuple[int, str]]) -> int | None:
    """Line where a table would lose rows in silence (no separator, or a row without leading bar); else ``None``."""
    lines = [(n, s.strip()) for n, s in rows if "|" in s]
    loose = next((n for n, s in lines if not s.startswith("|")), None)
    if loose is None and len(lines) > 1 and set(lines[1][1]) - set("|-: "):
        return lines[1][0]
    return loose


def section_problems(sections: dict, expected: tuple[str, ...]) -> list[Problem]:
    """Missing sections of ``expected``, or a single problem if they are out of order."""
    problems = [Problem(0, f"falta la sección «{name}»") for name in expected if name not in sections]
    if not problems and [name for name in sections if name in expected] != list(expected):
        problems.append(Problem(0, "las secciones no siguen el orden: " + ", ".join(expected)))
    return problems


def question_problems(start: int, rows: list[tuple[int, str]]) -> list[Problem]:
    """One problem per open question left in the section that starts at line ``start``."""
    pending = [(n, s.strip()) for n, s in rows if s.strip()]
    if not pending:
        return [Problem(start, "«Preguntas abiertas» está vacía: escribe «Ninguna.» o las preguntas")]
    if pending[0][1].lower().startswith("ninguna"):
        return []
    return [Problem(n, f"pregunta abierta sin resolver: {s}") for n, s in pending]


def raw(path: Path) -> str:
    """The text of a plan file, whatever its format.

    Raises:
        MthError: The file cannot be read, is not UTF-8 or is bigger than ``MAX_BYTES``.
    """
    try:
        if path.stat().st_size > MAX_BYTES:
            raise MthError(f"El plan {path.name} pesa más de {MAX_BYTES // 1024} KB: no se lee.",
                           hint="Un plan es un documento corto: reduce su contenido.")
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise MthError(f"No se puede leer el plan {path.name}: {exc}.", hint="Corrige el fichero o créalo de nuevo.") from exc
