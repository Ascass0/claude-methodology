# SPEC-0034 · Soporte de GitLab con glab

- Estado: implementada
- Fecha: 2026-12-03
- Formato: compacto
- Modificada por: [SPEC-0039](SPEC-0039-integracion-local-y-unica-rama-protegida.md) (`integrate` y la vuelta a `development` sin MR)
- ADRs: [ADR-0035](../adr/process/ADR-0035-soporte-de-gitlab-con-glab.md), [ADR-0011](../adr/process/ADR-0011-adopcion-deducir-por-defecto-o-preguntar.md), [ADR-0012](../adr/process/ADR-0012-forja-configurable.md), [ADR-0022](../adr/security/ADR-0022-hook-de-precommit-y-workflow-de-ci-para-secretos.md)
- Sustituye a: —
- Seguridad: entrada externa, autenticación

## Contexto

- [SPEC-0016](SPEC-0016-forja-configurable.md) dejó GitLab en un camino manual: `mth` hace la parte local y la persona fusiona y publica. Esta spec lo sustituye con `forge = gitlab` por el flujo completo con `glab`; el camino manual queda para `forge = none`.
- Modifica de SPEC-0016: AC-05, AC-06, AC-07, AC-08, AC-10 y AC-11 solo para `gitlab`; con `none` siguen igual. Modifica de [SPEC-0024](SPEC-0024-hook-de-precommit-y-workflow-de-ci-para-secretos.md) la limitación «otras forjas».

## Objetivo

1. Con `forge = gitlab`, `mth integrate`, `mth release` y `mth hotfix finish` hacen lo mismo que con GitHub: MR, pipeline, merge commit, etiqueta, release de GitLab y vuelta a `development`.
2. Con `secrets.ci = "on"`, la CI de secretos existe también en GitLab.
3. Sin `glab` utilizable, `mth` falla con el motivo; no degrada en silencio.

## Fuera de alcance

- Forks y MR entre proyectos; `glab` gestionado por el manifiesto de herramientas; CI de la metodología (tests) para GitLab.
- Un equivalente a `mth github` que configure el proyecto GitLab.
- Escribir o modificar el `.gitlab-ci.yml` de la persona.
- Distribuir el plugin desde un marketplace en GitLab.
- Una clave de hosts GitLab y los hosts con puerto HTTPS no estándar: un GitLab autoalojado se declara con `forja = gitlab` ([SPEC-0016](SPEC-0016-forja-configurable.md)/AC-02).

## Comportamiento

### Frontera de forja

- `forge.py` define la frontera: `ensure_ready`, `ensure_pr`, `wait_checks`, `merge` y `release`. `gh.py` y `glab.py` la implementan; `Ctx` elige la implementación por `forge` y `flow.py` no llama a `gh` ni a `glab`.
- Con `github` el comportamiento NO cambia ([SPEC-0016](SPEC-0016-forja-configurable.md)/AC-11).

### glab

- Todas las llamadas son `glab api` con una lista de argumentos (sin shell) y `--hostname` del remoto. El proyecto es la ruta del remoto codificada (`grupo%2Fsubgrupo%2Fproyecto`); solo admite letras, cifras, `.`, `_`, `-` y `/`.
- `ensure_ready`: `glab` en el `PATH` y `glab auth status --hostname <host>` con éxito; si no, error con la pista (`glab auth login --hostname <host>`). Versión mínima de `glab`: 1.40.0.
- MR: se busca con `GET projects/<p>/merge_requests?source_branch=&target_branch=&state=opened`; si no existe, `POST` con título y descripción. El número es el `iid`.
- Pipeline: `GET projects/<p>/merge_requests/<iid>` y su `head_pipeline.status`: `success` → verde; `failed`, `canceled`, `skipped` → rojo; `created`, `pending`, `running`, `preparing`, `waiting_for_resource`, `scheduled` → se espera; sin `head_pipeline` tras `MTH_CI_POLL_ATTEMPTS` consultas → ausente (falla con `ci.required = true`, avisa con `false`); un pipeline en curso se espera hasta `MTH_CI_TIMEOUT` segundos (3600 por defecto) y después falla.
- Merge: antes de fusionar, `GET projects/<p>` DEBE dar `merge_method = "merge"` y `only_allow_merge_if_pipeline_succeeds = true`; después, `PUT projects/<p>/merge_requests/<iid>/merge` con `merge_commit_message`, `squash=false`, `should_remove_source_branch=false` y `sha` del commit cuyo pipeline pasó (GitLab rechaza el merge si la rama se movió).
- Release: `GET projects/<p>/releases/<tag>`; si existe no hace nada; solo un 404 cuenta como «no existe» (cualquier otro fallo es un error); si no existe, `POST projects/<p>/releases` con `tag_name` y `description`. Se publica solo con `release.github_release = true`.
- Los errores de `glab` se muestran sin tokens (`glpat-…`, `Bearer …`, `PRIVATE-TOKEN`).

