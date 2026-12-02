# ADR-0033 · El guard de `Bash` decide sin configuración los comandos de solo lectura

- Estado: aceptado
- Enmienda a: [ADR-0027](ADR-0027-python-como-unico-lenguaje-y-lanzador-sin-interprete-extra.md) (decisión 4)
- Fecha: 2026-12-02
- Categoría: process
- Formato: compacto

## Contexto

- Registra a posteriori una decisión ya implementada en `dff7eeb`: el ADR se escribió al cerrar la rama, tras su revisión, sin reescribir commits.
- [ADR-0027](ADR-0027-python-como-unico-lenguaje-y-lanzador-sin-interprete-extra.md) decisión 4 dejó el código del guard fuera de alcance porque su objetivo se alcanzaba con el lanzador.
- Con el lanzador el guard cuesta ~35 ms con un comando cualquiera y ~60 ms con `git status`: los ~25 ms de diferencia son importar y cargar la configuración para comandos que ninguna regla puede bloquear ni confirmar.
- El guard se ejecuta en cada llamada de `Bash`; el objetivo de [SPEC-0029](../../features/SPEC-0029-rendimiento-de-arranque-y-contexto-inyectado.md) era < 35 ms y `git status` quedaba muy por encima.

## Decisión

1. El guard DEBE decidir sin cargar la configuración cuando todos los segmentos son programas que no juzga o subcomandos de git de una lista cerrada de solo lectura, sin `--no-verify`. [script: `mthlib/guard.py`]
2. Ante `mth`, `gh`, `glab`, cualquier otro subcomando de git o duda, DEBE seguir el camino completo. [script]
3. Ningún subcomando de la lista DEBE ser juzgado por `violation` ni estar en `CONFIRM`; un test diferencial lo comprueba. [script: `tests/test_guard_fast_path.py`]
4. Esto enmienda ADR-0027 decisión 4 y descarta su rechazo del prefiltro solo para este atajo; el resto de ADR-0027 no cambia. [criterio]

## Rechazado

- Cachear la configuración entre llamadas: riesgo de servir una configuración vieja (§5).
- Ampliar la lista a subcomandos que escriben o cuyas reglas dependen de la rama: el atajo dejaría pasar lo que hoy se bloquea.
- Dejarlo como está: ~25 ms por cada `git status`, el comando más frecuente del flujo.

## Consecuencias

- **+** `git status` baja de ~62 a ~30 ms y un comando cualquiera de ~36 a ~28 ms.
- **−** Una lista más que mantener alineada con las reglas del guard.
- **riesgo** Que una regla nueva juzgue un subcomando de la lista → el test diferencial falla.

## Impone

- [script] `plugins/methodology/scripts/mthlib/guard.py`; [criterio] `revisor-seguridad` comprueba que el atajo no abre nada que el camino completo cerraba.
