"""No rule of the methodology is lost when the context is delivered by phase (SPEC-0029, AC-16, FM-05).

The inventory is written by hand on purpose: derived from the files it would pass whatever they said.
Each entry is a stable fragment of one rule, plus the enforcement mark that its line must keep.
Adding a rule means adding its entry; removing or rewording one fails here and asks for a decision.
"""
from __future__ import annotations

import re
import sys
import unittest
import unittest.mock
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "plugins" / "methodology"
sys.path.insert(0, str(PLUGIN / "scripts"))

from mthlib import principles  # noqa: E402

# (fragment of the rule's line, enforcement mark the line must carry or None). Marks are matched by their prefix.
CRITERION, SCRIPT, HOOK, GITHUB = "[criterio", "[script", "[hook", "[GitHub"
PRINCIPLES = {
    0: [
        ("1. **Seguridad** · 2. **Fail-safe / fail-fast** · 3. **Corrección** (cumple la spec) · 4. **Trazabilidad** · 5. **Parsimonia** · 6. **Estilo**", None),
        ("Un revisor que pide simplificar lo que existe por seguridad o por un modo de fallo diseñado se equivoca", None),
        ("Uno que pide robustez sin un modo de fallo identificado, también", None),
    ],
    1: [
        ("Toda feature DEBE partir de una spec aprobada", SCRIPT),
        ("borrador → aprobada → implementada → sustituida", None),
        ("propuesto → aceptado → sustituido / obsoleto", None),
        ("Toda spec DEBE tener criterios de aceptación verificables con ID", CRITERION),
        ("Spec `implementada` ⇒ cada criterio DEBE tener un test", SCRIPT),
        ("DEBE tener ADR antes de implementarse", CRITERION),
        ("NO DEBEN reescribirse para justificar el código", CRITERION),
        ("Los IDs DEBEN ser únicos", SCRIPT),
    ],
    2: [
        ("**Design for Failure.**", CRITERION),
        ("**Fail-fast** ante errores de programación o configuración", CRITERION),
        ("**Fail-safe** ante fallos en ejecución", CRITERION),
        ("**denegar, no degradar**", CRITERION),
        ("**Límites explícitos.**", CRITERION),
        ("**Idempotencia.**", CRITERION),
        ("**Parsimonia.**", CRITERION),
        ("**Dependencias explícitas, sin estado global oculto.**", CRITERION),
        ("**Bajo acoplamiento.**", CRITERION),
        ("**Testable por diseño.**", CRITERION),
        ("**Optimización con evidencia.**", CRITERION),
        ("**Estándares primero.**", CRITERION),
        ("**Mínimo privilegio.**", CRITERION),
        ("**Determinismo.**", CRITERION),
        ("**S · Responsabilidad única.**", CRITERION),
        ("**O · Abierto/cerrado.**", CRITERION),
        ("**L · Sustitución de Liskov.**", CRITERION),
        ("**I · Segregación de interfaces.**", CRITERION),
        ("**D · Inversión de dependencias.**", CRITERION),
    ],
    3: [
        ("**Captura específica**", CRITERION),
        ("**Captura genérica solo en los límites**", CRITERION),
        ("NO DEBE tragarse en silencio", CRITERION),
        ("se DEBE conservar la causa", CRITERION),
        ("DEBERÍAN tener tipos propios del dominio", CRITERION),
        ("Los mensajes DEBEN decir qué falló", CRITERION),
        ("Los recursos DEBEN liberarse en todos los caminos", CRITERION),
        ("NO DEBE presentarse como error del usuario", CRITERION),
    ],
    4: [
        ("**Logs estructurados**", CRITERION),
        ("**ID de correlación**", CRITERION),
        ("**Niveles:**", CRITERION),
        ("**Errores trazables:**", CRITERION),
        ("**Secretos nunca**", CRITERION),
        ("DEBERÍA usarse OpenTelemetry", CRITERION),
        ("**Trazabilidad del trabajo:**", SCRIPT),
    ],
    5: [
        ("**Idioma:**", CRITERION),
        ("Toda función o método público DEBE decir qué hace", CRITERION),
        ("NO DEBEN repetirse en la documentación", CRITERION),
        ("Lo privado y obvio NO DEBE documentarse", CRITERION),
        ("**Decoradores**", CRITERION),
        ("**Configuración fuera del código**", CRITERION),
        ("Sin código muerto, sin código comentado", CRITERION),
        ("**Funciones pequeñas y de una responsabilidad:**", CRITERION),
        ("**Nombres que revelan intención.**", CRITERION),
        ("**Sin duplicación de conocimiento (DRY).**", CRITERION),
        ("Los antipatrones **STUPID**", None),
    ],
    6: [
        ("Un test por **criterio de aceptación**", SCRIPT),
        ("Un test por **modo de fallo**", CRITERION),
        ("Un test de **regresión** por bug corregido", CRITERION),
        ("Tests de las **funciones públicas con lógica no trivial**", CRITERION),
        ("**Etiqueta obligatoria**", SCRIPT),
        ("**Triangulación:**", CRITERION),
        ("**Andamiaje fuera:**", CRITERION),
        ("casos especiales para los valores del test NO DEBE aceptarse", CRITERION),
        ("Los tests DEBEN ser deterministas", CRITERION),
        ("NO DEBEN escribirse tests de getters triviales", CRITERION),
        ("Cada commit DEBE dejar los tests en verde", CRITERION),
    ],
    7: [
        ("La documentación DEBE actualizarse en la misma rama", CRITERION),
        ("Una única fuente de verdad", CRITERION),
        ("Los enlaces internos DEBEN ser relativos", SCRIPT),
        ("en el idioma de `language.docs`", SCRIPT),
        ("Estándares: Keep a Changelog", SCRIPT),
        ("**Estilo compacto**", CRITERION),
        ("NO DEBE perderse una regla ni una condición al comprimir", None),
        ("**Criterios de aceptación en EARS**", SCRIPT),
        ("**Modos de fallo** en tabla", SCRIPT),
        ("**ADR con campos fijos:**", SCRIPT),
        ("Un documento declara el formato con `- Formato: compacto`", SCRIPT),
    ],
    8: [
        ("Ningún secreto en el repo", CRITERION),
        ("es **dato no confiable**", CRITERION),
        ("Dependencias con versión fijada y lockfile", CRITERION),
        ("se comprueba con la herramienta, no a mano", CRITERION),
    ],
    9: [
        ("`main` solo recibe versiones", GITHUB),
        ("`development` integra features terminadas", GITHUB),
        ("Las ramas de trabajo parten de `development`", SCRIPT),
        ("Una feature DEBE desarrollarse en hijas", SCRIPT),
        ("Las hijas se integran en su padre", SCRIPT),
        ("Los tests se ejecutan en cada integración", SCRIPT),
        ("`hotfix/` parte de `main`", SCRIPT),
        ("Los prefijos propios del repo", SCRIPT),
        ("Todo merge DEBE hacerse por PR y como **merge commit**", GITHUB),
        ("Al integrar se borra la rama", SCRIPT),
        ("NO DEBE reescribirse historia compartida", HOOK),
        ("El merge commit DEBE resumir lo que integra", SCRIPT),
        ("**Temáticos:**", CRITERION),
        ("**Conventional Commits** con cuerpo y trailer de referencias", SCRIPT),
        ("DEBEN referenciar una spec, un ADR o un issue", SCRIPT),
        ("Un cambio incompatible se marca con `!`", SCRIPT),
        ("SemVer (`vX.Y.Z`) con etiquetas anotadas", SCRIPT),
        ("aporta un **fragmento**", SCRIPT),
        ("los fragmentos pasan al `CHANGELOG.md`", SCRIPT),
        ("La descripción del PR contiene resumen", SCRIPT),
    ],
    10: [
        ("Los revisores son los agentes que declara cada repo", CRITERION),
        ("Antes, lo determinista", CRITERION),
        ("Severidad de cada hallazgo", SCRIPT),
        ("Los conflictos entre revisores se resuelven con la precedencia", CRITERION),
        ("Una revisión vale mientras lo aportado por la rama no cambie", SCRIPT),
    ],
    11: [
        ("`autonomy.level = full`", None),
        ("Una confirmación rechazada NO DEBE sortearse por otra vía", HOOK),
        ("no se integra con tests en rojo", SCRIPT),
        ("Con un plan acordado NO DEBE preguntarse si se continúa", HOOK),
        ("Se DEBE detener el trabajo y avisar solo si", None),
        ("dos specs o principios se contradicen", None),
        ("un gate falla tres veces seguidas por la misma causa", None),
        ("exige algo fuera de las specs con impacto irreversible", None),
        ("la interpretación más conservadora", None),
    ],
    12: [
        ("| Mantenimiento |", None),
        ("| Corrección |", None),
        ("| Feature |", None),
        ("| Estructural |", None),
    ],
    13: [
        ("Cumple todos los criterios de aceptación de su spec", None),
        ("Cada criterio y cada modo de fallo tiene su test", None),
        ("Documentación, specs y ADR afectados actualizados", None),
        ("`mth trace` sin hallazgos", None),
        ("Fragmento de changelog completo", None),
    ],
}

