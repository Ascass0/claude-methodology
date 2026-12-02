"""The principles that apply in a phase of the work (SPEC-0029, ADR-0029).

``PRINCIPLES.md`` is the whole document for people and reviewers. The model loads from it only the phase it
works in, and without the rules a script, a hook or the remote already enforces: those are learned in the
rejection of the tool that enforces them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .errors import MthError

PRINCIPLES = Path(__file__).resolve().parents[2] / "PRINCIPLES.md"
PHASES = {
    "nucleo": "lo que aplica en toda fase: precedencia y autonomía",
    "planificar": "specs, ADR y proporcionalidad: antes de crear la rama",
    "implementar": "diseño, errores, trazabilidad, código y seguridad: al escribir código",
    "testear": "qué tests escribir y cómo etiquetarlos",
    "documentar": "documentación, formato compacto de specs y ADR",
    "git": "ramas, merges, commits y versiones",
    "revisar": "cómo se revisa una rama",
    "cerrar": "definición de hecho",
}
_SECTION = re.compile(r"^## (\d+)\. (.*)$", re.MULTILINE)
_PHASES = re.compile(r"^<!-- fases: ([^>]*?) -->$")
_MARK = re.compile(r"\[(?:script|hook|GitHub|criterio)[^\]\n]*\]")
_BLOCK_START = re.compile(r"^(?:- |\d+\. |#{3,} )")


@dataclass(frozen=True)
class Section:
    """A numbered section of the document and the phases that load it."""

    number: int
    title: str
    phases: tuple[str, ...]
    body: tuple[str, ...]


def parse(text: str) -> list[Section]:
    """The sections of the document, each with its declared phases.

    Raises:
        MthError: A section declares no phase, or one that does not exist.
    """
    found = list(_SECTION.finditer(text))
    sections: list[Section] = []
    for i, match in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        lines = text[match.end():end].strip("\n").split("\n")
        declared = _PHASES.match(lines[0]) if lines else None
        name = f"§{match.group(1)} {match.group(2)}"
        if not declared:
            raise MthError(f"La sección {name} de PRINCIPLES.md no declara sus fases.",
                           hint="Añade «<!-- fases: <fase>[, <fase>] -->» justo tras su encabezado.")
        phases = tuple(p.strip() for p in declared.group(1).split(",") if p.strip())
        unknown = [p for p in phases if p not in PHASES]
        if unknown or not phases:
            raise MthError(f"La sección {name} declara una fase desconocida: {', '.join(unknown) or '(ninguna)'}.",
                           hint=f"Fases válidas: {', '.join(PHASES)}.")
        sections.append(Section(int(match.group(1)), match.group(2), phases, tuple(lines[1:])))
    return sections


def _blocks(body: tuple[str, ...]) -> list[list[str]]:
    """The body as blocks: a bullet with its continuation and children, a paragraph, a table or a sub-heading."""
    blocks: list[list[str]] = []
    after_blank = True
    for line in body:
        if not line.strip():
            after_blank = True
            if blocks:
                blocks[-1].append(line)
            continue
        if line[0] != " " and (after_blank or _BLOCK_START.match(line)) or not blocks:
            blocks.append([])
        blocks[-1].append(line)
        after_blank = False
    return blocks


def _mechanical_only(block: list[str]) -> bool:
    """The rule is enforced only by a script, a hook or the remote: a tool rejects what breaks it."""
    marks = _MARK.findall("\n".join(block))
    return bool(marks) and not any("criterio" in mark for mark in marks)


def render(sections: list[Section], phase: str) -> str:
    """The sections of ``phase`` without the rules that are only mechanical.

    Raises:
        MthError: The phase does not exist.
    """
    if phase not in PHASES:
        raise MthError(f"La fase «{phase}» no existe.", hint=f"Fases válidas: {', '.join(PHASES)}.")
    out: list[str] = []
    for section in (s for s in sections if phase in s.phases):
        out.append(f"## {section.number}. {section.title}")
        out.append("")
        heading: list[str] = []
        for block in _blocks(section.body):
            if block[0].startswith("###"):
                heading = ["", block[0], ""]
                rest = [line for line in block[1:] if line.strip()]
                if not rest:
                    continue
                block = rest
            if _mechanical_only(block):
                continue
            out += heading + block
            heading = []
        out.append("")
    return "\n".join(line for i, line in enumerate(out) if line.strip() or (i and out[i - 1].strip())).strip("\n")


def listing(sections: list[Section]) -> str:
    """Every phase with its sections."""
    rows = []
    for phase, purpose in PHASES.items():
        numbers = ", ".join(f"§{s.number}" for s in sections if phase in s.phases)
        rows.append(f"{phase:12} {numbers:22} {purpose}")
    return "\n".join(rows)


def main(phases: list[str], show_list: bool) -> int:
    """``mth principles [<phase>...] [--list]``.

    Raises:
        MthError: The document cannot be read or is malformed, or a phase does not exist.
    """
    try:
        sections = parse(PRINCIPLES.read_text(encoding="utf-8"))
    except OSError as exc:
        raise MthError(f"No se puede leer PRINCIPLES.md: {exc}.", hint="Reinstala el plugin.") from exc
    if show_list or not phases:
        print(listing(sections))
        return 0
    print("\n\n".join([render(sections, phase) for phase in dict.fromkeys(phases)]))  # all validated before any output
    return 0
