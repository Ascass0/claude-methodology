---
bump: minor
refs: SPEC-0031
---
### Cambiado
- El guard de `Bash` decide sin cargar la configuración cuando la llamada solo contiene comandos que no juzga o subcomandos de git de solo lectura: `git status` baja de 62 a 30 ms y un comando cualquiera de 36 a 28 ms (mediana de 30 ejecuciones, WSL2). Los comandos que escriben o que `mth` confirma siguen el camino completo con la misma decisión.
- El guard ya no importa `dataclasses` ni `inspect`.
