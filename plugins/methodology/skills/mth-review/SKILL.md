---
name: mth-review
description: Ejecuta la revisión de la rama con los agentes revisores del repo (contexto limpio, severidades, precedencia) y la registra sin commitear. Úsala antes de integrar una rama feat, fix o hotfix y tras un cambio posterior a una revisión.
---

# Revisión

`mth` es el comando del contexto de sesión (`$MTH`). Los revisores son `review.agents` en `.claude/methodology.toml`, en orden de precedencia. Algunos solo aplican si el diff toca sus rutas (`review.paths`): **`mth review status` dice cuáles son obligatorios para esta rama**. Lanza esos y ninguno más.

Principios: `mth principles revisar` antes de empezar.

`verificador` (compartido, incluido en el plugin) comprueba que la rama cumple su spec y ejecuta los tests. Si está en la lista, va primero: no tiene sentido revisar estilo o parsimonia de algo que no cumple la spec.

Los revisores del catálogo (`revisor-seguridad`, `revisor-fallos`, `revisor-adr`, `revisor-diseno`, `revisor-parsimonia`) se instalan en `.claude/agents/` con `mth agents add`, que los coloca en `review.agents` según la precedencia de PRINCIPLES §0. Su guard solo les deja leer git: no les pidas otra cosa.

## Antes de revisar

1. `mth sync` con el árbol limpio si el destino avanzó. Se revisa el **árbol de trabajo, sin commitear**.
2. Lo determinista primero: tests, `commands.precommit`, `mth trace`. Un agente no revisa lo que una herramienta comprueba.

## Revisar

`mth review status` también muestra los **avisos de agrupación** de los commits de la rama (spec o ADR mezclados con implementación; un commit pequeño que parece una corrección de otro). Son heurísticos y no bloquean: añádelos al encargo de `revisor-diseno` y `revisor-parsimonia` (línea «Avisos de agrupación: …», o «ninguno») para que valoren si los commits son temáticos.

Antes de lanzarlos, anota el `Árbol a revisar` que muestra `mth review status`. Lanza los revisores obligatorios **en el orden de `review.agents`**: el `verificador` primero y, si no hay bloqueantes, el resto como subagentes (herramienta Agent con su nombre y el modelo que `mth models` muestra para él (`models.review`, o el de `models.reviewers` si el agente lo tiene); los del plugin pueden aparecer con el prefijo `methodology:`), en paralelo si es posible. A cada uno, este encargo y nada más (contexto limpio: ni la conversación ni tu razonamiento):

```
Revisa la rama <rama> respecto a <destino>.
- Diff: git diff --merge-base <remoto>/<destino>, más los ficheros nuevos sin seguimiento (lístalos)
- Specs y ADR afectados: <IDs y rutas>
- Plan acordado (solo al verificador): <ruta de .work/plans/PLAN-NNNN-*.md de la rama, `mth plan list`>; avisa si el diff se sale del plan
- Principios: <ruta de PRINCIPLES.md del contexto de sesión>
- Avisos de agrupación (solo a revisor-diseno y revisor-parsimonia): <salida de `mth review status` o «ninguno»>
Aplica solo tu especialidad. Para cada hallazgo devuelve:
  severidad (bloqueante | importante | sugerencia) · fichero:línea · problema · corrección propuesta
Bloqueante = incumple una regla DEBE, un criterio de aceptación, o introduce un riesgo.
No inventes títulos de sección: solo FUERA DE ALCANCE, RESUMEN:, BLOQUEANTES:, TESTS:, CRITERIOS y ALCANCE: además de HALLAZGOS.
Termina con: BLOQUEANTES: <n>
```

Títulos de sección que `mth` admite en un informe: `FUERA DE ALCANCE`, `RESUMEN:`, `BLOQUEANTES:`, `TESTS:`, `CRITERIOS` y `ALCANCE:`. Cualquier otro título dentro de `HALLAZGOS` hace fallar el registro: no inventes títulos y pide a los revisores que no los usen.

Guarda el informe de cada revisor **tal cual lo devolvió**, sin resumir ni retocar, en `.work/tmp/<agente>.md` (`mth` solo lee informes dentro del repo). `mth review record` lo archiva byte a byte en `.work/reviews/<sha>-<agente>-<n>.md` (`<n>` = número de intento) y es el registro de la revisión. Si quieres un resumen, que sea un fichero aparte que enlace al original; nunca lo sustituye. El informe incluye siempre la sección `HALLAZGOS` y termina con `BLOQUEANTES: <n>`.

**El número de bloqueantes lo calcula `mth`:** cuenta las líneas `N. [bloqueante] …` de `HALLAZGOS` y contrasta la línea `BLOQUEANTES: <n>` del agente. Si no coinciden, o `mth` no sabe leer el formato (sección ausente, viñetas, texto suelto, severidad desconocida, informe vacío o ausente), registra la revisión como **fallida**: no aprueba nada y `mth review status` la muestra con su motivo y su número de intento.

**Revisor que falla** (informe ilegible o incoherente, se cae o agota el tiempo): no ha revisado. Nunca cuenta como "sin hallazgos".
- Primer fallo: pide **una** corrección al **mismo** agente con `SendMessage` (mismo contexto), citando el motivo que imprime `mth`, y registra de nuevo. No lances otro agente desde cero: eso es volver a tirar el dado.
- Segundo fallo: detente y avisa (PRINCIPLES §11). El fallo está en el prompt del revisor; `attempts` y `reason` del registro lo dejan ver.
- Si el agente no puede continuar (sin contexto, caído), relánzalo una vez con el mismo encargo y cuéntalo como el segundo intento.

## Resolver

- Corrige los bloqueantes. Los importantes, salvo que contradigan una regla de mayor precedencia (seguridad > fail-safe/fail-fast > corrección > trazabilidad > parsimonia > estilo); las sugerencias, a criterio.
- Si dos revisores se contradicen, gana la precedencia; entre revisores, el que va antes en `review.agents`. Anota la decisión en el resumen.
- Recoge todos los hallazgos y aplícalos todos antes de commitear; lleva cada corrección al commit de su tema (skill `mth-commit`, procedimiento de agrupación) y **vuelve a revisar**: un cambio en lo que aporta la rama invalida las revisiones anteriores. Un merge de `mth sync` o una enmienda de mensaje que no lo cambian no las invalidan: `mth review status` marca esas revisiones como «reutilizadas de <sha>» y no hay que repetirlas.

## Registrar

Por cada agente, sobre exactamente el árbol que revisó, sin editar entre medias (si editas, vuelve a revisar):

```
mth review record <agente> --tree <árbol anotado> --report <informe> --summary "<resumen en español en una línea>"
mth review status
```

`mth` calcula los bloqueantes del informe. Si falta, está vacío o no se puede leer, o la cuenta no coincide con la que declara el revisor, registra la revisión como fallida y la integración sigue bloqueada.

`mth ready` y `mth integrate` exigen un registro con 0 bloqueantes de cada revisor para ese contenido, o para otro que aportaba exactamente lo mismo, y los resúmenes van al merge commit. Una hija pasa los revisores de su diff; la padre, solo `verificador` y `revisor-seguridad` sobre el conjunto; `chore/`, ninguno. Después: `mth ready` y commits.
