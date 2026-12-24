# ADR-0035 · Soporte de GitLab con glab

- Estado: aceptado
- Fecha: 2026-12-03
- Categoría: process
- Formato: compacto

## Contexto

- [ADR-0012](ADR-0012-forja-configurable.md) dejó GitLab en un camino manual (`mth` hace la parte local, la persona la de la forja) y pidió un ADR propio cuando hubiera demanda. La hay: se quiere usar el plugin de extremo a extremo en GitLab.
- GitLab es la segunda variante real de forja: justifica abstraer la capa (SOLID O) en lugar de duplicar `flow.py`.
- Fail-safe: sin la CI comprobada no se integra. Fail-fast: una configuración que no sirve se rechaza con su motivo, no se degrada en silencio.
- Seguridad: `glab` lee tokens del entorno o de su configuración; `mth` no los muestra ni los registra.

## Decisión

1. Una frontera de forja con las operaciones que usan `integrate`, `release` y `hotfix finish`: comprobar que la CLI sirve, buscar o crear la petición, esperar la CI, fusionar con merge commit y publicar la release. `GitHub` (`gh`) y `GitLab` (`glab`) la implementan; `Ctx` elige la implementación según `forge`. `flow.py` NO DEBE llamar a `gh` ni a `glab` directamente.
2. Con `forge = gitlab`, `mth` DEBE usar `glab`: en el `PATH` y autenticado contra el host del remoto. Si no, DEBE fallar con el motivo y la pista; NO DEBE volver al camino manual. El camino manual de ADR-0012 punto 3 queda solo para `forge = none`.
3. `mth integrate`, `mth release` y `mth hotfix finish` con `gitlab` DEBEN hacer lo mismo que con `github`: abrir el MR (idempotente), esperar el pipeline, fusionar con merge commit, etiquetar y publicar la release, y volver a `development`.
4. Antes de fusionar, `mth` DEBE comprobar que el proyecto GitLab usa merge commit y exige que el pipeline termine con éxito; si no, DEBE fallar sin fusionar. NO DEBE haber equivalente a `mth github` para GitLab: los ajustes del proyecto quedan documentados.
5. Un pipeline en rojo NO DEBE fusionar. Sin pipeline, falla con `ci.required = true` y avisa con `false`, como con GitHub.
6. CI de secretos con `gitlab` y `secrets.ci = "on"`: `mth` DEBE escribir un fichero propio marcado, `.gitlab/ci/secrets.yml`, con `gitleaks` de versión y suma fijadas y un límite de tiempo, y pedir a la persona que lo incluya con `include:` en su `.gitlab-ci.yml`. NO DEBE crear ni modificar el `.gitlab-ci.yml`.
7. Un GitLab con otro dominio que `gitlab.com` o una primera etiqueta `gitlab` se declara con una respuesta explícita a `forja`, como GitHub Enterprise. NO DEBE haber clave nueva de hosts.
8. `release.github_release` se mantiene y aplica también a `gitlab` (publica la release de GitLab). `glab` es la del `PATH`, con versión mínima fijada en la spec; NO DEBE gestionarse con el manifiesto de herramientas.
9. Los tokens NO DEBEN aparecer en mensajes, trazas ni ficheros de trabajo. Los argumentos de `glab` se pasan sin shell.

Modifica ADR-0011 (punto 2, «CI y publicación»), ADR-0012 (puntos 3 y 5) y ADR-0022 («otras forjas»). Detalle en [SPEC-0034](../../features/SPEC-0034-soporte-de-gitlab-con-glab.md).

Modificado por [ADR-0040](ADR-0040-integracion-local-y-unica-rama-protegida.md) (punto 3): `integrate` y la vuelta a `development` no abren MR.

## Rechazado

- Fallback automático al camino manual sin `glab`: oculta un fallo de configuración.
- Clave nueva para elegir `glab` o manual: duplica `forge` sin aportar señal.
- Escribir `.gitlab-ci.yml`: es el fichero de entrada del proyecto, casi siempre ajeno.
- Equivalente a `mth github` para GitLab: amplía el alcance sin poder validar contra un GitLab real; se documenta.
- Gestionar `glab` con el manifiesto: sin demanda; la versión mínima basta.
- Una clase por forja copiando `flow.py`: dos caminos a mantener.

## Consecuencias

- **+** El plugin se usa en GitLab igual que en GitHub; `flow.py` deja de conocer la forja.
- **−** Una implementación más (`glab.py`) y un doble de pruebas más (`fake_glab.py`).
- **riesgo** El doble de `glab` no se parece al real → validación en un proyecto de gitlab.com antes de publicar.
- **riesgo** `glab mr merge` hereda un método de merge que no es merge commit → se comprueba antes de fusionar.
- **riesgo** Credenciales en la salida de `glab` → se redactan y lo revisa el revisor de seguridad.

## Impone

- [script] `mthlib/forge.py` (frontera y elección), `mthlib/gh.py` y `mthlib/glab.py` (implementaciones), `mthlib/flow.py` (solo la frontera), `mthlib/secretci.py` (fichero de GitLab).
- [criterio] `revisor-adr`: `flow.py` no llama a `gh` ni a `glab`.
