# SPEC-0033 · Guard por agente: operadores con comillas y opciones por programa

- Estado: aprobada
- Fecha: 2026-12-02
- Formato: compacto
- ADRs: [ADR-0030](../adr/process/ADR-0030-el-guard-por-agente-interpreta-las-comillas-y-fija-las-opciones-prohibidas-por-programa.md)
- Sustituye a: —
- Seguridad: entrada externa

## Contexto

- El guard por agente decide sobre texto que escribe un modelo. `deny_operators` busca subcadenas (falso positivo con `git grep ">"`) y `deny_flags` es una lista única por agente (`-F` de `gh api` bloquea `git grep -F`). [SPEC-0012](SPEC-0012-catalogo-de-agentes.md) define el guard; esta spec afina esos dos puntos ([ADR-0030](../adr/process/ADR-0030-el-guard-por-agente-interpreta-las-comillas-y-fija-las-opciones-prohibidas-por-programa.md)).

## Objetivo

- Un operador solo se deniega donde el shell lo interpreta.
- Una opción prohibida solo afecta al programa que la motiva.
- Nada de lo que hoy se deniega por seguridad se permite.

## Fuera de alcance

- Hacer del guard por agente una frontera de seguridad (sigue sin serlo).
- Cambiar `allow`, `filters`, `deny` ni el tratamiento de `$MTH`, `git -c` o rutas de programa.
- Cambiar los guards compartidos de revisor y trabajador.

## Comportamiento

- Contexto de cada carácter: `plain`, `double`, `single` o `escaped` (una barra invertida fuera de comillas simples escapa el siguiente carácter; dentro de comillas dobles, solo `$`, `` ` ``, `"`, `\` y el salto de línea).
- Un operador que empieza por `$` o `` ` `` se deniega en `plain` y `double`; cualquier otro, solo en `plain`.
- Con comillas sin cerrar, la detección busca la subcadena en todo el texto.
- `[bash.deny_flags_for]`: tabla `"<prefijo de comando>" = ["<opción>", …]`; sus opciones se suman a `deny_flags` en los segmentos que empiezan por el prefijo, con las mismas reglas de abreviaturas y grupos que `deny_flags`.
- `respondedor-incidencias` 1.1.0 pasa las opciones de `gh` a `deny_flags_for."gh"`.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Comillas sin cerrar | Se busca la subcadena en todo el texto y se deniega como antes | AC-03 |
| FM-02 | Un operador oculto en comillas dobles (`"$(id)"`, `"`id`"`) | Se deniega: el shell lo ejecuta | AC-02 |
| FM-03 | `deny_flags_for` mal formado (no es tabla de listas de textos) | Se rechaza el guard con un error, no se ignora | AC-06 |

## Criterios de aceptación

- **AC-01**: CUANDO un operador aparece entre comillas simples, entre comillas dobles (si no empieza por `$` o `` ` ``) o escapado, el guard NO DEBE denegarlo por ese operador.
- **AC-02** [SEG]: CUANDO un operador aparece sin comillas, o uno que empieza por `$` o `` ` `` aparece entre comillas dobles, el guard DEBE denegarlo.
- **AC-03** [SEG]: SI el comando tiene comillas sin cerrar, ENTONCES el guard DEBE denegar cualquier comando que contenga un operador como subcadena.
- **AC-04**: CUANDO un agente declara `deny_flags_for`, el guard DEBE denegar sus opciones solo en los segmentos que empiezan por el prefijo.
- **AC-05** [SEG]: PARA cada guard del catálogo, el guard DEBE seguir denegando todo comando que antes denegaba y que contenga un operador sin comillas o una opción de las que ya prohibía en el programa que la motivaba.
- **AC-06** [SEG]: SI `deny_flags_for` no es una tabla de listas de textos, ENTONCES el guard DEBE rechazar el comando con un error.
- **AC-07**: `unquoted_expansion` y la detección de operadores DEBEN usar el mismo recorrido de comillas.
