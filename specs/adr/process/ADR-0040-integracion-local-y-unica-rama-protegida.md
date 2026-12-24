# ADR-0040 · Integración local y única rama protegida

- Estado: aceptado
- Fecha: 2026-12-24
- Categoría: process
- Formato: compacto

## Contexto

- Cada integración abre un PR/MR y espera a la CI; `development` se protege como `main`.
- La persona quiere PR/MR y protección solo en `main`.
- Sin PR/MR, la CI de `development` solo puede correr después del push.

## Decisión

1. La forja DEBE proteger solo `main`.
2. Hija → padre, rama → `development` y vuelta `main` → `development` DEBEN integrarse con `git merge --no-ff` y push, sin PR/MR.
3. `main` DEBE seguir recibiendo solo versiones y hotfix por PR/MR con CI en verde.
4. `mth` NO DEBE integrar en `development` con su CI en rojo, salvo una `fix/` suelta; si exige CI y no puede saber su estado, NO DEBE integrar. La vuelta desde `main` y su rama `chore/` quedan exentas de ambos.
5. Con `forge = none`, `mth` DEBE integrar en `development` y avisar de que no comprueba CI; el camino a `main` sigue manual.
6. A un repo adoptado, `mth` DEBE pedir confirmación una vez antes de quitar la protección de `development`.
7. `methodology.toml` DEBE declarar el flujo aceptado en `flow_model` (entero, 1 si falta; la adopción y la actualización aceptada escriben 2), que `mth update` usa para avisar una sola vez; NO DEBE cambiar el comportamiento.

Modifica ADR-0012 (punto 3, `mth integrate` y la vuelta a `development` de `mth release`) y ADR-0035 (punto 3, `mth integrate` y vuelta a `development`); también ADR-0022 (punto 3: las CI generadas se disparan en la rama de integración configurada). Detalle en [SPEC-0039](../../features/SPEC-0039-integracion-local-y-unica-rama-protegida.md).

Modifica PRINCIPLES:

- §9: «Todo merge DEBE hacerse por PR» pasa a «hacia `main` por PR; el resto, merge commit con `mth`».
- §9: `development` deja de estar protegida en la forja.
- §9: el resumen de la integración va en el mensaje del merge; la descripción de PR queda para `main`.
- §11: «no se integra con CI en rojo» se aplica a `development` con la excepción del punto 4.
- §4: en la cadena de trazabilidad, «PR» pasa a «merge commit».

## Rechazado

- PR sin espera de CI: mantiene el ruido sin aportar control.
- Solo avisar con `development` en rojo: los fallos se acumulan hasta la versión.
- Deducir el flujo aceptado de la versión del plugin o del estado de la forja: no distingue un repo informado de uno que no lo está.
- Quitar la protección sin preguntar: relaja un control sin que la persona lo sepa.

## Consecuencias

- **+** Integrar no depende de la forja ni de esperar a la CI.
- **−** `development` puede quedar en rojo; no queda un PR como registro, solo el merge commit.
- **riesgo** Un push a mano a `development` ya no lo impide la forja → lo rechaza el guard, que no es una frontera de seguridad; `main` sigue protegida.

## Impone

- [script] `mthlib/flow.py`, `mthlib/setup.py`, `mthlib/update.py`, `mthlib/secretci.py` y plantillas de CI.
- [hook] guard.
- [criterio] PRINCIPLES §4, §9 y §11; skills `mth-integrate`, `mth-release`.
