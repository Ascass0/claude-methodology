# SPEC-0035 · Gobierno de la agrupación de commits

- Estado: implementada
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: [ADR-0036](../adr/process/ADR-0036-gobierno-de-la-agrupacion-de-commits.md), [ADR-0031](../adr/process/ADR-0031-los-commits-se-hacen-al-terminar-el-desarrollo.md)
- Sustituye a: —
- Seguridad: entrada externa

## Contexto

- [ADR-0031](../adr/process/ADR-0031-los-commits-se-hacen-al-terminar-el-desarrollo.md) pide commits temáticos sin ninguna ayuda mecánica. Esta spec añade una inspección determinista y dos avisos no bloqueantes.

## Objetivo

1. `mth commit --groups` propone, con señales objetivas, cómo agrupar lo pendiente.
2. `mth integrate` y `mth review status` avisan de una mezcla de spec o ADR con implementación y de un posible fixup disperso.
3. PRINCIPLES §9 y la skill `mth-commit` describen el procedimiento, con dos casos reales.

## Fuera de alcance

- Clasificar semánticamente refactor frente a comportamiento, o hacer commits automáticamente.
- Un gate obligatorio nuevo; cambiar el formato del mensaje o el hook `commit-msg`.

## Comportamiento

### `mth commit --groups`

- Lista lo pendiente: preparado, modificado y sin seguimiento no ignorado. No hace commits ni cambia el índice, y no admite el resto de opciones de `mth commit`.
- Categoría de cada fichero, la primera que cumple: `spec/ADR` (`paths.specs`, `paths.adr`), `tests` (`paths.tests`), `changelog` (`paths.changes`, `paths.changelog`), `catálogo` (`**/catalog/**`, `.claude/agents/**`, `**/templates/**`), `herramientas` (`**/tools/**`, `.github/**`, `.gitlab/**`, `.gitlab-ci.yml`, `Makefile`), `docs` (`paths.docs`, `README*` y el resto de `*.md`), `código` (el resto).
- Grupos: `spec/ADR`, `catálogo`, `herramientas` y `código`, cada uno con sus ficheros y las líneas añadidas y borradas. Tests, docs y changelog acompañan al primer grupo de implementación que exista (código, si no catálogo, si no herramientas); sin ninguno, forman su propio grupo.
- Relaciones, solo informativas: un test con su módulo por nombre (`test_x.py`, `x_test.*`, `x.test.*` con `x.*`) y un test con la spec que cita en `verifies:`.
- Termina con el número de commits sugeridos y recuerda que separar refactor de comportamiento es criterio de quien commitea.
- La salida solo depende del contenido del árbol: se ordena por ruta y no cambia entre ejecuciones.
- Es de solo lectura y acotada: cada llamada a git tiene tiempo máximo y no toma bloqueos opcionales, antes del primer commit compara con el árbol vacío, un fichero ilegible o mayor de 4 MiB se muestra como «binario o grande» sin leerlo, y un enlace simbólico cuenta como una línea y nunca se sigue. Rutas y asuntos de commit se imprimen sin caracteres de control.

### Avisos de `mth integrate`

