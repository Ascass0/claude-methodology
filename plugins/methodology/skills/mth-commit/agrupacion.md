# Cómo agrupar commits: criterio y dos casos reales

Guía de la skill `mth-commit` (el procedimiento está en PRINCIPLES §9). Enseña el criterio; no es una receta por nombres de fichero.

## El criterio

Un commit es **una unidad funcional y reversible**: se puede revertir solo y la build sigue en verde. No es un fichero por commit ni un volcado de todo.

| Va aparte | Va junto |
|---|---|
| La spec o el ADR | El código de un comportamiento, sus tests, su documentación y su fragmento de changelog |
| Un refactor sin cambio de comportamiento | Las ediciones de otros documentos que solo existen por ese ADR |
| Cada comportamiento nuevo o corregido | |
| Las herramientas auxiliares | |
| Las plantillas versionadas del catálogo | |

`mth commit --groups` ayuda con evidencia reproducible: clasifica por ruta, enlaza tests con su módulo (por nombre) y con su spec (`verifies:`) y muestra las líneas de cada fichero. No lee el significado de los cambios: separar un refactor de un arreglo dentro de un mismo fichero se decide leyendo el diff.

## Caso A · `fix(agent-guard)`: 8 ficheros en un commit

Estado original (`69c6833`, un solo commit):

```
README.md · changes/fix-agent-guard-operators.md · docs/catalogo-de-agentes.md
plugins/methodology/catalog/respondedor-incidencias/{guard.toml,meta.toml}
plugins/methodology/scripts/mthlib/{agent_guard.py,catalog.py}
tests/test_agent_guard_quotes.py        (8 ficheros, +256 −39)
```

Lo que propone `mth commit --groups` sobre esos cambios pendientes:

```
Grupo 1 · catálogo (2 ficheros, +7 −5)    guard.toml, meta.toml
Grupo 2 · código (6 ficheros, +249 −34)   README, fragmento, docs, agent_guard.py, catalog.py, tests
Relaciones: tests/test_agent_guard_quotes.py → la spec que cita en `verifies:`
Commits sugeridos: 2
```

La herramienta ve dos grupos porque no distingue refactor de comportamiento. Leyendo el diff de `agent_guard.py`, el criterio da tres temas, en este orden porque cada uno depende del anterior:

1. **Refactor** (`refactor(agent-guard)`): un único escáner de comillas compartido entre las comprobaciones. No cambia lo que se permite; sus tests existentes siguen en verde.
2. **Arreglo** (`fix(agent-guard)`): deniega los operadores donde la shell los interpreta y las opciones por programa. Lleva el soporte de tablas en línea de `catalog.py`, los tests nuevos, el fragmento de changelog y la documentación del cambio.
3. **Plantilla del catálogo** (`feat(catalog)` o `fix(catalog)`): `respondedor-incidencias` 1.1.0 mueve las opciones de `gh` a las opciones por programa. Va la última porque necesita que el código ya las admita; se revierte sola sin romper nada.

La spec ya iba aparte (`10e4b85`), como pide el criterio.

## Caso B · ADR y correcciones tras la revisión

**Un ADR registrado a posteriori** es un tema: el ADR, más las líneas de otros documentos que solo existen por él (el estado de la spec que ahora enlaza, un cambio en PRINCIPLES, un enlace en otro ADR). Así quedaron los cinco `docs(adr)` de la rama de optimización, uno por decisión:

| Commit | Decisión | Ficheros |
|---|---|---|
| `36470f9` | commitear al terminar el desarrollo | PRINCIPLES + el ADR |
| `09869b6` | `plan verify` compara con una línea base | el ADR + el ADR que enlaza + la spec |
| `cebd7cc` | camino rápido de solo lectura del guard | el ADR + enlaces en otro ADR, la spec y `guard.py` |
| `ad4562a` | `models.reviewers` | el ADR + la spec |
| `b35959c` | alinear las decisiones de arranque con la revisión | cinco ficheros de documentos ya existentes |

El criterio no pide un commit por fichero (16 ediciones en total) ni uno solo para todos los ADR: pide uno por decisión.

**Las correcciones tras la revisión se llevan a su tema.** En esa misma rama hubo cinco commits posteriores a la revisión:

| Commit | Qué toca | Dónde debía ir |
|---|---|---|
| `0a1fb70` refactor(agent-guard) | `agent_guard.py` y su test, ya tocados por `69c6833` | en el commit del arreglo del guard |
| `c74df4d` fix(agent-guard) | los mismos dos ficheros | en el mismo commit |
| `e0406e2` fix(plan) | `plan.py` y `test_plan_baseline.py`, de `99f69ed`, y `cli.py` | en el commit de `plan verify` |
| `df0f441` test(config) | `test_config_cost.py`, de `1aaecfa` | en el commit de la carga de configuración |
| `9eef598` docs(changelog) | el fragmento de la rama (fichero nuevo) | el fragmento va con la funcionalidad que describe |

Los cuatro primeros son lo que avisa `mth integrate` («puede ser una corrección del commit …»): commits pequeños sobre ficheros que ya tocó otro de la rama. Procedimiento: recoger todos los hallazgos de la revisión, aplicarlos todos, `mth commit --groups` y llevar cada corrección a su commit con `git reset --soft <destino>` y reagrupar, mientras la rama no esté publicada.