### Flujo

- `mth integrate`, `mth release` (con su reanudación) y `mth hotfix finish` con `gitlab` usan la frontera como con `github`. Con `none`, `integrate` y `release` siguen en el camino manual y `hotfix finish` falla (SPEC-0016/AC-08).

### CI de secretos

- Con `forge = gitlab`, `secrets.ci = "on"` y `ci.required = true`, `mth` escribe `.gitlab/ci/secrets.yml` desde `templates/workflows/secrets.gitlab-ci.yml`: marca en la primera línea, `gitleaks` con versión y suma fijadas, `timeout: 15 minutes`, pipelines de MR y pushes a `main` y a la rama de integración configurada, y el baseline como en GitHub.
- Un fichero sin la marca es ajeno y no se sobrescribe. `mth` nunca crea ni modifica el `.gitlab-ci.yml`; `mth init`, `mth update` y `mth doctor` avisan si no incluye `.gitlab/ci/secrets.yml`.
- `mth update`: la brecha `secretos-ci` también aplica con `gitlab`; `secretos-workflow` mantiene al día `.gitlab/ci/secrets.yml`.

### Adopción y diagnóstico

- `ci` con `gitlab` se deduce: `.gitlab-ci.yml` presente → `ci.required = true`; ausente → `false`. `mth` no crea CI de la metodología para GitLab.
- `mth doctor` con `gitlab` comprueba `glab` (instalado y autenticado) y `ci.required`; con `none` no comprueba ninguno.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | `glab` no está en el `PATH` | Error con la pista de instalación; no se hace nada | AC-02 |
| FM-02 | `glab` sin autenticar contra el host | Error con `glab auth login`; no se hace nada | AC-02 |
| FM-03 | Pipeline en rojo | No se fusiona; error con el estado | AC-05 |
| FM-04 | Sin pipeline y `ci.required = true` | No se fusiona; error | AC-06 |
| FM-05 | El proyecto no usa merge commit o no exige el pipeline | No se fusiona; error con el ajuste que falta | AC-07 |
| FM-06 | `glab` falla (HTTP, red, tiempo) | Error con la salida sin tokens; no se fusiona | AC-08, AC-14 |
| FM-07 | La ruta del remoto trae caracteres no válidos | Error antes de llamar a `glab` | AC-03 |
| FM-08 | La release de GitLab ya existe | No se repite; se continúa | AC-09 |
| FM-09 | `release` se corta a mitad | Al repetir, continúa donde quedó | AC-10 |
| FM-10 | `.gitlab/ci/secrets.yml` ajeno | No se sobrescribe; se avisa | AC-12 |
| FM-11 | `.gitlab-ci.yml` sin el `include:` | Aviso en `init`, `update` y `doctor`; nunca se edita | AC-13 |
| FM-12 | `hotfix finish` con `forge = none` | Error antes de modificar nada | AC-11 |
| FM-13 | `glab` anterior a 1.40.0 o con versión ilegible | Error con la versión mínima; no se hace nada | AC-02 |
| FM-14 | Pipeline en verde sin el commit al que pertenece, o un error de `glab` que no es un 404 al buscar la release | No se fusiona ni se crea la release; error | AC-08, AC-10 |

## Criterios de aceptación

