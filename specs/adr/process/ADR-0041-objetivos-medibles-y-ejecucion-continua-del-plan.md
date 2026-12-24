# ADR-0041 · Objetivos medibles y ejecución continua del plan

- Estado: aceptado
- Fecha: 2026-12-24
- Categoría: process
- Formato: compacto

## Contexto

- La persona solo aprueba el plan general y no quiere que se le pregunte si continuar.
- Con el plan aprobado, el agente paró a preguntar: ninguna regla ni mecanismo lo impedía.
- «Completa cuando» en prosa no dice cuándo se puede fusionar una rama.

## Decisión

1. Con un plan general acordado, el agente NO DEBE preguntar si continúa: DEBE seguir hasta cumplir sus objetivos.
2. Solo DEBE detenerse por contradicción, tres fallos por la misma causa, algo irreversible, necesidad de cambiar el plan general o petición de la persona, y DEBE anotar la pausa en el plan.
3. Todo plan DEBE tener objetivos medibles: funcionales en el general y comprobables por comando en el de rama.
4. Una rama NO DEBE fusionarse sin cumplir sus objetivos.
5. Un hook `Stop` DEBE imponer el punto 1.

Modifica [ADR-0038](ADR-0038-planes-en-dos-niveles.md) (formato de los planes).

Modifica PRINCIPLES:

- §11: se añade «con un plan acordado no se pregunta si continuar».

Detalle en [SPEC-0040](../../features/SPEC-0040-objetivos-medibles-y-ejecucion-continua-del-plan.md).

## Rechazado

- Solo escribirlo en las instrucciones: el agente ya se lo saltó.
- Objetivos en prosa revisados por un agente: no son reproducibles.
- Bloquear siempre hasta terminar: atraparía la sesión ante un fallo real.

## Consecuencias

- **+** El desarrollo avanza solo y se sabe cuándo una rama está lista.
- **−** Escribir comprobaciones antes de desarrollar; el hook puede insistir en una conversación ajena hecha sobre una rama del plan.
- **riesgo** Una comprobación ejecuta comandos de un fichero local → solo planes de `.work/`, filtrados por el guard y con timeout.
- **riesgo** Comprobaciones triviales para pasar el gate → la revisión compara objetivos y diff.

## Impone

- [hook] `Stop` en `hooks/hooks.json` y `mthlib/stopgate.py`.
- [script] `mthlib/plans.py`, `mthlib/flow.py`.
- [criterio] PRINCIPLES §11; skills `mth-plan`, `mth-develop`; contexto de sesión.
