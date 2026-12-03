---
bump: minor
refs: SPEC-0036, ADR-0037
---
### Añadido
- Una revisión limpia se reutiliza mientras la rama aporte lo mismo: `mth review record` guarda la huella de lo que aporta la rama, y `mth integrate`, `mth hotfix finish` y `mth review status` aceptan el registro limpio de otro commit de la misma rama con la misma huella. Un merge de `mth sync` o una enmienda de mensaje que no cambian lo aportado ya no obligan a repetir las revisiones; `mth review status` y el PR marcan cada una como «reutilizada» e indican el commit de origen.
