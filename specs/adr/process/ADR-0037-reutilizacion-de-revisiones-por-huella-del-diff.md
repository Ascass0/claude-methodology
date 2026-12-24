# ADR-0037 · Reutilización de revisiones por huella del diff

- Estado: aceptado
- Fecha: 2026-12-03
- Categoría: process
- Formato: compacto

## Contexto

- PRINCIPLES §10 fija que toda revisión se registra sobre el commit exacto y que un commit posterior la invalida; [ADR-0009](ADR-0009-el-numero-de-bloqueantes-lo-calcula-mth.md) fija que el recuento de bloqueantes lo calcula `mth`.
- Cada commit y cada `mth sync` que mergea `development` cambian el HEAD, aunque lo que aporta la rama sea lo mismo: en una rama hubo cuatro rondas de seis revisores.
- Lo que un revisor juzga es lo que la rama aporta frente a su base, no el identificador del commit.
- Parsimonia: no se añade ningún gate; se relaja una invalidación que hoy es más estricta de lo necesario, sin tocar el formato de los informes ni el recuento de bloqueantes.

## Decisión

1. Al registrar una revisión, `mth` DEBE guardar también la huella de lo que aporta la rama: el sha256 de `git diff --raw -z --no-abbrev --no-renames <base>...HEAD` (rutas, modos y blobs de ambos lados), con `<base>` el destino remoto de la rama.
2. `mth integrate`, `mth hotfix finish` y `mth review status` DEBEN aceptar el registro de un revisor hecho sobre otro commit de la misma rama cuando su huella es igual a la del HEAD actual, es decir, cuando la rama aporta exactamente lo mismo.
3. Solo se reutiliza un registro aprobado con 0 bloqueantes y con huella. Un registro sin huella, fallido o con bloqueantes NO DEBE reutilizarse, y un registro del HEAD actual, aprobado o no, tiene siempre prioridad.
4. El ámbito es el diff completo de la rama para todos los revisores: `review.paths` sigue decidiendo quién aplica, no qué se lee. Un cambio en `changes/` invalida; la definición del revisor no forma parte de la huella.
5. Si no se puede calcular la huella (git falla, tarda o el resultado supera el límite), NO DEBE reutilizarse nada y se exige revisión nueva; el fallo se dice, no se oculta.
6. La reutilización DEBE verse: `mth review status` y el cuerpo del PR marcan «reutilizada de <sha>» y se emite el evento de traza `review.reused`.
7. El cálculo vive en un módulo propio (`mthlib/reviewscope.py`), con lectura de git acotada (tiempo máximo, sin bloqueos opcionales, límite de tamaño); `review.py` decide qué registro vale y `flow.py` solo lo llama.

Modifica la parte de PRINCIPLES §10 que dice «un commit posterior la invalida»: pasa a «un cambio en lo que aporta la rama la invalida». El registro por commit y el cálculo de bloqueantes de [ADR-0009](ADR-0009-el-numero-de-bloqueantes-lo-calcula-mth.md) no cambian. Detalle en [SPEC-0036](../../features/SPEC-0036-reutilizacion-de-revisiones-limpias.md).

Modificado por [ADR-0039](ADR-0039-verificar-antes-de-commitear.md) (puntos 1 a 3): la huella de lo aportado se calcula sobre el árbol de trabajo.

## Rechazado

- Reutilizar por ancestros (el registro vale mientras su commit sea ancestro del HEAD): un merge de `development` o una reescritura lo rompen, y no dice si lo aportado cambió.
- Huella del texto del parche: depende de las opciones de diff del usuario y crece con las líneas.
- Acotar el ámbito por `review.paths`: un cambio fuera de las rutas de un revisor mantendría válida una revisión que no lo ha visto.
- Reutilizar entre ramas con la misma huella: un renombrado o una rama hermana heredarían revisiones.
- Incluir la definición del revisor en la huella: si la cambia la rama ya está en el diff; si la cambia `development`, se acepta el riesgo.

## Consecuencias

- **+** Un merge de `development` sin cambios en lo aportado, una enmienda de mensaje o una reordenación no obligan a repetir las seis revisiones.
- **−** Una pieza más en el registro de revisiones y una regla de PRINCIPLES que cambia.
- **riesgo** El revisor también lee contexto fuera del diff (código de `development` al que llama la rama) → una revisión reutilizada no lo ha visto; `mth integrate` repite tests, trazabilidad y CI sobre el HEAD real, y si `development` cambia un fichero que la rama también toca, la huella cambia.
- **riesgo** Una huella inestable da un falso «pendiente» → es el lado seguro; la huella usa la forma `--raw`, que no depende de la configuración de diff.
- **riesgo** Los registros anteriores no tienen huella → no se reutilizan; la primera rama tras actualizar hace una ronda completa.

## Impone

- [script] `mthlib/reviewscope.py` (huella), `mthlib/review.py` (registro con huella y regla de reutilización), `mth integrate`, `mth hotfix finish` y `mth review status`.
- [criterio] PRINCIPLES §10 y la skill `mth-review`; `revisor-adr` comprueba que la regla de reutilización no se amplía sin ADR.
