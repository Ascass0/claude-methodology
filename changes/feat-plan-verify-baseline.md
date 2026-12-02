---
bump: minor
refs: SPEC-0030
---
### Añadido
- `mth plan begin SPEC-NNNN --wave N` anota lo que ya difiere de `HEAD`, y `mth plan verify` atribuye a la oleada solo lo que cambia después. Una feature con varias oleadas se verifica sin commits entre ellas y los commits de la rama quedan temáticos. Sin línea base, `verify` funciona como antes.
