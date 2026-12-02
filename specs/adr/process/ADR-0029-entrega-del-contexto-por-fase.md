# ADR-0029 · Entrega del contexto por fase

- Estado: aceptado
- Fecha: 2026-12-02
- Categoría: process
- Formato: compacto

## Contexto

- Lo siempre cargado pesa 2.836 tokens estimados y `core.md` manda leer `PRINCIPLES.md` entero antes de la primera tarea: una sesión carga en la práctica ~8,3 k tokens ([SPEC-0029](../../features/SPEC-0029-rendimiento-de-arranque-y-contexto-inyectado.md)).
- `PRINCIPLES.md` marca cada regla con quien la impone: 34 `[script]`, 3 `[hook]`, 4 `[GitHub]` y 66 `[criterio]`. Las mecánicas las hace cumplir la herramienta, que explica el rechazo; solo las de criterio dependen de que el modelo las tenga presentes.
- Las reglas de criterio sirven en una fase concreta: diseño y código al implementar, tests al probar, formato al documentar. `core.md` repite parte de ellas (SOLID, excepciones) que ya están en `PRINCIPLES.md` §2 y §3: dos copias.
- Un tope de tokens fuerza a recortar texto sin cambiar cuándo se necesita; no es un diseño.
- Los subagentes ya leen solo los apartados que su agente nombra y su guard no les deja ejecutar `mth`.
- PRINCIPLES §0 y §12: la precedencia y la proporcionalidad aplican en toda fase.

## Decisión

1. `PRINCIPLES.md` DEBE declarar a qué fases pertenece cada sección con un comentario `<!-- fases: a, b -->` tras su encabezado. Toda sección DEBE pertenecer al menos a una fase. `mth principles` DEBE rechazar un `PRINCIPLES.md` con una sección sin fase o con una fase desconocida, y un test de la suite lo comprueba sobre el del plugin: `mth trace` no puede, porque `PRINCIPLES.md` es un fichero del plugin y no de los repos adoptados. [script: `mthlib/principles.py`]
2. Las fases DEBEN ser: `nucleo` (§0, §11), `planificar` (§1, §12), `implementar` (§2, §3, §4, §5, §8), `testear` (§6), `documentar` (§7), `git` (§9), `revisar` (§10) y `cerrar` (§13). `nucleo` es lo que `core.md` resume y aplica en toda fase. [script: `mthlib/principles.py`]
3. `mth principles <fase>` DEBE imprimir el encabezado de cada sección de la fase y todo lo que no sea una regla únicamente mecánica: las reglas con `[criterio]` y lo que no lleva marca (precedencia, tablas, lista de hecho). NO DEBE imprimir las reglas cuya única imposición sea `[script]`, `[hook]` o `[GitHub]`. Una fase desconocida se rechaza listando las válidas. `mth principles --list` muestra las fases y sus secciones. [script]
4. Las reglas mecánicas NO DEBEN estar en lo siempre cargado: cada rechazo de un script o hook DEBE decir qué falló y cómo arreglarlo (PRINCIPLES §3). Una regla mecánica sin mensaje accionable se arregla, no se vuelve a cargar. [script, criterio: `revisor-fallos`]
5. `context/core.md` DEBE contener solo lo que aplica en toda fase: autonomía, precedencia, ciclo, las paradas, las convenciones transversales (idioma del código y de la documentación, directorio de trabajo `.work/`) y el remite a `mth principles`. NO DEBE repetir reglas de una fase ni ordenar leer `PRINCIPLES.md` entero. [criterio: `revisor-adr`; test de inventario]
6. Cada skill `mth-*` que dependa de reglas de criterio DEBE declarar las fases que carga con una línea `Principios: mth principles <fase>` y la fase DEBE existir. [script: test sobre las skills]
7. `PRINCIPLES.md` NO cambia de forma: sigue siendo el documento completo para personas, revisores y auditoría. Los subagentes siguen leyéndolo por apartados, según lo que nombre su agente. [criterio]
8. La medición de contexto DEBE contar lo que carga un repo real: los agentes instalados, no todo el catálogo. [script: `bench/mth_bench.py`]
9. Lo siempre cargado NO DEBE crecer por encima de su tamaño al cerrar [SPEC-0029](../../features/SPEC-0029-rendimiento-de-arranque-y-contexto-inyectado.md): es un trinquete contra la regresión, no el objetivo del diseño. [script: test de presupuesto]

## Rechazado

- Acortar descripciones y `core.md` hasta un tope de tokens: recorta sin cambiar cuándo se necesita cada regla y arriesga el enrutado de skills y agentes.
- Generar `core.md` desde reglas marcadas de `PRINCIPLES.md`: añade una marca, un paso de generación y un texto más largo; basta con que `core.md` deje de repetir las reglas de fase.
- Partir `PRINCIPLES.md` en un fichero por fase: pierde el documento único para personas y revisores y la tabla de precedencia.
- Inyectar cada regla con un hook al intentar la acción: más mecanismo que mantener; se valora solo si las skills no bastan.
- Cargar todo y confiar en el caché de prompts: no reduce el contexto del modelo ni su coste de atención.

## Consecuencias

- **+** El contexto efectivo de una sesión baja de ~8,3 k tokens a lo siempre cargado más las fases que usa la tarea.
- **+** Una sola copia de cada regla de criterio: `core.md` ya no repite SOLID ni excepciones.
- **+** Las reglas mecánicas se enseñan en el rechazo, donde se aplican.
- **−** El modelo debe pedir la fase: si omite la skill o el comando, trabaja sin las reglas de esa fase.
- **−** Una regla mecánica sin mensaje accionable deja de ser visible hasta que falla.
- **riesgo** La regla de criterio no se carga cuando hace falta → cada skill declara sus fases (decisión 6), `revisar` las repasa en la revisión y los evals `scope` y `routing` de lo que cambie se ejecutan con Claude real.
- **riesgo** Una fase queda sin algo que el modelo necesitaba → el test de inventario registra qué fase carga cada regla de criterio y falla si alguna desaparece.

## Impone

- [script] `plugins/methodology/scripts/mthlib/principles.py`, `mth principles`, y la validación de las fases al cargarlo.
- [script] `tests/test_rule_inventory.py` (qué fase carga cada regla), `tests/test_context_structure.py` y el test de presupuesto.
- [criterio] `revisor-adr` comprueba que `core.md` no repite reglas de fase; `revisor-fallos`, que cada rechazo mecánico dice qué hacer.
