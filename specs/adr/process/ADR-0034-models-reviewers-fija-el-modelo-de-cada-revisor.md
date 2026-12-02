# ADR-0034 · `models.reviewers` fija el modelo de cada revisor

- Estado: aceptado
- Fecha: 2026-12-02
- Categoría: process
- Formato: compacto

## Contexto

- Registra a posteriori una decisión ya implementada en `e5e27f2`: el ADR se escribió al cerrar la rama, tras su revisión, sin reescribir commits.
- [SPEC-0002](../../features/SPEC-0002-niveles-de-modelo.md): todos los revisores usan `models.review`; el `model_hint` del catálogo solo se muestra en `mth agents list`.
- Una ronda de revisión cuesta 49-63 mil tokens de contexto por revisor y se paga en cada rama: el modelo por revisor es la palanca que queda sin reducir lo que se revisa.
- Añadir una clave cambia el esquema de `.claude/methodology.toml`.

## Decisión

1. `[models.reviewers]` DEBE ser una tabla opcional `<agente> = "<alias>"`; cada agente DEBE estar en `review.agents` y cada alias en `models.ladder`. [script: `mthlib/config.py`]
2. El modelo de un revisor DEBE ser el de `models.reviewers` si lo tiene y `models.review` si no; sin la tabla nada cambia. [script, skill `mth-review`]
3. `model_hint` NO DEBE fijar el modelo: sigue siendo informativo, para no cambiar los costes por defecto. [criterio]
4. `mth update` DEBE tratarlo como cualquier clave nueva del esquema: el detector genérico de configuración avisa de la brecha. [script]

## Rechazado

- Usar `model_hint` como modelo: cambia el coste de todos los repos sin que lo decidan.
- Un modelo por defecto distinto por revisor en `DEFAULTS`: oculta una decisión de coste en el código.
- Una clave por revisor (`models.review_seguridad`): no escala a revisores propios del repo.

## Consecuencias

- **+** Un repo puede subir solo seguridad y ADR a un modelo mayor o bajar los demás.
- **−** Una clave más en el esquema.
- **riesgo** Una clave con un agente que ya no existe → la configuración se rechaza nombrándola.

## Impone

- [script] `plugins/methodology/scripts/mthlib/config.py` y la skill `mth-review`; [criterio] `revisor-adr` comprueba que `model_hint` siga siendo informativo.
