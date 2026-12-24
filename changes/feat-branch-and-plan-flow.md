---
bump: minor
refs: SPEC-0037, SPEC-0038, SPEC-0039, SPEC-0040, SPEC-0041
---
### Cambiado
- Al actualizar, toda rama abierta exige `mth ready` antes de su siguiente commit o integración, y `mth integrate` fusiona sin PR/MR salvo hacia `main`.
- Flujo de ramas, planes y commits: ramas padre e hijas, plan general y planes de rama, verificación antes de commitear e integración sin PR/MR salvo hacia `main`.
- Los planes declaran objetivos medibles y, con el plan general acordado, el desarrollo sigue sin preguntar hasta cumplirlos.
- Solo `main` queda protegida en la forja. En un repo ya adoptado, la protección de `development` se retira con `mth github --unprotect-development`, tras tu confirmación; `mth update` la señala junto con el cambio de flujo y una CI que no corra en cada push.
- Adoptar o actualizar un repo deja el autocompactado del contexto al 40 % en `.claude/settings.json`, salvo que ya declare otro valor.
