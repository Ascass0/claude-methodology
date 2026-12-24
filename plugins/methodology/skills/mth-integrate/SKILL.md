---
name: mth-integrate
description: Integra la rama actual en su destino (hija en su padre, feature en development) con un merge commit tras los gates, sin PR/MR. Úsala con la rama terminada; nunca hagas merges, push a ramas protegidas ni gh pr merge a mano.
---

# Integración

`mth` es el comando del contexto de sesión (`$MTH`).

Principios: `mth principles git cerrar` antes de empezar.

## Pasos

1. Árbol limpio, commits hechos (skill `mth-commit`) y `HEAD` con exactamente lo que verificó `mth ready`; tras `mth sync` se repite `mth ready`.
2. `mth sync`. Si hay conflictos: resuélvelos, `git add`, `git commit --no-edit` y repite `mth sync`.
3. Rama de primer nivel: fragmento completo, spec en `implementada` (feat), revisión registrada (skill `mth-review`).
4. Integra:

```
mth integrate --title "feat(runner): ephemeral container per task" \
  --summary "Resumen en español: qué aporta la rama, decisiones relevantes y cómo se ha verificado."
```

- `--title`: cabecera Conventional Commits en inglés; será el asunto del merge commit.
- `--summary` (o `--summary-file`): español; abre el cuerpo del merge commit. Un resumen largo se escribe en `.work/merge-request/<rama>.md` y se pasa con `--summary-file`.

## Qué hace el script (en este orden; si algo falla, no se toca el remoto)

1. Comprueba que la rama contiene el último destino y que no tiene hijas abiertas.
2. Valida los mensajes de todos los commits de la rama.
3. Valida el fragmento de changelog (primer nivel).
4. `mth trace`.
5. Revisiones sin bloqueantes de ese contenido, o reutilizadas de otro que aportaba lo mismo.
6. Objetivos del plan y huella de `mth ready` igual al árbol de `HEAD`.
7. Tests (`commands.test`).
8. Antes de integrar en `development`, la CI de su último commit: en rojo solo entra una `fix/` suelta; desconocida, no se integra con `ci.required = true`.
9. Push de la rama, merge commit local en el destino (resumen, verificación y revisión en el mensaje), push y borrado de la rama. Sin PR/MR.

Es idempotente: si falla a mitad, corrige y vuelve a ejecutarlo. Si el destino avanzó, el merge local se deshace: `mth sync`, `mth ready` y repite. Si el remoto rechaza el push por protección, esa protección sobra: solo `main` va protegida.

## Vuelta de `main` con conflictos

`mth release` o `mth hotfix finish` crean `chore/merge-main-vX-Y-Z`: en ella, `git merge <remoto>/main`, resuelve, `mth ready`, `mth commit`, `mth integrate`, y repite el comando que publicaba.

## Hotfix

Una rama `hotfix/` de primer nivel no se integra: se publica con `mth hotfix finish` (skill `mth-release`).
