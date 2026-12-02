# ADR-0030 · El guard por agente interpreta las comillas y fija las opciones prohibidas por programa

- Estado: aceptado
- Fecha: 2026-12-02
- Categoría: process
- Formato: compacto

## Contexto

- `deny_operators` busca subcadenas en todo el comando, comillas incluidas: `git grep ">"` se bloquea en los revisores aunque el `>` sea un patrón. Es un falso positivo documentado en «Límites conocidos», aceptado por fallar cerrado.
- `deny_flags` es una lista del agente que se aplica a todos sus programas: `-F`, prohibido en `respondedor-incidencias` por `gh api`, también bloquea `git grep -F`.
- El guard ya modela las comillas en `unquoted_expansion` (allowlist) con su propio recorrido del texto: hay dos conocimientos de la sintaxis de comillas.
- PRINCIPLES §5: fail-safe; el guard por agente no es una frontera de seguridad, pero no debe abrir lo que hoy cierra.
- Las plantillas del catálogo viajan versionadas: cambiar un `guard.toml` genera una brecha en `mth update` para ese agente.

## Decisión

1. Un único recorrido (`_scan`) DEBE clasificar cada carácter del comando como `plain`, `double`, `single` o `escaped`; `unquoted_expansion` y la detección de operadores DEBEN usarlo. [script: `mthlib/agent_guard.py`]
2. Un operador DEBE denegar solo donde el shell lo interpreta: los que empiezan por `$` o `` ` `` en `plain` y `double`; los demás, solo en `plain`; nunca en `single` ni `escaped`. [script]
3. SI el comando termina dentro de unas comillas sin cerrar, ENTONCES la detección DEBE volver a la búsqueda de subcadena sobre todo el texto (fail-safe). [script]
4. `[bash.deny_flags_for]` (opcional) DEBE asociar un prefijo de comando (`"gh" = [...]`) a opciones prohibidas que se suman a `deny_flags` solo para los segmentos que empiezan por ese prefijo; `deny_flags` se mantiene y sigue aplicándose a todos. [script]
5. `respondedor-incidencias` DEBE mover las opciones de `gh` (`-X`, `--method`, `-f`, `-F`, `--field`, `--raw-field`, `--input`, `--web`) a `deny_flags_for."gh"` y subir su versión; los guards compartidos NO cambian. [script: `catalog/respondedor-incidencias/guard.toml`]

## Rechazado

- `shlex.split` para decidir los operadores: descarta qué texto iba entre comillas y por tanto no distingue `"$(x)"` (se ejecuta) de `'$(x)'` (no); tampoco separa `a>b`.
- Quitar `>` de `deny_operators` y confiar en el allowlist: un redirect no es un programa y el allowlist no lo ve.
- Sustituir `deny_flags` por la tabla por programa: rompe las plantillas instaladas y los guards compartidos, y deja sin restricción a quien lea un `guard.toml` nuevo con un mínimo viejo.
- Un fichero de reglas aparte para el parser de comillas: el guard ya es un módulo y el recorrido es de 30 líneas.

## Consecuencias

- **+** `git grep ">"`, `git log --format="%s > x"` y `git grep -F` dejan de ser falsos positivos; una sola noción de comillas.
- **−** El guard por agente deja de rechazar `>` entre comillas: lo que antes bloqueaba por exceso ahora lo decide el shell tal y como lo interpreta.
- **riesgo** Un fallo del recorrido abre un hueco → test diferencial y adversarial (comillas anidadas, escapes, `$(` en comillas dobles, comillas sin cerrar) y vuelta a la subcadena si hay duda.
- **riesgo** Un `guard.toml` nuevo leído por un `mth` antiguo ignora `deny_flags_for` → el agente pierde esas restricciones hasta actualizar; `mth update` avisa de la brecha por la versión del agente.

## Impone

- [script] `plugins/methodology/scripts/mthlib/agent_guard.py` y `plugins/methodology/catalog/respondedor-incidencias/guard.toml`.
- [criterio] `revisor-seguridad` comprueba que ninguna ruta nueva permite lo que la subcadena bloqueaba por una razón de seguridad; `revisor-fallos`, la vuelta a subcadena ante comillas sin cerrar.