# core.md keeps what applies in every phase (ADR-0029): the cycle, the precedence, the remit to the phases, the
# conventions that depend on the repo and the stops. The rules of the old list live in a phase or in a tool (HOMES).
CORE = {
    "text": [
        "{{AUTONOMY}}",
        "seguridad > fail-safe/fail-fast > corrección > trazabilidad > parsimonia > estilo",
        "`mth-plan`, obligatorio en `feat`, `fix` y `hotfix`",
        "`mth-branch`", "`mth-spec`", "`mth-commit`", "`mth-review`", "`mth-integrate`", "`mth-release`", "`mth-develop`",
        "`{{MTH}} principles <fase>`", "`{{MTH}} principles --list`", "{{PRINCIPLES}}",
    ],
    "conventions": [
        "código y commits en inglés",
        "{{DOCS_LANGUAGE}}",
        "Artefactos de trabajo en `.work/`",
        "Nunca al repo ni al scratchpad",
    ],
    "stops": [
        "dos specs o principios se contradicen y la precedencia no lo resuelve",
        "un gate falla tres veces seguidas por la misma causa",
        "impacto irreversible (borrar datos, publicar fuera del flujo, credenciales)",
    ],
}

# Where each rule that core.md used to list lives now: a phase of `mth principles` (the fragment must be printed by one
# of them) or the tool that rejects the action (the fragment of its message must exist in the module).
PHASE, TOOL = "phase", "tool"
HOMES = [
    (TOOL, "guard.py", "los merges se hacen con `mth integrate`", "integrate, tag or delete branches only with mth"),
    (TOOL, "guard.py", "rebase reescribe historia", "no rebase, squash or force-push"),
    (TOOL, "guard.py", "force-push reescribe historia compartida", "no rebase, squash or force-push"),
    (TOOL, "plans.py", "necesita un plan acordado", "no feat, fix or hotfix branch without an agreed plan"),
    (TOOL, "guard.py", "/ es local y no se versiona", "the plan is local and not committed"),
    (PHASE, ("planificar",), "Toda feature DEBE partir de una spec aprobada", "no feature without a spec"),
    (PHASE, ("planificar",), "DEBE tener ADR antes de implementarse", "no structural decision without an ADR"),
    (TOOL, "trace.py", "no tiene ningún test", "every acceptance criterion and failure mode has a test"),
    (TOOL, "compact.py", "no sigue ningún patrón EARS", "new specs and ADR in the compact format"),
    (PHASE, ("implementar",), "**Captura específica**", "specific exception handling"),
    (PHASE, ("implementar",), "NO DEBE tragarse en silencio", "an error is never swallowed"),
    (PHASE, ("implementar",), "se DEBE conservar la causa", "the cause is chained"),
    (PHASE, ("implementar",), "**S · Responsabilidad única.**", "SOLID"),
    (PHASE, ("implementar",), "**Dependencias explícitas, sin estado global oculto.**", "STUPID: explicit dependencies"),
    (PHASE, ("implementar",), "**Optimización con evidencia.**", "STUPID: no optimising without measuring"),
    (PHASE, ("implementar",), "**Nombres que revelan intención.**", "STUPID: names that reveal intent"),
    (PHASE, ("implementar",), "**Sin duplicación de conocimiento (DRY).**", "STUPID: each piece of knowledge once"),
    (PHASE, ("revisar",), "contexto limpio", "reviewers work with a clean context"),
]

