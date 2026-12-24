---
name: mth-spec
description: Crea y mantiene specs (qué se construye y cómo se acepta) y ADR (por qué se decide) con numeración, plantilla y estados correctos. Úsala antes de implementar una feature sin spec, ante una decisión estructural, al cambiar el estado de una spec o ADR, o si la implementación revela que la spec estaba mal.
---

# Specs y ADRs

`mth` es el comando del contexto de sesión (`$MTH`). Escribe en español.

Principios: `mth principles planificar documentar` antes de empezar.

## Crear

- Spec: `mth doc spec --title "Título"` → `specs/features/SPEC-NNNN-titulo.md`
- ADR: `mth doc adr --title "Título" --category <categoría>` → `specs/adr/<categoría>/ADR-NNNN-titulo.md`

La spec de una feature se escribe dentro de su rama `feat/` (primer commit de la rama): si el fragmento de changelog aún no tiene refs, `mth` le añade el ID automáticamente. Nunca numeres a mano. Si dos ramas crean el mismo número en paralelo, `mth trace` lo detecta tras `mth sync`: renumera el tuyo y actualiza sus referencias.

## Contenido de una spec

Plantillas en formato compacto (`- Formato: compacto`): una regla por línea, tablas en lugar de párrafos, referencias por ID, sin introducción ni resumen final. `mth trace` valida el formato; los documentos sin la marca no se validan.

- **Criterios de aceptación** `- **AC-01**: …` en EARS, una línea cada uno y verificable por un test automático: `CUANDO <disparador>, <sistema> DEBE …` · `SI <condición>, ENTONCES <sistema> DEBE …` · `MIENTRAS <estado>, <sistema> DEBE …` · `<sistema> DEBE …`. Si no se puede automatizar, reformúlalo.
- **Seguridad** (cabecera opcional): `- Seguridad: ninguna` o la lista de superficies que toca la feature (`entrada externa`, `autenticación`, `datos sensibles`). Con superficie, al menos un AC de seguridad con la etiqueta tras el ID, `- **AC-03** [SEG]: SI la entrada no es válida, ENTONCES el sistema DEBE rechazarla.`, con su test; `mth trace` lo exige. En inglés `- Security:` y `[SEC]`. Decídela antes de escribir código.
- **Modos de fallo**: tabla `| ID | Causa | Respuesta | Cubierto por |` con `FM-NN` únicos (referencia: `SPEC-NNNN/FM-NN`). Cada fila genera al menos un test.
- **Fuera de alcance** explícito: evita que la feature crezca.
- Enlaza los ADR que la justifican (`ADR-NNNN`).
- Sin reparto de tareas: va en el plan local de cada rama (skill `mth-develop`). Una spec antigua que conserve `## Plan de trabajo` sigue validándose.

## Contenido de un ADR

Campos fijos: `Contexto` (pocas líneas), `Decisión` (numerada, con DEBE / NO DEBE), `Rechazado` (`alternativa: motivo`), `Consecuencias` (`+` / `−` / `riesgo`), `Impone` (`[script]`, `[hook]` o `[criterio]` y dónde). Se recorta prosa, no razonamiento.

## Estados

| Documento | Transición | Cuándo |
|---|---|---|
| Spec | borrador → aprobada | Coherente con principios y ADR vigentes; AC verificables |
| Spec | aprobada → implementada | Al cerrar la feature: todos los AC tienen test (`mth trace` lo exige) |
| Spec | → sustituida | Otra spec la reemplaza: indícalo en "Sustituye a" de la nueva |
| ADR | propuesto → aceptado | Antes de implementar la decisión |
| ADR | → sustituido por ADR-NNNN / obsoleto | Nunca se borra un ADR |

Si la implementación demuestra que la spec estaba mal, corrige primero la spec (explicando el motivo en el commit) y después el código. Nunca al revés.

## Commit

Las specs y ADR se commitean en su propio commit temático: `docs(spec): …` o `docs(adr): …` con `Refs:` al propio ID.
