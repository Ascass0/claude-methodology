# SPEC-0031 · Guard sin configuración para comandos de solo lectura

- Estado: aprobada
- Fecha: 2026-12-02
- Formato: compacto
- ADRs: [ADR-0033](../adr/process/ADR-0033-el-guard-de-bash-decide-sin-configuracion-los-comandos-de-solo-lectura.md)
- Sustituye a: —
- Seguridad: entrada externa

## Contexto

- El guard de `Bash` se ejecuta en cada llamada. Con el lanzador y su caché cuesta ~35 ms con un comando que no es de git y ~60 ms con `git status`, `git log` o `git diff`.
- Los ~25 ms de diferencia son importar y cargar la configuración (`_context`) para decidir sobre comandos que ninguna regla puede bloquear ni confirmar: las reglas de bloqueo dependen de la rama o de subcomandos que escriben, y las confirmaciones, solo de `commit`, `push`, `branch` y `mth`.
- El import de `dataclasses` y `inspect` cuesta ~6 ms y el guard solo lo usa para una clase de tres campos.
- [SPEC-0029](SPEC-0029-rendimiento-de-arranque-y-contexto-inyectado.md) dejó el código del guard fuera de alcance; esta spec lo reabre solo para este recorte, con las decisiones intactas.

## Objetivo

- El guard decide sin importar ni cargar la configuración cuando ningún comando de la llamada puede ser bloqueado ni confirmado.
- Ante cualquier duda decide como hasta ahora: la rama rápida solo se toma con una lista cerrada de subcomandos de solo lectura.

## Fuera de alcance

- Cambiar qué comandos se bloquean o se confirman, o sus mensajes.
- Cachear la configuración o el resultado del guard entre llamadas.
- El guard por agente (`agent_guard`).

## Comportamiento

- Subcomandos de solo lectura de git: `status`, `log`, `diff`, `show`, `rev-parse`, `ls-files`, `ls-tree`, `blame`, `describe`, `shortlog`, `grep`, `cat-file`, `rev-list`.
- Un comando se decide sin configuración si cada segmento es un programa que el guard no juzga o un `git` de esa lista sin `--no-verify`, tras saltar las opciones globales de git y los prefijos de ejecución.
- Con un segmento de `mth`, de `gh`, de `glab`, de otro subcomando de git o sin subcomando, el guard sigue el camino de siempre.
- La rama rápida devuelve «permitir» sin cargar la configuración ni tocar git.
- El guard no importa `dataclasses` ni `inspect`.
- README: el coste del guard se documenta con lo medido.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Un comando mezcla un subcomando de solo lectura con uno que escribe (`git status; git push`, `git log && git commit`) | Camino completo: se bloquea o confirma como antes | AC-03 |
| FM-02 | Un prefijo, una agrupación o un `VAR=` oculta el subcomando (`sudo git push`, `(git push)`, `FOO=1 git push`) | Camino completo | AC-03 |
| FM-03 | La lista de solo lectura incluye un subcomando que alguna regla de `violation` o de `CONFIRM` sí juzga | El test diferencial falla | AC-04 |
| FM-04 | `--no-verify` en un subcomando de solo lectura | Camino completo | AC-02 |

## Criterios de aceptación

- **AC-01**: CUANDO todos los segmentos de la llamada son programas no juzgados o `git` con un subcomando de solo lectura, el guard DEBE permitirla sin cargar la configuración.
- **AC-02** [SEG]: SI algún segmento tiene `--no-verify`, ENTONCES el guard DEBE seguir el camino completo.
- **AC-03** [SEG]: SI algún segmento es `mth`, `gh`, `glab` o `git` con otro subcomando, ENTONCES el guard DEBE seguir el camino completo y dar la misma decisión que antes de esta spec.
- **AC-04** [SEG]: PARA cada subcomando de la lista de solo lectura, `violation` DEBE dar «sin motivo» en cualquier rama y `CONFIRM` NO DEBE incluirlo en ningún nivel de autonomía.
- **AC-05**: El guard NO DEBE importar `dataclasses` ni `inspect`.