CLAUDE_BLOCK = [
    "<!-- claude-methodology:start -->", "<!-- claude-methodology:end -->",
    "configuración en `.claude/methodology.toml`", "los principios se cargan por fase con `mth principles`",
    "{{DOCS}}", "{{SPECS}}", "{{ADR}}", "{{CHANGES}}", "{{CHANGELOG}}",
    "Todo trabajo parte de una spec y pasa por las skills `mth-*`",
    "Nunca se reescribe historia compartida",
]

# What makes the model choose each skill and agent: a fragment of its «when to use» in the description.
TRIGGERS = {
    "skills/mth-audit": "Para auditorías de seguridad, no para revisar un diff",
    "skills/mth-branch": "Úsala al empezar un cambio",
    "skills/mth-commit": "Úsala en lugar de git commit",
    "skills/mth-develop": "Úsala siempre al empezar trabajo de desarrollo",
    "skills/mth-init": "Úsala si el contexto dice que el repo no ha adoptado la metodología",
    "skills/mth-integrate": "nunca hagas merges, push a ramas protegidas ni gh pr merge a mano",
    "skills/mth-plan": "Úsala cuando la persona proponga una feature, un fix o un hotfix y no haya un plan acordado",
    "skills/mth-reconfigure": "en lugar de editar .claude/methodology.toml a mano",
    "skills/mth-release": "Úsala cuando development reúna features completas y estables",
    "skills/mth-review": "Úsala antes de integrar una rama feat, fix o hotfix",
    "skills/mth-spec": "Úsala antes de implementar una feature sin spec",
    "skills/mth-trace": "Úsala tras crear o renombrar specs, ADR o docs",
    "skills/mth-update": "Solo la lanza la persona",
    "agents/documentador": "Úsalo al cerrar una rama que cambie comportamiento",
    "agents/planificador": "no implementa nada",
    "agents/verificador": "Lo invoca mth-review",
    "catalog/analista-evals": "No ejecuta los evals ni modifica código",
    "catalog/auditor-ejecucion": "sin destinos no hace nada",
    "catalog/auditor-estatico": "no revisa diffs ni usa red",
    "catalog/diagnosticador": "No lo uses para implementar features",
    "catalog/explorador-specs": "No lo uses para buscar código",
    "catalog/ingeniero-rendimiento": "No lo uses para «optimizar por si acaso»",
    "catalog/lector-estado": "No modifica datos",
    "catalog/orquestador": "no se invoca como subagente",
    "catalog/respondedor-incidencias": "no crea ramas ni corrige",
    "catalog/revisor-adr": "Lo invoca mth-review solo si el diff toca rutas estructurales",
    "catalog/revisor-diseno": "no se usa fuera de una revisión",
    "catalog/revisor-fallos": "no se usa fuera de una revisión",
    "catalog/revisor-parsimonia": "no se usa fuera de una revisión",
    "catalog/revisor-seguridad": "no se usa fuera de una revisión",
}


