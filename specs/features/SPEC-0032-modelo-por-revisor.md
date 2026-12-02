# SPEC-0032 · Modelo por revisor

- Estado: aprobada
- Fecha: 2026-12-02
- Formato: compacto
- ADRs: [ADR-0034](../adr/process/ADR-0034-models-reviewers-fija-el-modelo-de-cada-revisor.md)
- Sustituye a: —
- Seguridad: ninguna

## Contexto

- Todos los revisores se lanzan con `models.review`. Cada agente del catálogo declara un `model_hint` (`opus` en `revisor-seguridad` y `revisor-adr`, `sonnet` en los demás) que solo se muestra en `mth agents list`.
- Un revisor cuesta 49-63 mil tokens de contexto por ronda y la primera ronda se paga en cada rama: elegir el modelo por revisor es la palanca que queda sobre ese coste, sin reducir qué se revisa.
- Ver [SPEC-0002](SPEC-0002-niveles-de-modelo.md): `models.review` es el nivel de los revisores.

## Objetivo

- Un repo puede fijar el modelo de cada revisor sin cambiar el de los demás.
- Sin configurarlo, nada cambia.

## Fuera de alcance

- Que `model_hint` fije el modelo: sigue siendo informativo.
- Modelos por tarea del plan o del documentador.

## Comportamiento

- `[models.reviewers]` (opcional): tabla `<agente> = "<alias>"`. Cada agente DEBE figurar en `review.agents` y cada alias en `models.ladder`.
- El modelo de un revisor es el de `models.reviewers` si lo tiene y `models.review` si no.
- `mth models` mantiene la línea «Revisores: <alias>» y, si hay entradas en `models.reviewers`, añade una línea `  <agente>: <alias>` por cada una.
- La skill `mth-review` lanza cada revisor con el modelo que `mth models` indica para él.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | `models.reviewers` nombra un agente que no está en `review.agents` | La configuración se rechaza nombrando la clave | AC-02 |
| FM-02 | El alias no está en `models.ladder` | La configuración se rechaza nombrando la clave | AC-02 |
| FM-03 | `models.reviewers` no es una tabla de textos | La configuración se rechaza | AC-02 |

## Criterios de aceptación

- **AC-01**: CUANDO `models.reviewers` fija un alias para un agente de `review.agents`, `mth models` DEBE mostrar ese agente con ese alias, y los demás siguen con `models.review`.
- **AC-02**: SI `models.reviewers` nombra un agente fuera de `review.agents`, un alias fuera de `models.ladder` o no es una tabla de textos, ENTONCES `mth` DEBE rechazar la configuración con un error que nombra la clave.
- **AC-03**: SI `models.reviewers` no está, ENTONCES `mth models` DEBE dar la misma salida que antes de esta spec.
- **AC-04**: `mth-review` DEBE indicar que cada revisor se lanza con el modelo que `mth models` muestra para él.
