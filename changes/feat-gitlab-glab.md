---
bump: minor
refs: SPEC-0034, ADR-0035
---
### Añadido
- Soporte completo de GitLab: con `forge = gitlab`, `mth integrate`, `mth release` y `mth hotfix finish` abren el MR, esperan el pipeline, fusionan con merge commit, etiquetan y publican la release de GitLab con `glab`, igual que con GitHub usan `gh`. `glab` debe estar instalado y autenticado contra el host del remoto; si no, `mth` falla con el motivo y la pista.
- La CI de secretos también existe en GitLab: con `secrets.ci = "on"`, `mth` escribe `.gitlab/ci/secrets.yml` (nunca toca tu `.gitlab-ci.yml`; añade tú el `include:` y `mth init`, `mth update` y `mth doctor` te lo recuerdan).
- `mth doctor` comprueba `glab` con GitLab, y la adopción deduce `ci` por la presencia de `.gitlab-ci.yml`.

### Cambiado
- Con `forge = gitlab`, el camino manual de la versión anterior ya no existe: queda solo para `forge = none`. Antes de fusionar, `mth` exige que el proyecto GitLab use «Merge commit» y «Pipelines must succeed».

### Corregido
- `mth update` incluye en su commit el fichero de CI de secretos que escribe, también con GitHub.
