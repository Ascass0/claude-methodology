---
name: mth-commit
description: Hace commits temáticos con Conventional Commits validado, cuerpo y trailer Refs. Úsala en lugar de git commit con cada conjunto coherente de cambios, y para decidir cómo agrupar commits.
---

# Commits temáticos

`mth` es el comando del contexto de sesión (`$MTH`).

Principios: `mth principles git` antes de empezar.

## Cuándo

Se commitea **al terminar**, no mientras se trabaja: primero todo el cambio desarrollado, probado, documentado, revisado (skill `mth-review`) y verificado con `mth ready`, y solo entonces se agrupa en commits. Un commit no es un punto de guardado. Un fallo que aparece antes de commitear se corrige en el árbol y entra en el commit de su tema; nunca genera un commit «fix» propio.

## Agrupar (procedimiento)

Guía con dos casos reales y el criterio: [agrupacion.md](agrupacion.md).

1. **`mth ready`** con todo el cambio en el árbol: comprobación previa, tests, trazabilidad, secretos y revisiones. Registra la huella; `mth commit` la exige y cualquier edición obliga a repetirlo.
2. **Listar lo pendiente:** `mth commit --groups` clasifica los ficheros por ruta (spec/ADR, tests, changelog, catálogo, herramientas, docs, código), enlaza cada test con su módulo y su spec, y propone grupos con las líneas de cada fichero. Es una propuesta reproducible: no hace commits ni distingue refactor de comportamiento.
3. **Decidir los temas** con esa evidencia y con el diff. Van siempre aparte: la spec o el ADR, un refactor sin cambio de comportamiento, cada comportamiento nuevo o corregido, las herramientas y las plantillas del catálogo. Código, tests, docs y fragmento de un mismo comportamiento van juntos. «Un tema» es una unidad funcional y reversible, no un fichero por commit.
4. **Un commit por tema** (ver «Confirmar»).
5. **Comprobar la revertibilidad:** cada commit, solo, deja los tests en verde. Un commit de un único cambio mínimo es la excepción y se justifica en el cuerpo; varios commits de un mismo tema, o uno por tarea u oleada, no son temáticos: fúndelos.
6. **Correcciones:** los hallazgos de la revisión se aplican en el árbol, antes de commitear. No añadas commits «fix» sueltos.
7. **Antes de integrar:** si hay commits locales sin publicar que no cumplen lo anterior, reestructúralos (`git reset --soft <destino>` y vuelve a agrupar). Con la historia ya publicada no se reescribe.

`mth integrate` avisa, sin bloquear, de un commit que mezcla spec o ADR con implementación y de un commit pequeño que parece una corrección de otro de la rama. `mth review status` repite esos avisos para los revisores.

## Confirmar

```
git add <rutas del tema>
mth commit --type feat --scope runner \
  --summary "create and destroy one container per task" \
  --body "Each delegated task gets its own sandbox. Teardown runs on success, error, timeout and cancellation; the reaper removes leftovers by label." \
  --refs SPEC-NNNN,ADR-NNNN
```

- `--type`: feat, fix, refactor, perf, docs, test, build, ci, chore, revert.
- `--summary`: inglés, imperativo, sin punto final; la cabecera completa ≤ 72 caracteres.
- `--body` (o `--body-file`): inglés; qué cambia y por qué.
- `--refs`: obligatorio en feat, fix, refactor y perf (IDs definidos o issues `#123`); `n/a` en el resto si no aplica.
- `--breaking "<descripción>"` para cambios incompatibles.

El script valida el formato y que las referencias existan, ejecuta `commands.precommit` y hace el commit. El hook `commit-msg` aplica las mismas reglas a cualquier `git commit`.

## Si te equivocas

No reescribas historia compartida. Si el commit no se ha subido, `git commit --amend` o reagrupar con `git reset --soft` está permitido. Si ya se subió, añade un commit nuevo que corrija.
