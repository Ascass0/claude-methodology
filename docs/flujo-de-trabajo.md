# Flujo de ramas, planes y commits

## Ramas

```
main                 solo versiones finales; única protegida, por PR/MR
 └ development|dev   solo funcionalidades completas y funcionales
    ├ feat/x         padre de una feature
    │  ├ feat/x--docs-…   primera hija, siempre
    │  └ feat/x--feat-…   desarrollo (también fix, refactor, test, chore)
    └ fix/y          corrección pequeña, sin hijas
hotfix/z             única excepción: sale de main y vuelve a main
```

Los nombres de ramas y el formato de los mensajes no cambian. Al fusionar, la rama se borra y su camino queda en la historia.

## Planificar

| Plan | Qué fija | Quién lo aprueba |
|---|---|---|
| General | Objetivo, decisiones y ramas previstas | La persona, tras resolver sus preguntas |
| De rama | Tareas, ficheros, pruebas y commits previstos | Nadie: lo escribe la IA antes de empezar la rama (en `hotfix/` lo aprueba la persona) |

Los planes viven en `.work/`, local: nunca se commitean ni se suben. Lo decidido queda en specs y ADR.

## Desarrollar una feature

1. Plan general acordado.
2. Rama padre desde `development`.
3. Hija de documentación: specs, ADR y documentación. Se fusiona en la padre.
4. Por cada hija de desarrollo: plan de rama, desarrollo completo sin commitear, verificación y revisión, commits temáticos, merge en la padre.
5. Comprobación del conjunto y merge de la padre en `development`.

## Objetivos y continuidad

- Cada plan tiene objetivos medibles: funcionales en el general, comprobables por comando en el de rama.
- `mth plan goals` ejecuta las comprobaciones; `mth plan pause` y `resume` detienen y reanudan la ejecución continua.
- Una rama se fusiona solo con los suyos cumplidos.
- Con el plan general acordado no se pregunta si continuar. Se para solo por contradicción, tres fallos iguales, algo irreversible, cambio del plan o petición de la persona.

## Commits

- Primero se termina y se comprueba todo; después se reparte en commits.
- Cada commit agrupa un tema. No hay commits atómicos ni commits para arreglar un commit anterior de la misma rama.

## Integrar y publicar

- Hacia una padre o `development`: merge commit local y push, sin PR/MR.
- La CI de `development` corre tras el push. En rojo, solo entra una `fix/` suelta.
- Hacia `main`: PR/MR con la CI en verde.

## Referencias

- Planes: [SPEC-0037](../specs/features/SPEC-0037-planes-en-dos-niveles.md)
- Verificar antes de commitear: [SPEC-0038](../specs/features/SPEC-0038-verificar-antes-de-commitear.md)
- Integración y protección: [SPEC-0039](../specs/features/SPEC-0039-integracion-local-y-unica-rama-protegida.md)
- Objetivos y ejecución continua: [SPEC-0040](../specs/features/SPEC-0040-objetivos-medibles-y-ejecucion-continua-del-plan.md)

## Comandos

| Paso | Comando |
|---|---|
| Plan general de una feature, y visto bueno | `mth plan new <slug>` · `mth plan agree PLAN-NNNN` |
| Plan de una `fix/` o `hotfix/` | `mth plan new <slug> --single` (el de `hotfix/` se acuerda con `agree`) |
| Rama padre o suelta | `mth branch <tipo> <slug> --plan PLAN-NNNN` |
| Plan y rama de una hija, desde la padre | `mth plan child PLAN-NNNN <tipo>-<slug>` · `mth branch <tipo> <slug> --child` |
| Comprobar los objetivos del plan | `mth plan goals` |
| Verificar, commitear e integrar | `mth ready` · `mth commit` · `mth integrate` |
| Detener un plan en curso y retomarlo | `mth plan pause PLAN-NNNN --reason <motivo>` · `mth plan resume PLAN-NNNN` |

Con un plan en curso sin pausa, el hook `Stop` no deja cerrar el turno ([SPEC-0040](../specs/features/SPEC-0040-objetivos-medibles-y-ejecucion-continua-del-plan.md)).
