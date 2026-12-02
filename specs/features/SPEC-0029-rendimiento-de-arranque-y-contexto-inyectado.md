# SPEC-0029 · Rendimiento de arranque y contexto inyectado

- Estado: aprobada
- Fecha: 2026-12-02
- Formato: compacto
- ADRs: [ADR-0027](../adr/process/ADR-0027-python-como-unico-lenguaje-y-lanzador-sin-interprete-extra.md), [ADR-0028](../adr/process/ADR-0028-cache-del-interprete-del-lanzador.md), [ADR-0029](../adr/process/ADR-0029-entrega-del-contexto-por-fase.md)
- Sustituye a: —
- Seguridad: entrada externa

## Contexto

- La 0.19.0 fijó objetivos de latencia (`status` < 90 ms, sesión < 100 ms, `trace` < 250 ms) que solo constan en el CHANGELOG y no se alcanzaron. No hay objetivo de memoria ni tope actual de contexto.
- Medido (mediana con el lanzador `sh`, WSL2, `bench/mth_bench.py`): guard 97 ms, `status` 164, sesión 164, `trace` 248, `commit-msg` 129. Con Python directo: 31, 101, 99, 184, 63.
- El lanzador cuesta ~62 ms por llamada: un intérprete extra para comprobar la versión y búsquedas fallidas en el `PATH`.
- `config.load` cuesta 0,54 ms; lo que pesa es importar `config` y lo que arrastra, sin que se pueda evitar sin cambiar contratos. `trace._references` cuesta 33 ms. Sesión y `status` repiten llamadas a git y cargan la configuración dos veces.
- Lo siempre cargado en el modelo pesa 2.836 tokens estimados (caracteres / 4) frente a 2.430 en la 0.12.0: +16,7 %. [SPEC-0018](SPEC-0018-formato-compacto-de-specs-y-adr.md) AC-08 compara con la 0.11.0 y no lo detecta.
- `core.md` manda leer `PRINCIPLES.md` entero antes de la primera tarea: una sesión carga en la práctica ~8,3 k tokens. De sus 107 reglas con marca, 41 las impone una herramienta (`[script]`, `[hook]`, `[GitHub]`) y 66 son de criterio, que solo importan en la fase en que se aplican.
- `mth agents list` repite al modelo las descripciones que ya recibe en el listado de agentes.

## Objetivo

- El arranque de los comandos y hooks de `mth` tarda menos, con el comportamiento observable intacto salvo `mth agents list`.
- El modelo carga las reglas de criterio de la fase en que trabaja, no `PRINCIPLES.md` entero, y las reglas que impone una herramienta se aprenden en su rechazo ([ADR-0029](../adr/process/ADR-0029-entrega-del-contexto-por-fase.md)). Lo siempre cargado baja por diseño y no puede crecer sin que un test lo detenga.
- Ninguna regla de la metodología se pierde al compactar.
- Las cifras de referencia salen de un benchmark reproducible fuera de la suite.

## Fuera de alcance

- Reimplementar nada en otro lenguaje ([ADR-0027](../adr/process/ADR-0027-python-como-unico-lenguaje-y-lanzador-sin-interprete-extra.md)).
- Cambiar el código del guard de `Bash`: su objetivo se cumple con el lanzador.
- Cachear la configuración, los documentos o `claude --version`.
- Acortar las salidas de `status`, `trace` y sesión.
- Cambiar los apartados de `PRINCIPLES.md` que leen los subagentes, o el propio documento para personas y revisores.
- Acortar las descripciones de skills y agentes para cumplir una cifra.
- Tests de umbral de tiempo en la suite: los tiempos no son deterministas.
- Objetivo numérico de memoria: solo no regresión.

## Comportamiento