- Señal A: un commit que toca spec o ADR y además código, herramientas o catálogo. No cuentan tests, docs ni changelog.
- Señal B: un commit que no es el primero de la rama, toca como mucho 3 ficheros y 40 líneas y solo modifica ficheros que ya tocó un commit anterior de la misma rama; nombra el último de esos commits.
- Se excluyen merges, commits `chore(release)` y, en la señal B, los que solo tocan `changes/` o el changelog. Los avisos no bloquean ni cambian el código de salida.
- `mth review status` los repite, y `mth-review` manda pasarlos a los revisores de diseño y parsimonia.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Nada pendiente | Lo dice y termina sin error | AC-06 |
| FM-02 | Fichero binario | Cuenta cero líneas y lo marca | AC-02 |
| FM-03 | Fichero renombrado | Un solo fichero con su ruta nueva | AC-02 |
| FM-04 | Rama sin commits propios o con merges de historia externa | Sin avisos | AC-10 |
| FM-05 | `--groups` junto con opciones de commit | Error antes de hacer nada | AC-01 |
| FM-06 | Git falla o tarda al calcular los avisos, o falta una referencia externa | Un aviso («No se pudieron calcular…»); `integrate` y `review status` siguen | AC-10 |
| FM-07 | Repositorio sin commits | Compara con el árbol vacío y funciona | AC-01 |
| FM-08 | Fichero ilegible, enorme o enlace simbólico | No se lee su contenido; se muestra como binario o grande, o como un enlace | AC-14 |
| FM-09 | Ruta o asunto con caracteres de control | Se sustituyen por `?` al imprimir | AC-13 |

## Criterios de aceptación

- **AC-01**: `mth commit --groups` DEBE listar lo pendiente sin hacer commits ni cambiar el índice, y DEBE rechazar su uso junto con las opciones de commit.
- **AC-02**: `mth commit --groups` DEBE asignar a cada fichero la primera categoría que cumple, mostrar sus líneas añadidas y borradas, y tratar un renombrado como un fichero y un binario con cero líneas.
- **AC-03**: `mth commit --groups` DEBE proponer los grupos `spec/ADR`, `catálogo`, `herramientas` y `código`, unir tests, docs y changelog al primer grupo de implementación existente, y dar el número de commits sugeridos.
- **AC-04**: `mth commit --groups` DEBE enlazar un test con su módulo por nombre y con la spec de su `verifies:`, sin mover ficheros de grupo por ello.
- **AC-05**: `mth commit --groups` DEBE dar la misma salida en dos ejecuciones sobre el mismo árbol, con independencia del orden en que git liste los ficheros.
- **AC-06**: SI no hay nada pendiente, ENTONCES `mth commit --groups` DEBE decirlo y terminar con éxito.
- **AC-07**: `mth integrate` DEBE avisar de un commit que mezcla spec o ADR con código, herramientas o catálogo, y NO DEBE avisar de uno que mezcla spec o ADR con tests, docs o changelog.
- **AC-08**: `mth integrate` DEBE avisar de un commit que no es el primero, cabe en 3 ficheros y 40 líneas y solo modifica ficheros ya tocados antes en la rama, y nombrar el commit anterior.
- **AC-09**: `mth integrate` NO DEBE avisar de un commit que toca un fichero nuevo, que supera el umbral, que es un merge o de versión, ni (señal B) de uno que solo toca `changes/` o el changelog.
- **AC-10**: Los avisos NO DEBEN bloquear `mth integrate` ni `mth review status` ni cambiar su código de salida, aunque git falle o tarde al calcularlos (se degradan a un aviso), y sin commits propios NO DEBE haber avisos.
- **AC-11**: `mth review status` DEBE mostrar los avisos de la rama, y la skill `mth-review` DEBE mandar pasarlos a `revisor-diseno` y `revisor-parsimonia`.
- **AC-12**: La skill `mth-commit` DEBE enlazar una guía que documente los casos A (`fix(agent-guard)`) y B (ADR) y PRINCIPLES §9 DEBE describir el procedimiento.
- **AC-13** [SEG]: SI una ruta o un asunto de commit contiene caracteres de control, ENTONCES `mth commit --groups` y los avisos DEBEN sustituirlos antes de imprimirlos.
- **AC-14** [SEG]: `mth commit --groups` NO DEBE leer el destino de un enlace simbólico ni el contenido de un fichero mayor de 4 MiB o ilegible, y DEBE seguir funcionando.

## Notas

- Los avisos son heurísticos: los umbrales (3 ficheros, 40 líneas) salen de [ADR-0036](../adr/process/ADR-0036-gobierno-de-la-agrupacion-de-commits.md).
