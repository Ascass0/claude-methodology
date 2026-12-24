# ADR-0039 · Verificar antes de commitear

- Estado: aceptado
- Fecha: 2026-12-24
- Categoría: process
- Formato: compacto

## Contexto

- [ADR-0031](ADR-0031-los-commits-se-hacen-al-terminar-el-desarrollo.md) pide commitear al terminar, pero nada lo comprueba.
- La revisión corre sobre commits, y sus hallazgos generan commits de corrección.
- Una huella del árbol no depende de cómo se reparta en commits.

## Decisión

1. Tests, traza, secretos y revisión DEBEN pasar sobre el árbol sin commitear (`mth ready`), que registra su huella.
2. `mth commit` NO DEBE commitear si el árbol difiere de lo verificado.
3. `mth integrate` DEBE comprobar que integra exactamente lo verificado.
4. Cada hija se revisa antes de commitear; la padre comprueba el conjunto con `verificador` y `revisor-seguridad`, los configurados.
5. Una revisión DEBE valer mientras no cambie lo aportado, medido sobre el árbol de trabajo.

Modifica ADR-0031 (punto 1: pasa a imponerlo `mth`), ADR-0009 y ADR-0037 (el registro se hace sobre el árbol, no sobre un commit). ADR-0036 sigue igual. Detalle en [SPEC-0038](../../features/SPEC-0038-verificar-antes-de-commitear.md).

Modifica PRINCIPLES:

- §9 «Procedimiento»: con el cambio terminado, primero verificar y revisar (`mth ready`) y después commitear.
- §10: «Una revisión vale mientras lo aportado no cambie», medido sobre el árbol de trabajo.
- §13: «Todos los revisores han aprobado el HEAD final» pasa a «lo que se integra es lo que aprobaron».

## Rechazado

- Verificar en el hook `pre-commit`: se ejecutaría en cada commit y sobre un estado parcial.
- Comprobar por fechas o por número de commits: se esquiva y no dice qué se verificó.
- Todos los revisores también en la padre: repite la revisión de cada línea; seguridad y cumplimiento de la spec son los que dependen del conjunto.

## Consecuencias

- **+** Un hallazgo se corrige en el árbol, antes de existir el commit.
- **−** Más trabajo sin commitear; los commits no se prueban uno a uno.
- **riesgo** Un fallo entre hijas que solo vería otro revisor → la persona puede pedirlos en la padre; `verificador` cubre la spec completa.

## Impone

- [script] `mth ready`, `mthlib/flow.py`.
- [criterio] PRINCIPLES §9, §10 y §13; skills `mth-commit`, `mth-review`, `mth-develop`.
