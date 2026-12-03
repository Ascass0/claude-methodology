# ADR-0036 · Gobierno de la agrupación de commits

- Estado: aceptado
- Fecha: 2026-12-03
- Categoría: process
- Formato: compacto

## Contexto

- [ADR-0031](ADR-0031-los-commits-se-hacen-al-terminar-el-desarrollo.md) fijó que los commits son temáticos y se hacen al terminar, pero dejó la agrupación como criterio sin comprobación: «una comprobación mecánica en `mth integrate` queda para una versión posterior».
- Sin ayuda, cambios de naturaleza distinta (spec o ADR, refactor, comportamiento, plantillas del catálogo) acaban en un mismo commit, y no se pueden revertir por separado.
- Una herramienta que «entienda» el contenido sería otro agente heurístico y no reproducible; lo determinista son las rutas, los tipos de fichero, las estadísticas del diff y el historial.
- Parsimonia: los avisos son evidencia para la revisión, no un gate nuevo.

## Decisión

1. La regla de agrupación DEBE escribirse como procedimiento en PRINCIPLES §9 y aplicarlo la skill `mth-commit`: terminar y pasar los gates; listar todo lo pendiente; clasificarlo; formar temas; un commit por tema; comprobar que cada commit se revierte solo con la build en verde; tras la revisión, aplicar todos los hallazgos y reagrupar cada corrección en el commit de su tema; reestructurar los commits locales sin publicar antes de integrar. «Un commit por tema» es una unidad funcional y reversible, no un fichero por commit.
2. `mth commit --groups` DEBE inspeccionar lo pendiente con señales objetivas (ruta, tipo de fichero, líneas añadidas y borradas, nombres, `verifies:`) y proponer grupos con sus ficheros. NO DEBE hacer commits, cambiar el índice ni clasificar semánticamente: separar refactor de comportamiento es criterio de quien commitea. Su salida DEBE ser idéntica para el mismo estado del árbol.
3. `mth integrate` DEBE avisar, sin bloquear nunca, de dos señales heurísticas: un commit que mezcla spec o ADR con implementación (código, herramientas o plantillas del catálogo), y un commit pequeño que solo modifica ficheros que ya tocó otro commit de la misma rama.
4. Los avisos DEBEN llegar a los revisores de diseño y parsimonia con el resto de lo que reciben (`mth review status` y el encargo de `mth-review`). NO DEBE añadirse ningún gate obligatorio.
5. La lógica pura DEBE vivir en un módulo propio (`mthlib/grouping.py`) y la lectura de git en otro (`mthlib/groupingio.py`, acotada y de solo lectura); `commits.py` sigue validando el formato del mensaje y `flow.py` solo los llama. Un problema al calcular los avisos NO DEBE detener `integrate` ni `review status`: se degrada a un aviso.

Modifica ADR-0031 (Consecuencias, «riesgo»; Impone): la comprobación mecánica que aplazaba pasa a ser un aviso no bloqueante. Detalle en [SPEC-0035](../../features/SPEC-0035-gobierno-de-la-agrupacion-de-commits.md).

## Rechazado

- Gate bloqueante de agrupación: una heurística convertida en regla genera falsos positivos y empuja a esquivarla.
- Clasificador semántico (con un modelo) en `--groups`: no reproducible y duplica el juicio de la revisión.
- Validarlo en el hook `commit-msg`: ve un commit cada vez y no el conjunto de la rama.
- Un commit por fichero o por tarea: es la deriva atómica que ADR-0031 corrige.

## Consecuencias

- **+** La agrupación se enseña con ejemplos reales y se inspecciona con evidencia reproducible; los revisores reciben las señales.
- **−** Una heurística más que mantener; los umbrales son una decisión de criterio.
- **riesgo** Falsos positivos o negativos de las señales → nunca bloquean, se excluyen casos obvios (merges, versiones, fragmentos) y los revisores deciden.
- **riesgo** `--groups` agrupa refactor y comportamiento en «código» → lo dice su salida y lo cubre la skill.

## Impone

- [script] `mthlib/grouping.py` (clasificación, grupos y avisos) y `mthlib/groupingio.py` (lectura de git), `mth commit --groups`, avisos en `mth integrate` y `mth review status`.
- [criterio] PRINCIPLES §9 y la skill `mth-commit` (procedimiento y guía); `revisor-diseno` y `revisor-parsimonia` consideran los avisos.