def lost_from_principles(text: str, inventory: dict[int, list[tuple[str, str | None]]]) -> list[str]:
    """Rules of the inventory that are missing from ``text`` or no longer carry their enforcement mark."""
    parts = re.split(r"^## (\d+)\. ", text, flags=re.M)
    sections = {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}
    lost = []
    for number, entries in inventory.items():
        for fragment, mark in entries:
            line = next((ln for ln in sections.get(number, "").splitlines() if fragment in ln), None)
            if line is None or (mark and mark not in line):
                lost.append(f"§{number} {mark or ''} {fragment}".replace("  ", " "))
    return lost


def lost_from_block(text: str, fragments: list[str]) -> list[str]:
    return [fragment for fragment in fragments if fragment not in text]


def core_blocks(text: str) -> dict[str, str]:
    conventions = text.split("**Convenciones:**")[1].split("**Te detienes")[0]
    stops = text.split("**Te detienes y avisas solo si:**")[1]
    return {"text": text, "conventions": conventions, "stops": stops}


def lost_homes(kinds: tuple[str, ...] = (PHASE, TOOL)) -> list[str]:
    """Rules that no phase prints, or that no tool rejects any more."""
    sections = principles.parse((PLUGIN / "PRINCIPLES.md").read_text(encoding="utf-8"))
    lost = []
    for kind, where, fragment, rule in HOMES:
        if kind not in kinds:
            continue
        if kind == PHASE:
            printed = "\n".join(principles.render(sections, phase) for phase in where)
            found = fragment in printed
        else:
            found = fragment in (PLUGIN / "scripts" / "mthlib" / where).read_text(encoding="utf-8")
        if not found:
            lost.append(f"{rule}: «{fragment}» ya no está en {where}")
    return lost


