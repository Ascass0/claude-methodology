# ADR-0028 · Caché del intérprete del lanzador

- Estado: aceptado
- Fecha: 2026-12-02
- Categoría: process
- Formato: compacto

## Contexto

- El lanzador `plugins/methodology/scripts/mth` busca el primer Python ≥ 3.11 y arranca un intérprete por candidato para comprobar su versión antes del `exec`: ~62 ms por llamada, medidos ([ADR-0027](ADR-0027-python-como-unico-lenguaje-y-lanzador-sin-interprete-extra.md)).
- Con una caché de la ruta del intérprete el lanzador queda a +2 ms de Python directo.
- La caché decide qué ejecutable arranca `mth`: es una entrada no confiable ([SPEC-0029](../../features/SPEC-0029-rendimiento-de-arranque-y-contexto-inyectado.md), Seguridad).
- PRINCIPLES §5: fail-safe, y una caché obsoleta no puede saltarse una validación; la invalidación falla hacia «recalcular».
- `mth.py` ya comprueba `sys.version_info >= (3, 11)` y sale con mensaje si no se cumple.

## Decisión

1. El lanzador DEBE leer la ruta del intérprete de un fichero de caché, `$MTH_LAUNCHER_CACHE` o, por defecto, `${XDG_CACHE_HOME:-$HOME/.cache}/claude-methodology/launcher/interpreter`. [script: `plugins/methodology/scripts/mth`]
2. `MTH_PYTHON` DEBE tener prioridad: si apunta a un Python ≥ 3.11, el lanzador lo ejecuta sin consultar la caché. [script]
3. El lanzador DEBE usar la caché solo si contiene una única línea con una ruta absoluta a un fichero ejecutable cuyo nombre empieza por `python` (un ejecutable cualquiera, como `/bin/true`, haría que `mth` terminara en silencio con código 0); en cualquier otro caso la ignora y hace la búsqueda completa de hoy, con su orden de preferencia. [script]
4. Tras una búsqueda completa, el lanzador DEBE escribir la ruta elegida con un fichero temporal en el mismo directorio y un renombrado, con el directorio en 0700 y el fichero en 0600. Si no puede escribir, NO DEBE fallar. [script]
5. La caché NO DEBE guardar nada más que la ruta del intérprete. [script]
6. Si `mth.py` se ejecuta bajo el intérprete cacheado y es menor de 3.11, DEBE borrar la caché y relanzar el lanzador con la caché desactivada (`MTH_NO_CACHE=1`), sin mostrar error. [script: `plugins/methodology/scripts/mth.py`]
7. Con una caché válida el orden de preferencia entre versiones NO se evalúa: el intérprete cacheado se usa aunque haya uno más reciente. Borrar el fichero fuerza la búsqueda. [criterio]
8. La caché NO DEBE cubrir la configuración, los documentos ni `claude --version`. [criterio: `revisor-adr`]

## Rechazado

- Cachear también la versión del intérprete: obliga a invalidar con cada cambio del intérprete y no ahorra más que la ruta con la comprobación de `mth.py`.
- Comprobar el intérprete cacheado con otro intérprete antes del `exec`: repite el coste que se quiere quitar.
- Fijar el intérprete en la instalación del plugin: se rompe al cambiar de versión de Python o de máquina con la misma configuración.
- Una caché por repo en `.work/`: el intérprete es del usuario, no del repo, y se recalcularía en cada clon.
- Cachear la configuración o los documentos: la validación de configuración cuesta 0,54 ms y no justifica el riesgo de una caché obsoleta (§5).

## Consecuencias

- **+** El guard baja de ~97 a ~30 ms y cada comando a +2 ms de Python directo.
- **−** Con caché válida la preferencia por el Python más reciente deja de aplicarse hasta borrar el fichero.
- **riesgo** Una caché alterada podría apuntar a otro ejecutable → quien puede escribir en la caché del usuario ya puede escribir en su `PATH` y su shell, así que no se amplían privilegios; el contenido se valida (única línea, ruta absoluta, ejecutable) y los permisos son 0700 y 0600.
- **riesgo** El lanzador recuerda el intérprete que resuelve el `PATH` de la llamada: si la persona activa un entorno de un repo hostil (venv, `.envrc`), esa ruta pasa a la caché de todos los repos → el nombre `python*` y la ruta absoluta no lo impiden; es el mismo privilegio que ya tiene quien controla el `PATH`, y borrar el fichero de la caché lo deshace.
- **riesgo** Un intérprete reemplazado por uno anterior → `mth.py` lo detecta, borra la caché y recalcula sin fallar (decisión 6).

## Impone

- [script] `plugins/methodology/scripts/mth` y `plugins/methodology/scripts/mth.py`.
- [criterio] `revisor-seguridad` comprueba que la caché se trata como entrada no confiable; `revisor-fallos` que toda invalidación recalcula.
