---
bump: patch
refs: SPEC-0033, ADR-0030
---
### Corregido
- El guard por agente solo deniega un operador donde el shell lo interpreta: `git grep ">"` y `git log --format="%s > x"` dejan de bloquearse en los revisores, mientras `"$(id)"`, `` "`id`" `` y las redirecciones sin comillas siguen denegándose; con comillas sin cerrar vuelve a buscar la subcadena.
- Las opciones de `gh` prohibidas en `respondedor-incidencias` (`-F`, `-f`, `-X`…) ya no afectan a `git grep -F` ni a otros programas: `deny_flags_for` las fija por programa. `respondedor-incidencias` sube a 1.1.0, y `mth update` muestra la brecha.
