# ADR-0027 · Python como único lenguaje y lanzador sin intérprete extra

- Estado: aceptado
- Enmendado por: [ADR-0033](ADR-0033-el-guard-de-bash-decide-sin-configuracion-los-comandos-de-solo-lectura.md) (decisión 4: el atajo de solo lectura)
- Fecha: 2026-11-29
- Categoría: process
- Formato: compacto

## Contexto

- Medido en WSL2, N = 20: guard con el lanzador 90 ms; con Python directo 31 ms; Python con `-S` y prefiltro 9,8 ms; Go mínimo 2,4 ms; `sh` vacío 1,7 ms.
- El lanzador cuesta ~62 ms por llamada: ~14 ms de un intérprete extra para comprobar la versión y ~46 ms de `command -v python3.14` y `python3.13`, que fallan y recorren un `PATH` con 23 de 50 entradas en `/mnt/c`.
- Una caché del intérprete deja el lanzador a +2 ms de Python directo (29,8 ms el guard). Go solo ganaría 7,4 ms más sobre el prefiltro en Python y nada en los comandos con git (9 procesos `git`: 39 ms desde Python, 16 desde Go).
- [ADR-0001](ADR-0001-plan-y-manifiesto-verificados.md) fija solo la biblioteca estándar de Python ≥ 3.11 y [ADR-0023](../security/ADR-0023-gestor-de-herramientas-externas.md) decisión 1 prohíbe empaquetar binarios: un binario Go exigiría enmendar ambos y distribuir por plataforma.

## Decisión

1. `mth` DEBE seguir en Python ≥ 3.11 con solo la biblioteca estándar, como único lenguaje.
2. `mth` NO DEBE incluir código en otro lenguaje ni binarios por plataforma.
3. El lanzador DEBE dejar de arrancar un intérprete extra para comprobar la versión mediante la caché de [ADR-0028](ADR-0028-cache-del-interprete-del-lanzador.md).
4. El código del guard de `Bash` NO DEBE cambiar: su objetivo (< 35 ms) se alcanza con el lanzador.
5. Se reabre la decisión de lenguaje SOLO si, tras los recortes de [SPEC-0029](../../features/SPEC-0029-rendimiento-de-arranque-y-contexto-inyectado.md), la sesión o `status` siguen sobre su objetivo, o si se pide un guard por debajo de 5 ms. La reapertura DEBE enmendar ADR-0001 y ADR-0023 de forma explícita y llevar su propio plan.

## Rechazado

- Guard en Go (híbrido): ahorra 7,4 ms sobre el prefiltro en Python, rompe ADR-0023 decisión 1 y obliga a compilar y firmar binarios por plataforma.
- Migrar todo a Go: no gana en los comandos con git, obliga a mantener dos lenguajes o a reescribir `mthlib` y su suite, y exige binarios por plataforma.
- Prefiltro y `python -S` en el guard: 9,8 ms frente a 29,8 con la caché; no hace falta para el objetivo y cambiaría código del guard.
- Quitar la comprobación de versión del lanzador: con shims de `pyenv` `python3` puede ser una versión anterior y falla en cada llamada.
- Cachear `claude --version`: ahorra 9,4 ms pero exige invalidación propia y toca el aviso de [SPEC-0014](../../features/SPEC-0014-prueba-de-humo-de-los-agentes.md).

## Consecuencias

- **+** Una sola cadena de herramientas y de tests; ADR-0001 y ADR-0023 siguen vigentes sin enmienda.
- **+** El guard baja de ~97 a ~30 ms y `status`, sesión y `trace` quedan cerca de sus objetivos sin tocar el lenguaje.
- **−** El suelo de arranque se queda en ~12 ms del intérprete, por encima de Go.
- **riesgo** El ahorro del lanzador depende en parte del `PATH` de WSL2; en Linux nativo sería de ~15 ms (dato simulado, no medido) → se mide en cada máquina de referencia con `bench/mth_bench.py`.

## Impone

- [script] `plugins/methodology/scripts/mth` usa la caché de ADR-0028.
- [criterio] `revisor-adr` rechaza código no Python o binarios en el plugin sin un ADR que enmiende ADR-0001 y ADR-0023.
