# ADR-0031 · Los commits se hacen al terminar el desarrollo

- Estado: aceptado
- Fecha: 2026-12-02
- Categoría: process
- Formato: compacto

## Contexto

- Registra a posteriori una decisión ya implementada en `262606b`: el ADR se escribió al cerrar la rama, tras su revisión, sin reescribir commits.
- PRINCIPLES §9 pide commits temáticos, pero las skills mandaban commitear «al cerrar cada oleada» y «durante el trabajo»: cada tarea y cada arreglo mínimo acababa en su commit y la historia salía atómica.
- Un commit temático agrupa por relación, no por momento: solo se puede decidir con el cambio entero desarrollado, probado y documentado.
- `mth plan verify` comparaba con `HEAD`, lo que obligaba a confirmar cada oleada ([ADR-0032](ADR-0032-plan-verify-compara-con-una-linea-base.md) lo evita).

## Decisión

1. Los commits DEBEN hacerse cuando el cambio está desarrollado, probado, documentado y con los gates en verde, y agruparse por tema. [criterio: `mth-commit`, `mth-develop`]
2. Un fallo que aparece antes de commitear DEBE corregirse en el árbol y entrar en el commit de su tema; NO DEBE generar un commit propio. [criterio]
3. Un commit DEBE tener una sola razón de existir: podría revertirse solo dejando la build en verde. Van aparte la spec o el ADR, un refactor sin cambio de comportamiento, cada comportamiento nuevo o corregido, las herramientas auxiliares y las plantillas versionadas del catálogo. [criterio: quien commitea, guiado por `mth-commit`]
4. PRINCIPLES §9 DEBE recoger «Se commitea al terminar» y «Una razón de existir». [criterio]

Modificado por [ADR-0039](ADR-0039-verificar-antes-de-commitear.md) (punto 1): `mth` impone verificar antes de commitear.

## Rechazado

- Commit por tarea o por oleada: da una historia que no se lee ni se revierte por temas.
- Reescribir la historia al final con `git reset --soft` como paso habitual: es un parche del proceso, no su diseño, y con la línea base de oleadas deja de hacer falta. Reagrupar commits locales aún sin subir, como corrección puntual, sigue siendo válido (§9 solo prohíbe reescribir historia compartida).
- Un solo commit por rama: junta temas distintos y pierde la revertibilidad.

## Consecuencias

- **+** Historia legible y revertible por tema.
- **−** El árbol acumula cambios hasta el final: un descuido pierde más trabajo, y los gates por commit corren al final.
- **riesgo** «Un tema» es una decisión de criterio y puede volver a degenerar en un commit por rama → hoy lo guía la skill `mth-commit` con la prueba de la revertibilidad; una comprobación mecánica en `mth integrate` queda para una versión posterior.

## Impone

- [criterio] PRINCIPLES §9 recoge las reglas y la skill `mth-commit` guía la agrupación; ningún revisor ni script comprueba todavía la agrupación (trabajo de una versión posterior); [script] el formato lo valida `mth commit` y el hook `commit-msg`.

Modificado por [ADR-0036](ADR-0036-gobierno-de-la-agrupacion-de-commits.md): la comprobación mecánica que aquí se aplazaba pasa a ser un aviso no bloqueante en `mth integrate` y `mth review status`.
