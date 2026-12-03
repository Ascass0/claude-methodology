---
bump: minor
refs: SPEC-0035, ADR-0036
---
### Añadido
- `mth commit --groups` propone cómo agrupar lo pendiente en commits con señales objetivas (ruta, tipo de fichero, líneas, nombres y `verifies:`): spec y ADR, catálogo, herramientas y código, con los tests, la documentación y el changelog junto a lo que acompañan. Es determinista y no hace commits.
- `mth integrate` y `mth review status` avisan, sin bloquear, de un commit que mezcla spec o ADR con implementación y de un commit pequeño que parece una corrección de otro de la rama. Los revisores de diseño y parsimonia reciben los avisos.
- La skill `mth-commit` aplica la agrupación como procedimiento y enlaza una guía con dos casos reales.

### Cambiado
- PRINCIPLES §9 describe la agrupación de commits como procedimiento: un tema es una unidad funcional y reversible, las correcciones de la revisión van al commit de su tema y los commits locales sin publicar se reestructuran antes de integrar.