- **AC-01**: `flow.py` NO DEBE llamar a `gh` ni a `glab`; `Ctx` DEBE devolver la implementación de la frontera según `forge` y, con `github`, el flujo existente DEBE seguir pasando sin cambios.
- **AC-02** [SEG]: MIENTRAS `forge` sea `gitlab`, SI `glab` no está en el `PATH` o no está autenticado contra el host del remoto, ENTONCES `mth integrate`, `mth release` y `mth hotfix finish` DEBEN fallar con el motivo y la pista antes de modificar nada.
- **AC-03** [SEG]: SI la ruta o el host del remoto contiene caracteres fuera de los admitidos, ENTONCES `mth` DEBE fallar antes de llamar a `glab`; CUANDO la ruta es válida, DEBE codificarla (`/` → `%2F`) y pasar los argumentos sin shell.
- **AC-04**: CUANDO ya existe un MR abierto de la rama al destino, `mth` DEBE reutilizarlo; si no, DEBE crearlo con el título y la descripción, y devolver su `iid`.
- **AC-05**: SI el pipeline del MR termina en `failed`, `canceled` o `skipped`, ENTONCES `mth` NO DEBE fusionar y DEBE fallar con el estado.
- **AC-06**: MIENTRAS el MR no tenga pipeline, `mth` DEBE esperar los intentos configurados y, con `ci.required = true`, fallar sin fusionar; con `false`, DEBE avisar y continuar.
- **AC-07**: SI el proyecto no tiene `merge_method = "merge"` o `only_allow_merge_if_pipeline_succeeds = true`, ENTONCES `mth` NO DEBE fusionar y DEBE nombrar el ajuste que falta.
- **AC-08**: CUANDO el pipeline termina en `success` y el proyecto es válido, `mth` DEBE fusionar con merge commit (sin squash y sin borrar la rama origen) con el asunto y el cuerpo del mensaje de merge.
- **AC-09**: CUANDO ya existe la release de GitLab de la etiqueta, `mth release` NO DEBE crearla de nuevo; con `release.github_release = false` NO DEBE publicarla.
- **AC-10**: MIENTRAS `forge` sea `gitlab`, `mth release` DEBE publicar la versión (MR a `main`, etiqueta, release, MR de vuelta a `development`) y, si se corta a mitad, retomarla al repetirlo.
- **AC-11**: MIENTRAS `forge` sea `gitlab`, `mth hotfix finish` DEBE publicar el parche como con `github`; con `none` DEBE seguir fallando antes de modificar nada.
- **AC-12**: MIENTRAS `forge` sea `gitlab` con `secrets.ci = "on"` y `ci.required = true`, `mth` DEBE escribir `.gitlab/ci/secrets.yml` con marca, `gitleaks` de versión y suma fijadas y límite de tiempo, y NO DEBE sobrescribir un fichero sin marca.
- **AC-13**: `mth` NO DEBE crear ni modificar el `.gitlab-ci.yml`; SI no incluye `.gitlab/ci/secrets.yml`, ENTONCES `mth init`, `mth update` y `mth doctor` DEBEN avisarlo.
- **AC-14** [SEG]: SI la salida de `glab` contiene un token (`glpat-…`, `Bearer …` o `PRIVATE-TOKEN`), ENTONCES el mensaje de error de `mth` NO DEBE contenerlo.
- **AC-15**: MIENTRAS `forge` sea `gitlab`, la brecha `secretos-ci` de `mth update` DEBE aplicar y `secretos-workflow` DEBE mantener al día `.gitlab/ci/secrets.yml`.
- **AC-16**: MIENTRAS `forge` sea `gitlab`, `mth survey` DEBE deducir `ci` por la presencia de `.gitlab-ci.yml` y `mth` NO DEBE crear CI de la metodología.
- **AC-17**: MIENTRAS `forge` sea `gitlab`, `mth doctor` DEBE comprobar `glab` y `ci.required`; con `none` NO DEBE comprobar ninguno.
- **AC-18**: `tests/fake_glab.py` y `tests/fake_gh.py` DEBEN pasar el mismo contrato de la frontera: MR idempotente, pipeline rojo y ausente, merge con merge commit y release ya existente.

## Notas

- Los tests usan un `glab` simulado; la validación en un GitLab real es la puerta previa a publicar ([ADR-0035](../adr/process/ADR-0035-soporte-de-gitlab-con-glab.md)).
