---
bump: minor
refs: SPEC-0029, ADR-0027, ADR-0028, ADR-0029
---
### Añadido
- `mth principles <fase>` imprime los principios que aplican en una fase del trabajo, sin las reglas que ya impone una herramienta; `--list` muestra las fases. Las skills `mth-*` declaran cuáles cargan.
- `bench/mth_bench.py`: benchmark de latencia, memoria y contexto siempre cargado, con `--compare` contra el IQR de una línea base.

### Cambiado
- El lanzador `mth` cachea el intérprete Python elegido y no arranca uno por candidato: cada comando y hook ahorra ~60 ms en WSL2 (guard 96 a 35 ms, `status` 169 a 106, sesión 165 a 97, `trace` 251 a 175, `commit-msg` 127 a 68; mediana de 20 ejecuciones en WSL2, reproducible con `python3 bench/mth_bench.py --runs 20` y `--compare ANTES DESPUÉS`).
- `core.md` baja de 612 a 385 tokens estimados y la salida de la sesión de 782 a 574: los principios se cargan por fase y las reglas mecánicas se aprenden en su rechazo.
- `mth agents list` ya no repite las descripciones de los agentes.
- Los rechazos mecánicos (guard, commits, trazabilidad, ramas) dicen qué hacer a continuación.
- `mth trace` resuelve las referencias en una pasada por documento (33 a 14 ms) y la sesión y `status` cargan la configuración una sola vez y no repiten llamadas a git.
- SPEC-0018 AC-09 deja de exigir la lista de reglas de `core.md` y conserva la de paradas.

### Corregido
- El README ya no atribuye al guard un coste de ~3 ms por llamada.

### Objetivos de SPEC-0029
- Cumplidos: sesión < 100 ms (97), `trace` < 250 ms (175), contexto siempre cargado por debajo de la 0.19.0.
- No cumplidos: `status` < 90 ms (106) y guard < 35 ms (35,0, en el límite).
