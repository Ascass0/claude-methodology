# ADR-0038 · Planes en dos niveles

- Estado: aceptado
- Fecha: 2026-12-24
- Categoría: process
- Formato: compacto

## Contexto

- [ADR-0021](ADR-0021-planes-acordados-antes-de-desarrollar.md) da un solo plan por idea, con tareas y ficheros, que la persona aprueba entero.
- La persona quiere decidir el objetivo, no cómo se escribe en código.
- Las ramas hijas eran opcionales y heredaban el plan de la padre.

## Decisión

1. El plan general DEBE fijar objetivo, decisiones y ramas previstas; NO DEBE describir tareas ni ficheros. En una `feat/` es el único que se acuerda con la persona y el único que le hace preguntas.
2. Cada rama DEBE tener un plan de rama que la IA escribe justo antes de empezarla, sin aprobación. Si obliga a cambiar el objetivo o una decisión del general, DEBE volverse a la persona.
3. Una `feat/` DEBE desarrollarse en ramas hijas, y la primera DEBE ser de documentación (specs, ADR y docs), integrada antes de crear otra.
4. Las correcciones pequeñas DEBEN ir en una `fix/` suelta, sin padre ni hijas, con plan de rama y sin aprobación. `hotfix/` mantiene el plan acordado.
5. El reparto de tareas entre agentes DEBE ir en el plan de rama, no en la spec.
6. Todos los planes son locales y ningún documento versionado los cita.

Modifica ADR-0021 (puntos 1, 2, 3, 4, 7 y 9) y ADR-0001 (punto 1). Detalle en [SPEC-0037](../../features/SPEC-0037-planes-en-dos-niveles.md).

- ADR-0021 punto 2: `agree` valida según el formato (general o de rama suelta).
- ADR-0021 punto 9: los agentes a instalar se declaran y aprueban en el plan general.

Modificado por [ADR-0041](ADR-0041-objetivos-medibles-y-ejecucion-continua-del-plan.md) (formato de los planes).

Modifica PRINCIPLES:

- §9 «Ramas»: «Una feature PUEDE tener hijas» pasa a «Una feature DEBE desarrollarse en hijas; la primera, de documentación».

## Rechazado

- Aprobar cada plan de rama: detiene el desarrollo por decisiones de implementación.
- Escribir todos los planes de rama al principio: lo aprendido en una rama cambia la siguiente.
- Ramas hijas opcionales: dos formas de desarrollar una feature.

## Consecuencias

- **+** La persona decide una vez y sobre el objetivo.
- **−** Más ramas y más planes, también en features pequeñas.
- **−** El reparto deja de estar versionado y revisable.
- **riesgo** Un plan de rama se desvía del general sin que nadie lo vea → se anota en el Registro de ejecución y `verificador` compara el conjunto con el plan.

## Impone

- [script] `mthlib/plans.py`, `mthlib/plan.py`, `mthlib/flow.py`.
- [criterio] PRINCIPLES §9; skills `mth-plan`, `mth-branch`, `mth-develop`; agente `planificador`.
