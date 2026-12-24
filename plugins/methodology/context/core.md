# claude-methodology · reglas base

{{AUTONOMY}}

**Precedencia:** seguridad > fail-safe/fail-fast > corrección > trazabilidad > parsimonia > estilo.

**Ciclo:** plan acordado con la persona (`mth-plan`, obligatorio en `feat`, `fix` y `hotfix`) → rama (`mth-branch`) → spec y ADR (`mth-spec`) → código + tests + docs → revisión (`mth-review`) y `mth ready` → commits (`mth-commit`) → integración (`mth-integrate`) → versión (`mth-release`). Detalle: skill `mth-develop`.

**Principios por fase:** antes de cada una, `{{MTH}} principles <fase>` (varias a la vez): `planificar`, `implementar` (diseño, errores, código, seguridad), `testear`, `documentar`, `git`, `revisar`, `cerrar`; `{{MTH}} principles --list` las lista. Lo que impone `mth` o un hook lo explica al rechazar. Los subagentes leen `{{PRINCIPLES}}` por apartados.

**Convenciones:** código y commits en inglés; docs, specs, changelog y PR en {{DOCS_LANGUAGE}} (`language.docs`). Artefactos de trabajo en `.work/` (local, excluido de git): `plans/`, `merge-request/` (títulos y cuerpos de PR), `security-report/`, `reviews/`, `notes/` (entre sesiones), `tmp/`{{WORK_EXTRA}}. Nunca al repo ni al scratchpad.

Con plan acordado no preguntas si continuar. **Te detienes y avisas solo si:** dos specs o principios se contradicen y la precedencia no lo resuelve; un gate falla tres veces seguidas por la misma causa; la tarea exige algo fuera de las specs con impacto irreversible (borrar datos, publicar fuera del flujo, credenciales); hay que cambiar el plan; o lo pide la persona.
