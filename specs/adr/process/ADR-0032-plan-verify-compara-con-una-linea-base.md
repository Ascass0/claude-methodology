# ADR-0032 · `plan verify` compara con una línea base

- Estado: aceptado
- Enmienda a: [ADR-0001](ADR-0001-plan-y-manifiesto-verificados.md) (decisión 3)
- Fecha: 2026-12-02
- Categoría: process
- Formato: compacto

## Contexto

- Registra a posteriori una decisión ya implementada en `99f69ed`: el ADR se escribió al cerrar la rama, tras su revisión, sin reescribir commits.
- [ADR-0001](ADR-0001-plan-y-manifiesto-verificados.md) decisión 3 comparaba los manifiestos con los cambios del árbol «respecto a HEAD», así que una oleada nueva exigía confirmar la anterior.
- Eso empuja a un commit por oleada y contradice [ADR-0031](ADR-0031-los-commits-se-hacen-al-terminar-el-desarrollo.md).
- Hace falta un punto de referencia que no deje rastro en la historia.

## Decisión

1. `mth plan begin SPEC-NNNN --wave N` DEBE guardar en `.work/plans/.baseline-SPEC-NNNN-wN.json` el hash de cada fichero que difiere de `HEAD`. La acción forma parte de la CLI. [script: `mthlib/plan.py`, `mthlib/cli.py`]
2. `plan verify` DEBE contar como cambiado lo que difiere de esa línea base; sin ella, lo que difiere de `HEAD` (la decisión 3 de ADR-0001 se mantiene para ese caso). [script]
3. Una línea base ilegible o con otra forma DEBE rechazarse con la pista de regenerarla; NO DEBE ignorarse. [script]
4. La línea base es local y no se versiona; solo reduce lo que se atribuye a la oleada. [criterio]

## Rechazado

- Guardar la línea base en git (stash, rama o commit): deja rastro en la historia o se pierde con una limpieza.
- Un snapshot completo del árbol: pesa y no hace falta; basta lo que difiere de `HEAD`.
- Mantener `HEAD` y commitear por oleada: es el problema.

## Consecuencias

- **+** Las oleadas se verifican sin confirmar; el flujo anterior sigue valiendo.
- **−** Un comando más, y un fichero local por oleada.
- **riesgo** Una línea base vieja oculta cambios → `begin` la sustituye y `verify` falla con una ilegible.

## Impone

- [script] `plugins/methodology/scripts/mthlib/plan.py`; [criterio] `revisor-fallos` comprueba que el caso sin línea base sea el de `HEAD`.
