---
name: mth-branch
description: Crea ramas de trabajo (feat, fix, chore, hotfix, prefijos del repo, ramas hijas con --). Úsala al empezar un cambio, al dividir una feature o si estás en main o development y necesitas modificar algo.
---

# Ramas

`mth` es el comando del contexto de sesión (`$MTH`). Nunca crees ramas con `git checkout -b` directamente.

## Primer nivel

```
mth branch feat <slug> --plan PLAN-NNNN                    # desde development
mth branch fix <slug> --plan PLAN-NNNN [--spec SPEC-NNNN]  # desde development
mth branch chore <slug>                   # desde development
mth branch hotfix <slug> --plan PLAN-NNNN [--spec ...]     # desde main
mth branch <prefijo-extra> <slug>         # según [branches.extra]
```

`--plan` es obligatorio en los tipos de `plans.required_for` (por defecto `feat`, `fix` y `hotfix`): el plan debe estar `acordado` (skill `mth-plan`). La rama se registra en el plan, en `.work/plans/` (local). Sin plan acordado, `mth branch` no crea la rama; `mth integrate` y `mth hotfix finish` exigen además que la rama figure en un plan en curso.

Slug: minúsculas, dígitos y guiones (`ephemeral-runner`). Crea la rama sincronizada con su base, la sube al remoto y, en los tipos de `changes.required_for` (por defecto `feat`, `fix` y `hotfix`), crea el fragmento `changes/<tipo>-<slug>.md` que completarás antes de integrar. En una `feat` con plan general la padre nace sin cambios: el fragmento lo crea `mth` al abrir la hija de documentación, y la spec creada en ella (skill `mth-spec`) se enlaza sola.

## Ramas hijas

- Solo cuelgan de una `feat/`.
- Cada una necesita antes su plan de rama completo (`mth plan child PLAN-NNNN <tipo>-<slug>`).
- La primera es la de documentación (`docs-…`): hasta integrarla no se crea otra.
- La padre no recibe commits propios; el fragmento de changelog nace en la hija de documentación.
- La padre se integra con todas las fases integradas o descartadas en el «Registro de ejecución» (``Descartada: `tipo-slug` — motivo``).

Desde la rama padre: `mth branch fix cleanup-timeout --child` → `feat/ephemeral-runner--fix-cleanup-timeout`.

Tipos: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`. Una feature se desarrolla en hijas: las de las fases del plan general, más un `fix` si aparece. Las hijas no llevan fragmento; pasan sus revisores antes de commitear y se integran en su padre con `mth integrate`.

## Reglas

- Una rama padre no se integra con hijas abiertas (`mth integrate` lo bloquea).
- Si la rama destino avanza, `mth sync` (merge, nunca rebase).
