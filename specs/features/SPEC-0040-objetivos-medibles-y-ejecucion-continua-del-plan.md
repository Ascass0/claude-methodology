# SPEC-0040 · Objetivos medibles y ejecución continua del plan

- Estado: implementada
- Fecha: 2026-12-24
- Formato: compacto
- ADRs: [ADR-0041](../adr/process/ADR-0041-objetivos-medibles-y-ejecucion-continua-del-plan.md)
- Sustituye a: —
- Seguridad: entrada externa

## Contexto

- Con un plan aprobado, el agente puede parar a preguntar si continúa, y los criterios de cierre de un plan no se pueden comprobar ([ADR-0041](../adr/process/ADR-0041-objetivos-medibles-y-ejecucion-continua-del-plan.md)).

## Objetivo

1. Cada plan declara objetivos medibles y una rama no se fusiona sin cumplir los suyos.
2. Con un plan general acordado, el desarrollo no se detiene hasta cumplir sus objetivos.

## Fuera de alcance

- Medir la calidad de un objetivo: que sea el correcto es criterio de quien acuerda el plan.
- Lanzar o reanudar sesiones por su cuenta.

## Comportamiento

- **Plan general:** sección `## Objetivos` con la tabla `ID | Fase | Objetivo funcional | Se comprueba con`; IDs `O-NN`. Cada fase tiene al menos un objetivo. Se describe funcionalidad, no código.
- **Plan de rama:** sección `## Objetivos` con la tabla `ID | Objetivo | Comprobación`; IDs `B-NN`. La comprobación es un comando entre comillas invertidas que termina con código 0 si el objetivo se cumple.
- **`mth plan goals`:** ejecuta las comprobaciones del plan de la rama actual, con timeout, y muestra cada resultado.
- **Límites de las comprobaciones:** 10 minutos y 10 MB de salida; no cambian commits ni ficheros versionados; no se ejecutan las de un plan versionado. El filtro del guard lee el texto del comando: no es una frontera de seguridad.
- **Gate:** `mth integrate` de una hija o una suelta exige todas sus comprobaciones en verde. El de la padre exige además cada `O-NN` marcado como cumplido en el Registro de ejecución con la evidencia.
- **Hook `Stop`:** bloquea el final del turno e indica el siguiente paso cuando se cumple todo:
  - la rama actual es de un plan `en curso` (la listada o una hija suya),
  - `autonomy.level = "full"`,
  - el plan no está en pausa.
- **Sin progreso:** tras 3 bloqueos seguidos sin cambios en `HEAD`, el árbol ni el plan, deja terminar y avisa.
- **Pausa:** `mth plan pause PLAN-NNNN --reason <motivo> "<texto>"` y `mth plan resume PLAN-NNNN`. Motivos: `contradiccion`, `fallos`, `irreversible`, `cambio-de-plan`, `persona`.
- **`mth plan done`:** rechaza un plan general con objetivos sin cumplir, salvo `--abandon`.
- **Instrucciones:** el contexto de sesión, PRINCIPLES §11 y las skills dicen que no se pregunta si continuar.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Una comprobación falla, tarda o no se puede lanzar | El objetivo no está cumplido | AC-03 |
| FM-02 | El hook `Stop` falla al leer el repo o el plan | Deja terminar y avisa: no puede atrapar la sesión | AC-08 |
| FM-03 | Bucle sin progreso | Deja terminar al tercer bloqueo | AC-07 |
| FM-04 | Comprobación con un comando que el guard prohíbe o que la autonomía pide confirmar | No se ejecuta | AC-09 |
| FM-05 | Plan o tabla de objetivos dañados | No se fusiona | AC-02, AC-03 |
| FM-06 | Comprobación interrumpida, con salida desmedida o con procesos en segundo plano | Se mata su grupo de procesos, también ante SIGTERM o SIGHUP; con SIGKILL puede quedar huérfano | AC-03 |
| FM-07 | Comprobación que cambia commits o ficheros versionados | No se fusiona | AC-03 |
| FM-08 | Plan versionado o alcanzado por un enlace simbólico | No se ejecuta ni bloquea el turno | AC-09 |
| FM-09 | Estado del hook dañado | Se reinicia y deja terminar ese turno | AC-08 |

## Criterios de aceptación

- **AC-01**: SI un plan general tiene una fase sin objetivo o un objetivo sin comprobación, ENTONCES `mth plan agree` DEBE rechazarlo.
- **AC-02**: SI un plan de rama no tiene objetivos con comando, ENTONCES `mth` DEBE rechazar la creación de la rama.
- **AC-03**: SI una comprobación no termina con código 0, ENTONCES `mth integrate` NO DEBE fusionar la rama.
- **AC-04**: SI un `O-NN` no está cumplido con evidencia, ENTONCES `mth integrate` NO DEBE integrar la padre.
- **AC-05**: MIENTRAS haya un plan `en curso` de la rama actual, sin pausa y con autonomía `full`, el hook `Stop` DEBE bloquear el final del turno.
- **AC-06**: CUANDO el plan se pausa con un motivo válido, el hook `Stop` DEBE dejar terminar.
- **AC-07**: CUANDO hay 3 bloqueos sin progreso, el hook `Stop` DEBE dejar terminar.
- **AC-08**: SI el hook `Stop` falla, ENTONCES DEBE dejar terminar.
- **AC-09** [SEG]: SI una comprobación contiene un comando que el guard bloquea, ENTONCES `mth` NO DEBE ejecutarla.
