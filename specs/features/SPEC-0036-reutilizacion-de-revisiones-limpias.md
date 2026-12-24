# SPEC-0036 · Reutilización de revisiones limpias

- Estado: implementada
- Fecha: 2026-12-03
- Formato: compacto
- Modificada por: [SPEC-0038](SPEC-0038-verificar-antes-de-commitear.md) (huella sobre el árbol de trabajo)
- ADRs: [ADR-0037](../adr/process/ADR-0037-reutilizacion-de-revisiones-por-huella-del-diff.md), [ADR-0009](../adr/process/ADR-0009-el-numero-de-bloqueantes-lo-calcula-mth.md)
- Sustituye a: —
- Seguridad: entrada externa

## Contexto

- Hoy una revisión solo vale para el commit sobre el que se registró. Esta spec la hace valer también para otro commit de la misma rama cuando lo que la rama aporta es idéntico ([ADR-0037](../adr/process/ADR-0037-reutilizacion-de-revisiones-por-huella-del-diff.md)).

## Objetivo

1. `mth review record` guarda la huella de lo que aporta la rama.
2. `mth integrate`, `mth hotfix finish` y `mth review status` aceptan un registro limpio de otro commit de la rama con la misma huella.
3. La reutilización se ve en el estado, en el PR y en la traza.

## Fuera de alcance

- Cambiar el formato del informe, la línea `BLOQUEANTES: <n>` o su recuento.
- Cambiar qué revisores se exigen (`review.required`, `review.paths`).
- Migrar registros anteriores sin huella.

## Comportamiento

- **Huella.** sha256 de `git diff --raw -z --no-abbrev --no-renames <base>...HEAD`, con `<base>` el destino remoto de la rama. Se calcula al registrar y al comprobar.
- **Reutilizar.** Para cada revisor exigido, `mth` busca primero su registro del HEAD actual; si existe, es el que vale (aprobado o no). Si no existe, vale el registro más reciente de la misma rama sobre otro commit que sea `ok`, tenga 0 bloqueantes y la misma huella.
- **Nunca se reutiliza** un registro sin huella, fallido, con bloqueantes, de otra rama, ni cuando no se puede calcular la huella actual (git falla, tarda o el resultado supera 16 MiB): entonces se exige revisión nueva y se dice por qué.
- **Visibilidad.** `mth review status` escribe «reutilizada de <sha8>» junto al revisor; el cuerpo del PR lo marca igual; `mth integrate` emite el evento de traza `review.reused` por cada reutilización.
- La lectura de git es acotada: tiempo máximo, sin bloqueos opcionales y con límite de tamaño.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Registro anterior sin huella | No se reutiliza; falta la revisión | AC-03 |
| FM-02 | Registro fallido o con bloqueantes | No se reutiliza | AC-03 |
| FM-03 | Git falla o tarda al calcular la huella | No se reutiliza nada; se dice el motivo | AC-04 |
| FM-04 | Diff mayor que el límite | No se reutiliza nada; se dice el motivo | AC-04 |
| FM-05 | Registro del HEAD actual con bloqueantes y otro limpio con la misma huella | Vale el del HEAD actual: bloquea | AC-02 |
| FM-06 | `development` cambia un fichero que la rama también toca | La huella cambia; revisión nueva | AC-05 |
| FM-07 | El mensaje de un commit cambia pero no lo aportado | La huella no cambia; se reutiliza | AC-05 |

## Criterios de aceptación

- **AC-01**: `mth review record` DEBE guardar la huella de lo que aporta la rama junto al registro.
- **AC-02**: `mth integrate` DEBE aceptar el registro limpio de otro commit de la misma rama cuando su huella es igual a la actual, y DEBE preferir siempre un registro del HEAD actual, aunque tenga bloqueantes.
- **AC-03**: NO DEBE reutilizarse un registro sin huella, fallido o con bloqueantes, ni uno de otra rama.
- **AC-04** [SEG]: SI no se puede calcular la huella (git falla, tarda o el diff supera el límite), ENTONCES NO DEBE reutilizarse ningún registro y la integración DEBE exigir revisión nueva diciendo el motivo.
- **AC-05**: La huella DEBE ser igual tras un merge de `development` o una enmienda de mensaje que no cambian lo que aporta la rama, y distinta si cambia un fichero de la rama o uno que `development` también cambió.
- **AC-06**: `mth review status` DEBE marcar cada revisión reutilizada con el commit de origen, el cuerpo del PR DEBE marcarla igual y `mth integrate` DEBE emitir el evento `review.reused` por cada una.
- **AC-07**: `mth hotfix finish` DEBE aplicar la misma regla que `mth integrate`.
- **AC-08**: PRINCIPLES §10 y la skill `mth-review` DEBEN describir que un cambio en lo que aporta la rama invalida la revisión y que un commit que no lo cambia no.

## Notas

- Un cambio solo en `changes/` invalida: el fragmento forma parte de lo que la rama aporta y lo comprueba el verificador.