- Lanzador: la caché del intérprete la define [ADR-0028](../adr/process/ADR-0028-cache-del-interprete-del-lanzador.md).
- `mth.py`: bajo un intérprete cacheado menor de 3.11, borra la entrada y relanza la búsqueda completa.
- `check-msg`: no importa `audit`, `adoption`, `survey` ni `cli` y carga la configuración una sola vez.
- Sesión y `status`: una carga de configuración y ningún comando git repetido por proceso.
- `trace`: misma salida, mismo orden y mismo código de salida; resuelve las referencias en una pasada por documento.
- Fases de principios ([ADR-0029](../adr/process/ADR-0029-entrega-del-contexto-por-fase.md)): `nucleo`, `planificar`, `implementar`, `testear`, `documentar`, `git`, `revisar` y `cerrar`; cada sección de `PRINCIPLES.md` declara las suyas.
- `mth principles <fase>`: imprime las secciones de la fase sin las reglas únicamente mecánicas; `mth principles --list` muestra las fases con sus secciones.
- `core.md`: solo lo que aplica en toda fase y el remite a `mth principles`; las skills `mth-*` declaran las fases que cargan.
- Contexto: lo siempre cargado es `core.md`, `claude-block.md`, las descripciones de las skills y las de los agentes instalados. Se mide como caracteres / 4.
- `mth agents list`: muestra nombre, versión, rol, modelo sugerido y estado de cada agente, sin su descripción.
- Objetivos de latencia, medidos con el lanzador, mediana en esta máquina, solo informativos (`bench/mth_bench.py`):

| Caso | Hoy (ms) | Objetivo (ms) |
|---|---|---|
| `status` | 164 | < 90 |
| sesión | 164 | < 100 |
| `trace` | 248 | < 250 |
| guard | 97 | < 35 |

- Una mejora de latencia solo cuenta si supera el IQR de la línea base. El RSS pico no puede crecer.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Caché del intérprete vacía, corrupta, con varias líneas o con una ruta inexistente o no ejecutable | Se ignora y se hace la búsqueda completa | AC-03 |
| FM-02 | El intérprete cacheado ya es menor de 3.11 | Se borra la entrada y se repite la búsqueda completa sin error | AC-06 |
| FM-03 | No hay Python ≥ 3.11 | Mismo mensaje y código de salida 1 que hoy | AC-07 |
| FM-04 | El directorio de la caché no se puede escribir | El comando se ejecuta sin caché | AC-05 |
| FM-05 | Se pierde una regla al reorganizar el contexto, o ninguna fase la carga | El test de inventario falla | AC-16 |
| FM-06 | Lo siempre cargado supera su tamaño de cierre | El test de presupuesto falla | AC-21 |
| FM-07 | Configuración inválida tras recortar imports | Mismo mensaje y mismo código de salida que antes | AC-13 |
| FM-08 | `trace` cambia hallazgos, orden o código al reestructurar la lectura | El test de salida falla | AC-12 |
| FM-09 | `mth principles` recibe una fase que no existe | Error con las fases válidas y sin imprimir reglas | AC-15 |
| FM-10 | Una sección de `PRINCIPLES.md` no declara fase o declara una desconocida | `mth principles` rechaza el documento y un test de la suite lo comprueba | AC-18 |
| FM-11 | Una skill declara una fase que no existe | El test de skills falla | AC-20 |

## Criterios de aceptación

