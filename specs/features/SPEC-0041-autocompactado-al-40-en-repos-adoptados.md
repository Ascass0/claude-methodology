# SPEC-0041 · Autocompactado al 40 en repos adoptados

- Estado: implementada
- Fecha: 2026-12-24
- Formato: compacto
- ADRs: —
- Sustituye a: —
- Seguridad: entrada externa

## Contexto

- La persona quiere que todo repo con el plugin compacte el contexto de Claude Code al 40 %; un plugin no puede fijarlo por sí mismo, el `.claude/settings.json` del repo sí.

## Objetivo

1. Un repo adoptado o actualizado declara `env.CLAUDE_AUTOCOMPACT_PCT_OVERRIDE = "40"`.

## Fuera de alcance

- Cambiar el tamaño de la ventana de compactación o ajustes fuera del repo.

## Comportamiento

- `mth init` escribe la clave en `.claude/settings.json` sin tocar el resto.
- `mth update` la añade como brecha automática `autocompactado` cuando falta.
- Un valor ya declarado, sea cual sea, es decisión de la persona y se conserva.
- El porcentaje es de la ventana de autocompactado, no necesariamente del contexto total del modelo.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | `.claude/settings.json` no es JSON o `env` no es un objeto | No se modifica el fichero y `mth` lo dice | AC-04 |

## Criterios de aceptación

- **AC-01**: CUANDO se adopta un repo, `mth` DEBE declarar el autocompactado al 40 % en `.claude/settings.json`.
- **AC-02**: CUANDO `mth update` actualiza un repo sin la clave, `mth` DEBE añadirla sin cambiar el resto del fichero.
- **AC-03**: SI el repo ya declara un valor, ENTONCES `mth` DEBE conservarlo.
- **AC-04** [SEG]: SI el fichero no tiene una forma válida, ENTONCES `mth` NO DEBE modificarlo.
