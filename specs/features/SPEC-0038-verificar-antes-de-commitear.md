# SPEC-0038 · Verificar antes de commitear

- Estado: implementada
- Fecha: 2026-12-24
- Formato: compacto
- ADRs: [ADR-0039](../adr/process/ADR-0039-verificar-antes-de-commitear.md)
- Sustituye a: —
- Seguridad: entrada externa

## Contexto

- La revisión ocurre sobre commits ya hechos y cada hallazgo acaba en un commit de corrección ([ADR-0039](../adr/process/ADR-0039-verificar-antes-de-commitear.md)).

## Objetivo

1. En cada rama se desarrolla, se prueba y se revisa sin commitear; después se commitea por temas.
2. Lo que se integra es exactamente lo que se verificó.

## Fuera de alcance

- Bloquear por cómo se agrupan los commits: el aviso de agrupación sigue sin bloquear.
- Verificar cada commit por separado.

## Comportamiento

- **`mth ready`:** ejecuta `commands.precommit`, tests, `mth trace` y secretos sobre el árbol de trabajo, y exige los registros de revisión que apliquen. Si todo pasa, registra la huella.
- **Huella verificada:** el árbol git del directorio de trabajo, con los ficheros no ignorados sin seguimiento, sin `.work/`. No cambia al repartirlo en varios commits.
- **Huella de revisión:** la de lo aportado ([ADR-0037](../adr/process/ADR-0037-reutilizacion-de-revisiones-por-huella-del-diff.md)) calculada sobre el árbol de trabajo. `mth review record` la guarda y `mth ready` solo acepta registros con la actual.
- **Registro de una revisión:** `mth review record --tree <árbol>` con el árbol que vio el revisor, el que muestra `mth review status`; si difiere del actual, se rechaza.
- **Ramas:** toda rama de trabajo usa `mth ready`, también `chore/` y las hijas.
- **`mth commit`:** exige que la huella actual sea la registrada.
- **`mth integrate` y `mth hotfix finish`:** exigen árbol limpio y que el árbol de `HEAD` sea la huella registrada.
- **Tras `mth sync`** cambia la huella verificada y se repite `mth ready`; las revisiones valen si lo aportado no cambió.
- **Transición:** se aplica a toda rama desde que la versión está instalada; `mth update` lo informa como brecha.
- **Revisión por rama:**

| Rama | Revisión en `mth ready` |
|---|---|
| Hija | Los revisores que apliquen a su diff, si el tipo de la padre está en `review.required_for` |
| Padre (`feat/` cuyo plan general tiene `Rama hija`) | `verificador` y `revisor-seguridad` sobre el conjunto, los que estén en `review.agents` |
| `fix/`, `hotfix/` y `feat/` con plan anterior | Los revisores que apliquen |
| `chore/` | Ninguna |

- Si ninguno de los dos está configurado, la padre pasa los revisores que apliquen a su diff.
- Un fallo en la comprobación de la padre se corrige en una hija `fix`.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Se edita algo después de `mth ready` | `mth commit` rechaza | AC-03 |
| FM-02 | Commit con `git commit` sin verificar | `mth integrate` rechaza | AC-04 |
| FM-03 | No se puede calcular la huella (git falla o tarda) | Falla cerrado; nada se da por verificado | AC-07 |
| FM-04 | Se commitea solo parte y se integra | Árbol sucio: `mth integrate` rechaza | AC-04 |
| FM-05 | Registro de huella corrupto | Se trata como ausente | AC-07 |
| FM-06 | Edición después de revisar, antes o después de registrar | Se rechaza el registro; revisión nueva | AC-08 |
| FM-07 | Reanudar un hotfix con commits además del de versión | No se publica | AC-04 |

## Criterios de aceptación

- **AC-01**: CUANDO `mth ready` supera todos los pasos, `mth` DEBE registrar la huella del árbol de trabajo.
- **AC-02**: SI un paso de `mth ready` falla o falta una revisión exigida, ENTONCES `mth` NO DEBE registrar la huella.
- **AC-03**: SI la huella actual difiere de la registrada, ENTONCES `mth commit` DEBE rechazar el commit.
- **AC-04**: SI el árbol de `HEAD` difiere de la huella registrada o hay cambios sin commitear, ENTONCES `mth integrate` DEBE rechazar.
- **AC-05**: CUANDO el árbol verificado se reparte en varios commits, `mth commit` DEBE aceptar cada uno sin repetir `mth ready`.
- **AC-06**: CUANDO la rama es una padre, `mth ready` DEBE exigir solo `verificador` y `revisor-seguridad`, los configurados.
- **AC-08**: SI lo aportado cambia después de una revisión, ENTONCES `mth ready` DEBE exigir una nueva.
- **AC-09**: CUANDO un `mth sync` no cambia lo aportado, `mth ready` DEBE aceptar las revisiones ya registradas.
- **AC-07** [SEG]: SI la huella no se puede calcular o su registro es ilegible, ENTONCES `mth` DEBE fallar cerrado.