- **AC-01**: CUANDO hay una caché válida del intérprete, el lanzador DEBE ejecutar `mth.py` con ese intérprete sin arrancar ningún otro.
- **AC-02**: CUANDO `MTH_PYTHON` apunta a un Python ≥ 3.11, el lanzador DEBE ejecutarlo sin consultar la caché.
- **AC-03** [SEG]: SI la caché no contiene una única línea con una ruta absoluta a un fichero ejecutable, ENTONCES el lanzador DEBE ignorarla y hacer la búsqueda completa.
- **AC-04**: CUANDO la búsqueda completa elige un intérprete, el lanzador DEBE guardar su ruta en la caché con renombrado atómico y permisos solo del usuario.
- **AC-05**: SI la caché no se puede escribir, ENTONCES el lanzador DEBE ejecutar `mth` igualmente.
- **AC-06**: SI el intérprete cacheado es menor de 3.11, ENTONCES `mth` DEBE borrar la caché y repetir la búsqueda completa sin mostrar error.
- **AC-07**: SI no hay ningún Python ≥ 3.11, ENTONCES el lanzador DEBE mostrar el mismo mensaje y salir con código 1.
- **AC-08**: CUANDO se ejecuta `check-msg`, `mth` NO DEBE importar los módulos `audit`, `adoption`, `survey` ni `cli` y DEBE cargar la configuración una sola vez.
- **AC-09**: CUANDO se ejecutan la sesión o `status`, `mth` DEBE cargar la configuración una sola vez por proceso.
- **AC-10**: CUANDO se ejecutan la sesión o `status`, `mth` NO DEBE lanzar dos veces el mismo comando git con los mismos argumentos.
- **AC-11**: CUANDO se ejecuta `trace`, `mth` DEBE leer cada documento una sola vez.
- **AC-12**: CUANDO `trace` corre sobre los repos de prueba, `mth` DEBE dar los mismos hallazgos, en el mismo orden y con el mismo código de salida que antes de esta spec.
- **AC-13**: SI la configuración es inválida, ENTONCES `mth` DEBE dar el mismo mensaje y el mismo código de salida que antes de esta spec.
- **AC-14**: CUANDO se ejecuta `mth principles <fase>`, `mth` DEBE imprimir el encabezado de cada sección de la fase y todo lo que no sea una regla únicamente mecánica, y NO DEBE imprimir ninguna regla cuya única imposición sea `[script]`, `[hook]` o `[GitHub]`.
- **AC-15**: SI la fase no existe, ENTONCES `mth principles` DEBE salir con error, listar las fases válidas y no imprimir ninguna regla.
- **AC-16**: `mth` DEBE conservar cada regla del inventario, cargada por la fase que el inventario indica: las palabras normativas de cada sección de `PRINCIPLES.md`, las reglas y paradas de `core.md`, los puntos del bloque de `CLAUDE.md` y el disparador de cada skill y agente.
- **AC-17**: CUANDO se ejecuta `mth agents list`, `mth` DEBE mostrar los datos de cada agente salvo su descripción y NO DEBE imprimir ninguna descripción.
- **AC-18**: SI una sección de `PRINCIPLES.md` no declara al menos una fase o declara una desconocida, ENTONCES `mth principles` DEBE rechazar el documento con un error que nombra la sección.
- **AC-19**: `core.md` NO DEBE ordenar leer `PRINCIPLES.md` completo ni repetir reglas de las fases distintas de `nucleo`, salvo las convenciones transversales (idioma, directorio de trabajo); DEBE remitir a `mth principles`.
- **AC-20**: CADA skill `mth-*` que dependa de reglas de criterio DEBE declarar las fases que carga con una línea `Principios: mth principles <fase>`, y esas fases DEBEN existir.
- **AC-21**: `mth` NO DEBE hacer crecer lo siempre cargado por encima de su tamaño al cerrar esta feature.

## Notas

- AC-08 sustituyó a «`check-msg` no importa `inspect`»: `inspect` llega vía `dataclasses` en 8 módulos que `config.load` necesita para validar; evitarlo exigía reescribir 11 dataclasses por ~5 ms y cambiar contratos compartidos.
- `PRINCIPLES.md` cambia en dos cosas que esta spec dejó fuera de alcance: las fases por sección (necesarias para `mth principles`) y la marca `[criterio]` añadida a tres reglas que también dependen del juicio (§1 spec aprobada, §9 protección de `main` y `development`, §11 confirmación no sorteada), para que su fase las cargue aunque un script también las imponga.
- Los tokens son una estimación comparable antes y después, no una cifra del tokenizador real.
- AC-21 es un trinquete contra la regresión, no el objetivo: el objetivo es el diseño por fases. Su valor es el tamaño medido al cerrar T-16 del plan.
- `core.md` ya no repite las reglas de `PRINCIPLES.md` (SOLID, excepciones, revisión con contexto limpio): viven en su fase. El idioma y el directorio de trabajo no son de una fase y se quedan en `core.md` como convenciones transversales. Las que impone una herramienta (integrar con `mth`, plan antes de la rama, spec antes de la feature, un test por criterio, formato compacto) se aprenden en su rechazo, y AC-16 comprueba que ese rechazo existe. Por eso SPEC-0018 AC-09 deja de exigir la lista de reglas de `core.md` y conserva la de paradas.
- La medición cuenta solo los agentes instalados en un repo; el catálogo completo sobrestima lo que carga uno real.
- Los subagentes no ejecutan `mth` (su guard solo les deja leer git): siguen leyendo `PRINCIPLES.md` por apartados, como nombra cada agente.
- Parte del ahorro del lanzador depende del `PATH` de WSL2 (23 de 50 entradas en `/mnt/c`): en Linux nativo sería de ~15 ms, dato simulado.