def misplaced_rules(text: str, inventory: dict[int, list[tuple[str, str | None]]]) -> list[str]:
    """Rules that the phases of their section print when they should not, or do not print when they should.

    A rule is printed unless a script, a hook or the remote is its only enforcement: a line that also names a
    criterion stays.
    """
    sections = principles.parse(text)
    by_number = {s.number: s for s in sections}
    lines = {number: text.split(f"## {number}. ")[1].split("\n## ")[0].splitlines() for number in inventory}
    wrong = []
    for number, entries in inventory.items():
        printed = "\n".join(principles.render(sections, phase) for phase in by_number[number].phases)
        for fragment, mark in entries:
            line = next((ln for ln in lines[number] if fragment in ln), "")
            should_print = mark in (None, CRITERION) or any("criterio" in m for m in principles._MARK.findall(line))
            if should_print != (line in printed):
                wrong.append(f"§{number} {'no se imprime' if should_print else 'se imprime'}: {fragment}")
    return wrong


def description(path: Path) -> str:
    found = re.search(r"^description:\s*(.*)$", path.read_text(encoding="utf-8"), re.M)
    return found.group(1).strip().strip('"') if found else ""


def description_files() -> dict[str, Path]:
    files = {f"skills/{p.parent.name}": p for p in PLUGIN.glob("skills/*/SKILL.md")}
    files.update({f"agents/{p.stem}": p for p in PLUGIN.glob("agents/*.md")})
    files.update({f"catalog/{p.parent.name}": p for p in PLUGIN.glob("catalog/*/agent.md.tmpl")})
    return files


class RuleInventoryTests(unittest.TestCase):
    def test_every_rule_of_principles_is_present_with_its_enforcement_mark(self):
        # verifies: SPEC-0029/AC-16
        text = (PLUGIN / "PRINCIPLES.md").read_text(encoding="utf-8")
        self.assertEqual(lost_from_principles(text, PRINCIPLES), [])
        for marker in ("RFC 2119", "**[script]**", "**[hook]**", "**[GitHub]**", "**[criterio]**"):
            with self.subTest(marker=marker):
                self.assertIn(marker, text)

    def test_the_conventions_and_stops_of_core_are_present(self):
        # verifies: SPEC-0029/AC-16
        blocks = core_blocks((PLUGIN / "context/core.md").read_text(encoding="utf-8"))
        for name, fragments in CORE.items():
            with self.subTest(block=name):
                self.assertEqual(lost_from_block(blocks[name], fragments), [])

    def test_every_rule_that_core_used_to_list_lives_in_a_phase_or_a_tool(self):
        # verifies: SPEC-0029/AC-16
        self.assertEqual(lost_homes(), [])

    def test_each_phase_prints_the_rules_of_its_sections_and_hides_those_only_a_tool_enforces(self):
        # verifies: SPEC-0029/AC-16
        text = (PLUGIN / "PRINCIPLES.md").read_text(encoding="utf-8")
        self.assertEqual(misplaced_rules(text, PRINCIPLES), [])

    def test_the_points_of_the_claude_block_are_present(self):
        # verifies: SPEC-0029/AC-16
        text = (PLUGIN / "templates/claude-block.md").read_text(encoding="utf-8")
        self.assertEqual(lost_from_block(text, CLAUDE_BLOCK), [])

    def test_every_skill_and_agent_keeps_its_trigger_in_the_description(self):
        # verifies: SPEC-0029/AC-16
        files = description_files()
        self.assertEqual(sorted(files), sorted(TRIGGERS), "a skill or agent without an entry in TRIGGERS, or an entry without file")
        for name, path in files.items():
            with self.subTest(piece=name):
                self.assertIn(TRIGGERS[name], description(path))


