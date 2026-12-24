# SPEC-0037 · Planes en dos niveles

- Estado: implementada
- Fecha: 2026-12-24
- Formato: compacto
- ADRs: [ADR-0038](../adr/process/ADR-0038-planes-en-dos-niveles.md)
- Sustituye a: —
- Modificada por: [SPEC-0040](SPEC-0040-objetivos-medibles-y-ejecucion-continua-del-plan.md) (objetivos en los planes)
- Seguridad: entrada externa

## Contexto

- Un solo plan acordado mezcla el objetivo con el detalle de implementación y no dice cómo se reparte una feature en ramas ([ADR-0038](../adr/process/ADR-0038-planes-en-dos-niveles.md)).

## Objetivo

1. La persona acuerda un plan general con el objetivo, las decisiones y las ramas previstas.
2. La IA escribe sin aprobación un plan por rama antes de empezarla.
3. Una feature siempre se desarrolla en una rama padre y ramas hijas, y la primera hija documenta.

## Fuera de alcance

- Compartir planes entre clones.
- Reescribir los planes anteriores o las specs que ya tienen `## Plan de trabajo`.

## Comportamiento

- **Plan general** (solo `feat/`): `.work/plans/PLAN-NNNN-<slug>.md`. Secciones: Idea, Decisiones acordadas, Fases, Agentes a instalar, Fuera de alcance, Riesgos, Preguntas abiertas, Registro de ejecución.
- **Plan de rama suelta** (`fix/`, `hotfix/`): `.work/plans/PLAN-NNNN-<slug>.md`, con las secciones del plan de rama y cabecera con estado.
- **Agentes a instalar:** solo se declaran en el plan general y se aprueban con él; un plan de rama usa los ya instalados.
- **Fases:** tabla `Fase | Rama hija | Objetivo | Completa cuando`. La fase 1 es una hija `docs-…`.
- El plan general NO describe tareas ni ficheros. Sus preguntas abiertas se resuelven con la persona en formulario antes de `mth plan agree`.
- **Plan de rama** (hija): `.work/plans/PLAN-NNNN-<slug>/NN-<tipo>-<slug>.md`. Secciones: Objetivo, Tareas, Pruebas, Commits previstos, Desviaciones. No tiene estado de aprobación.
- **Tareas:** tabla `Tarea | Oleada | Ficheros | Criterios | Modelo | Hecho cuando`.
- **Criterios de una tarea:** `B-NN` declarado en los Objetivos de la rama, `AC-NN`, `FM-NN` o `SPEC-NNNN/AC-NN`.
- **Filas de tareas:** `T-NN` único, «Hecho cuando» no vacío, sin ficheros solapados en una oleada y como máximo 50.
- **Clave de una oleada:** eventos y líneas base usan el nombre del plan de rama suelta, o `PLAN-NNNN-<plan de la hija>`.
- **Reparto entre agentes:** `mth plan check|begin|verify|model|stats` operan sobre las tareas del plan de rama; `stats --spec PLAN-NNNN` reúne las de todas sus ramas. Una spec nueva no lleva `## Plan de trabajo`.
- **`fix/` suelta:** plan escrito por la IA, sin `mth plan agree`.
- **`hotfix/`:** como hasta ahora, exige plan acordado.
- **`chore/`:** sin plan.
- **Padre:** no recibe commits propios, solo merges de sus hijas y `mth sync`.
- **Fragmento:** el de la `feat/` lo crea `mth branch` al crear la hija de documentación, que lo commitea; la padre nace sin cambios.
- **Transición:** estas reglas se aplican a las `feat/` cuyo plan general tiene la columna `Rama hija`; una rama con plan anterior conserva las reglas anteriores.
- **Repos adoptados:** `mth update` informa del cambio de flujo como brecha.
- **Ramas hijas:** solo bajo una `feat/`. `fix/`, `chore/` y `hotfix/` no tienen hijas.
- Ningún documento versionado, `Refs:` ni mensaje cita un `PLAN-NNNN`.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Hija sin plan de rama completo | No se crea la rama; dice qué falta | AC-03 |
| FM-02 | Otra hija antes de integrar la de documentación | No se crea la rama | AC-04 |
| FM-03 | Fase prevista sin integrar al cerrar la padre | No se integra la padre; lista las fases | AC-06 |
| FM-04 | Plan ilegible o mayor que el límite | Falla cerrado nombrando el fichero | AC-09 |
| FM-05 | Tabla de fases estropeada después de acordar el plan | No se crea la hija, ni se commitea ni integra la padre | AC-03, AC-06 |
| FM-06 | Ningún plan en curso lista la feature | No se crea la hija ni se commitea en la padre | AC-03, AC-11 |

## Criterios de aceptación

- **AC-01**: CUANDO se ejecuta `mth plan agree` sobre un plan general sin fase 1 de documentación, `mth` DEBE rechazarlo.
- **AC-02**: SI se ejecuta `mth branch feat` sin un plan general acordado, ENTONCES `mth` DEBE rechazarlo.
- **AC-03**: SI se crea una rama hija sin su plan de rama completo, ENTONCES `mth` DEBE rechazarlo.
- **AC-04**: MIENTRAS la hija de documentación no esté integrada en la padre, `mth` DEBE rechazar cualquier otra hija.
- **AC-05**: CUANDO se crea una `fix/` suelta con su plan de rama, `mth` DEBE crearla sin exigir `agree`.
- **AC-06**: SI una fase no está integrada ni descartada con motivo en el Registro de ejecución, ENTONCES `mth integrate` DEBE rechazar la padre.
- **AC-07**: SI se pide una hija de una rama que no es `feat/`, ENTONCES `mth` DEBE rechazarlo.
- **AC-08**: CUANDO una spec anterior conserva `## Plan de trabajo`, `mth trace` DEBE seguir validándolo.
- **AC-10**: CUANDO se crea la padre, `mth` DEBE dejar el árbol sin cambios, y al crear la hija de documentación DEBE crear en ella el fragmento.
- **AC-11**: SI se pide `mth commit` en una padre, ENTONCES `mth` DEBE rechazarlo, salvo para cerrar un merge de `mth sync`.
- **AC-12**: CUANDO se crea una `hotfix/`, `mth` DEBE exigir su plan de rama suelta acordado.
- **AC-13**: CUANDO se ejecuta `mth plan check`, `model`, `begin` o `verify` con un `PLAN-NNNN`, `mth` DEBE operar sobre las tareas del plan de la rama actual, y DEBE rechazar el de otro plan.
- **AC-14**: SI una fila de `Tareas` cita un objetivo que no existe, no dice cuándo está hecha o comparte ficheros con otra de su oleada, ENTONCES `mth` DEBE rechazarla.
- **AC-09** [SEG]: SI un plan es ilegible, supera el límite de tamaño o su nombre sale de `.work/plans/`, ENTONCES `mth` DEBE rechazarlo sin ejecutar su contenido.
