---
bump: minor
refs: ADR-0031, SPEC-0029
---
### Cambiado
- La metodología pide commitear al terminar el desarrollo y agrupar por tema: un commit tiene una sola razón de existir y se puede revertir solo con la build en verde; un fallo previo al commit se corrige en el commit de su tema. Lo recogen PRINCIPLES §9 y las skills `mth-commit` y `mth-develop` (ADR-0031).
- La optimización del arranque, del contexto y de los guards se describe en los fragmentos de cada cambio: caché del intérprete y principios por fase (SPEC-0029), línea base de oleadas, guard de solo lectura, modelo por revisor y comillas en el guard por agente.
