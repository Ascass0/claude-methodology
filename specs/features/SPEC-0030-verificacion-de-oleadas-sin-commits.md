# SPEC-0030 · Verificación de oleadas sin commits

- Estado: aprobada
- Fecha: 2026-12-02
- Formato: compacto
- ADRs: [ADR-0031](../adr/process/ADR-0031-los-commits-se-hacen-al-terminar-el-desarrollo.md), [ADR-0032](../adr/process/ADR-0032-plan-verify-compara-con-una-linea-base.md)
- Sustituye a: —
- Modificada por: [SPEC-0037](SPEC-0037-planes-en-dos-niveles.md) (las tareas pueden ser las de un plan de rama)
- Seguridad: ninguna

## Contexto

- `mth plan verify` da por cambiado todo lo que difiere de `HEAD`, así que una oleada nueva exige confirmar la anterior. Eso empuja a un commit por oleada y por arreglo, y la rama queda con commits atómicos que luego hay que rehacer.
- Los commits son historia de la rama: deben agrupar por tema al final, con todo desarrollado y probado (PRINCIPLES §9).

## Objetivo

- Una feature con varias oleadas se verifica sin confirmar nada entre ellas.
- Sin línea base, `plan verify` se comporta como hasta ahora.

## Fuera de alcance

- Cambiar los manifiestos, las reglas de la oleada o las métricas de `plan.task`.
- Guardar la línea base en git (rama, stash o commit): no deja rastro en la historia.

## Comportamiento

- `mth plan begin SPEC-NNNN --wave N`: guarda en `.work/plans/` la línea base de la oleada: por cada fichero que difiere de `HEAD` (modificado, borrado, renombrado o nuevo no ignorado), el hash de su contenido, o «borrado».
- Repetir `begin` para la misma spec y oleada sustituye la línea base.
- `mth plan verify SPEC-NNNN --wave N`, si existe la línea base de esa oleada: un fichero cuenta como cambiado si su estado actual difiere del de la línea base; un fichero que no figura en ella se compara con `HEAD`.
- Sin línea base de esa oleada, `verify` cuenta como cambiado lo que difiere de `HEAD`.
- La línea base es local, no se versiona y no es una entrada de confianza: solo reduce lo que `verify` atribuye a la oleada.
- La skill `mth-develop` lanza `mth plan begin` antes de cada oleada y no manda confirmar entre oleadas.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | La línea base no es JSON válido o no tiene la forma esperada | `verify` falla nombrando el fichero y cómo regenerarla con `begin`; no la ignora | AC-05 |
| FM-02 | `begin` o `verify` sin `--wave`, o con una oleada que el plan no tiene | Error que lo dice; no se escribe nada | AC-06 |
| FM-03 | Un fichero cambia de contenido y vuelve al original durante la oleada | No cuenta como cambiado | AC-02 |
| FM-04 | Un fichero que difiere de `HEAD` no se puede leer al hacer `begin` | Error que nombra el fichero y cómo resolverlo; no se escribe la línea base | AC-01 |

## Criterios de aceptación

- **AC-01**: CUANDO se ejecuta `mth plan begin` sobre una oleada del plan, `mth` DEBE guardar la línea base con el hash de cada fichero que difiere de `HEAD`.
- **AC-02**: CUANDO existe la línea base de la oleada, `plan verify` DEBE contar como cambiados solo los ficheros cuyo estado difiere del de la línea base, y NO DEBE contar los que ya cambiaron antes de `begin`.
- **AC-03**: CUANDO un fichero se crea, se modifica o se borra después de `begin`, `plan verify` DEBE contarlo como cambiado.
- **AC-04**: SI no existe la línea base de la oleada, ENTONCES `plan verify` DEBE contar como cambiado lo que difiere de `HEAD`.
- **AC-05**: SI la línea base no es válida, ENTONCES `plan verify` DEBE fallar nombrándola e indicando `plan begin`, sin continuar con `HEAD`.
- **AC-06**: SI `plan begin` no recibe `--wave` o la oleada no existe en el plan, ENTONCES `mth` DEBE fallar sin escribir ninguna línea base.
- **AC-07**: CUANDO se repite `plan begin` para la misma oleada, `mth` DEBE sustituir la línea base anterior.
- **AC-08**: `mth-develop` DEBE indicar `mth plan begin` antes de cada oleada y NO DEBE ordenar confirmar entre oleadas.
