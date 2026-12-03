"""How to group pending changes into commits (ADR-0036, SPEC-0035).

Only objective signals are used: paths, file kinds, added and removed lines, names, ``verifies:`` labels and the
history of the branch. Nothing here reads the meaning of a change: telling a refactor from a new behaviour is the
judgement of whoever commits, and the output only gives them evidence. This module is pure; ``groupingio`` talks to git.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import globs
from .config import Config

SPEC_ADR, TESTS, CHANGELOG, CATALOG, TOOLS, DOCS, CODE = "spec/ADR", "tests", "changelog", "catálogo", "herramientas", "docs", "código"
IMPLEMENTATION = (CODE, CATALOG, TOOLS)  # where tests, docs and changelog go; also the signal A side of a spec/ADR mix
GROUP_ORDER = (SPEC_ADR, CATALOG, TOOLS, CODE)
COMPANIONS = (TESTS, DOCS, CHANGELOG)

CATALOG_GLOBS = ["**/catalog/**", ".claude/agents/**", "**/templates/**"]
TOOLS_GLOBS = ["**/tools/**", ".github/**", ".gitlab/**", ".gitlab-ci.yml", "Makefile"]

_VERIFIES = re.compile(r"verifies:\s*([A-Z][A-Z0-9]*-\d+)/(?:AC|FM)-\d+", re.IGNORECASE)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_SHORT = 8


@dataclass(frozen=True)
class FileChange:
    path: str
    added: int = 0
    removed: int = 0
    binary: bool = False

    @property
    def lines(self) -> int:
        return self.added + self.removed


@dataclass
class Group:
    name: str
    files: list[FileChange] = field(default_factory=list)


# -- classification (pure) -----------------------------------------------------
def _under(path: str, folder: str) -> bool:
    return path.startswith(folder.rstrip("/") + "/")


def categorize(path: str, cfg: Config) -> str:
    """The first category whose rule the path meets (SPEC-0035: spec/ADR, tests, changelog, catalog, tools, docs, code)."""
    paths = cfg["paths"]
    if _under(path, paths["specs"]) or _under(path, paths["adr"]):
        return SPEC_ADR
    if globs.match_any(path, paths["tests"]):
        return TESTS
    if _under(path, paths["changes"]) or path == paths["changelog"]:
        return CHANGELOG
    if globs.match_any(path, CATALOG_GLOBS):
        return CATALOG
    if globs.match_any(path, TOOLS_GLOBS):
        return TOOLS
    name = path.rsplit("/", 1)[-1]
    if _under(path, paths["docs"]) or name.upper().startswith("README") or name.endswith(".md"):
        return DOCS
    return CODE


def module_of(test_path: str, code_paths: list[str]) -> str | None:
    """The code file a test is named after (``test_x.py``, ``x_test.*``, ``x.test.*``, ``x.spec.*``), if one is pending."""
    name = test_path.rsplit("/", 1)[-1]
    stem = name.split(".", 1)[0]
    candidates = {stem[5:]} if stem.startswith("test_") else set()
    if stem.endswith("_test"):
        candidates.add(stem[:-5])
    if re.search(r"\.(test|spec)\.", name):
        candidates.add(stem)
    candidates.discard("")
    matches = sorted(p for p in code_paths if p.rsplit("/", 1)[-1].split(".", 1)[0] in candidates)
    return matches[0] if matches else None


def verified_ids(text: str) -> list[str]:
    """Spec IDs a test file cites in ``verifies:`` labels, sorted and without repeats."""
    return sorted({m.group(1).upper() for m in _VERIFIES.finditer(text)})


@dataclass
class Proposal:
    groups: list[Group]
    relations: list[str]


def propose(changes: list[FileChange], cfg: Config, texts: dict[str, str]) -> Proposal:
    """Groups for the pending ``changes`` (``texts``: content of the pending test files, for ``verifies:``)."""
    ordered = sorted(changes, key=lambda c: c.path)
    by_category: dict[str, list[FileChange]] = {}
    for change in ordered:
        by_category.setdefault(categorize(change.path, cfg), []).append(change)
    groups = {name: Group(name, list(by_category.get(name, []))) for name in GROUP_ORDER}
    home = next((n for n in IMPLEMENTATION if groups[n].files), None)
    result = [groups[n] for n in GROUP_ORDER if groups[n].files]
    for name in COMPANIONS:
        files = by_category.get(name, [])
        if not files:
            continue
        if home:
            groups[home].files.extend(files)
        else:
            result.append(Group(name, list(files)))
    for group in result:
        group.files.sort(key=lambda c: c.path)
    code_paths = [c.path for c in by_category.get(CODE, [])]
    relations = []
    for test in by_category.get(TESTS, []):
        if module := module_of(test.path, code_paths):
            relations.append(f"{test.path} → {module} (por nombre)")
        for spec in verified_ids(texts.get(test.path, "")):
            relations.append(f"{test.path} → {spec} (verifies)")
    return Proposal(result, sorted(relations))


def clean(text: str) -> str:
    """``text`` with control characters replaced: a path or a subject comes from the repository and must not drive the terminal."""
    return _CONTROL.sub("?", text)


def render(proposal: Proposal) -> list[str]:
    """The text of a proposal; it depends only on its content."""
    if not proposal.groups:
        return ["No hay cambios pendientes."]
    out = ["Grupos propuestos (por ruta y tipo de fichero; la agrupación final es tu criterio)"]
    for number, group in enumerate(proposal.groups, 1):
        added, removed = sum(f.added for f in group.files), sum(f.removed for f in group.files)
        out.append(f"Grupo {number} · {group.name} ({len(group.files)} ficheros, +{added} −{removed})")
        out.extend(f"  {clean(f.path)}  " + ("binario o grande" if f.binary else f"+{f.added} −{f.removed}") for f in group.files)
    if proposal.relations:
        out.append("Relaciones")
        out.extend(f"  {clean(r)}" for r in proposal.relations)
    out.append(f"Commits sugeridos: {len(proposal.groups)}")
    out.append("«código» puede mezclar refactor y comportamiento: si es así, sepáralos (la herramienta no lo distingue).")
    return out