class LostRuleIsDetectedTests(unittest.TestCase):
    """The inventory fails when a rule is dropped or loses its mark, not only when a file is missing."""

    def test_a_removed_rule_of_principles_is_reported(self):
        # verifies: SPEC-0029/FM-05
        text = (PLUGIN / "PRINCIPLES.md").read_text(encoding="utf-8")
        kept = "\n".join(ln for ln in text.splitlines() if "**Idempotencia.**" not in ln)
        self.assertEqual(lost_from_principles(kept, PRINCIPLES), ["§2 [criterio **Idempotencia.**"])

    def test_a_rule_that_loses_its_enforcement_mark_is_reported(self):
        # verifies: SPEC-0029/FM-05
        text = (PLUGIN / "PRINCIPLES.md").read_text(encoding="utf-8")
        marked = text.replace("DEBEN ser únicos y toda referencia DEBE apuntar a un ID definido. [script]",
                              "DEBEN ser únicos y toda referencia DEBE apuntar a un ID definido.")
        self.assertEqual(lost_from_principles(marked, PRINCIPLES), ["§1 [script Los IDs DEBEN ser únicos"])

    def test_a_removed_convention_or_stop_of_core_is_reported(self):
        # verifies: SPEC-0029/FM-05
        text = (PLUGIN / "context/core.md").read_text(encoding="utf-8")
        without = text.replace("Artefactos de trabajo en `.work/`", "").replace("un gate falla tres veces seguidas por la misma causa", "")
        blocks = core_blocks(without)
        self.assertEqual(lost_from_block(blocks["conventions"], CORE["conventions"]), ["Artefactos de trabajo en `.work/`"])
        self.assertEqual(lost_from_block(blocks["stops"], CORE["stops"]),
                         ["un gate falla tres veces seguidas por la misma causa"])

    def test_a_rule_that_a_phase_does_not_print_is_reported(self):
        # verifies: SPEC-0029/FM-05
        text = (PLUGIN / "PRINCIPLES.md").read_text(encoding="utf-8")
        marked = text.replace("DEBE dar el mismo resultado al repetirse. [criterio]", "DEBE dar el mismo resultado al repetirse. [script]")
        self.assertEqual(misplaced_rules(marked, {2: [("**Idempotencia.**", CRITERION)]}), ["§2 no se imprime: **Idempotencia.**"])

    def test_a_tool_that_stops_rejecting_and_a_phase_that_stops_printing_are_reported(self):
        # verifies: SPEC-0029/FM-05
        homes = [(TOOL, "guard.py", "una frase que el guard ya no dice", "a rule of a tool"),
                 (PHASE, ("git",), "una regla que ninguna fase imprime", "a rule of a phase")]
        with unittest.mock.patch.object(sys.modules[__name__], "HOMES", homes):
            lost = lost_homes()
        self.assertEqual(len(lost), 2)
        self.assertIn("a rule of a tool", lost[0])
        self.assertIn("a rule of a phase", lost[1])


if __name__ == "__main__":
    unittest.main()
