# SPEC-0039 · Integración local y única rama protegida

- Estado: implementada
- Fecha: 2026-12-24
- Formato: compacto
- ADRs: [ADR-0040](../adr/process/ADR-0040-integracion-local-y-unica-rama-protegida.md)
- Sustituye a: —
- Seguridad: entrada externa

## Contexto

- Cada integración abre un PR/MR y espera a la CI, y `development` está protegida como `main` ([ADR-0040](../adr/process/ADR-0040-integracion-local-y-unica-rama-protegida.md)).

## Objetivo

1. Solo `main` está protegida y exige PR/MR.
2. Hija → padre y rama → `development` se integran con merge commit local y push.
3. Los repos nuevos y los ya adoptados trabajan así, con `development` o `dev`.

## Fuera de alcance

- Squash, rebase o reescritura de historia publicada.
- Cambiar nombres de ramas o el formato de los mensajes.
- Cambiar el camino a `main`: versiones y hotfix siguen por PR/MR con CI en verde.

## Comportamiento

- **`mth integrate`:** mantiene sus gates (destino contenido, sin hijas abiertas, plan, mensajes, fragmento, trazabilidad, secretos del rango, revisiones, tests) y añade la huella verificada; después `git merge --no-ff` en el destino, push y borrado de la rama. No abre PR/MR.
- **Mensaje del merge:** el título y el cuerpo actuales, sin el `(#N)` del PR, más la verificación y la tabla de revisión que hoy van en el PR.
- **Rama de vuelta:** está exenta del gate de CI solo una `chore/merge-main-*` que contiene `main` y únicamente añade merges de `main` o `development`.
- **Vuelta `main` → `development`:** en `mth release` y `mth hotfix finish`, merge local y push, sin gate de CI.
  - Push rechazado porque el destino avanzó: se repite el merge, con reintentos acotados.
  - Conflicto: se aborta el merge y se crea `chore/merge-main-vX-Y-Z` para resolverlo; su integración tampoco pasa el gate de CI y repetir el comando completa la publicación.
- **CI de `development`:** antes de integrar en ella, `mth` consulta a la forja el estado de la CI de su último commit:

| Estado | Respuesta |
|---|---|
| Verde | Integra |
| Rojo | Rechaza, salvo una `fix/` suelta; no depende de `ci.required` |
| En curso | Espera con el timeout de CI; si vence, es «desconocido» |
| Sin ejecución todavía | Espera unos sondeos (`MTH_CI_POLL_ATTEMPTS`); si no aparece, es «desconocido» |
| Desconocido (cancelada, sin ejecución, forja sin respuesta) | Con `ci.required = true` rechaza; si no, integra y avisa |
| `forge = none` | Integra y avisa de que no se comprueba |

- `mth doctor` y `mth update` avisan si la CI del repo no se ejecuta en cada push a `development`.

- **Protección:** la forja protege solo `main`. El guard sigue rechazando commits y push a mano sobre `development`.
- **CI generada:** las plantillas se disparan en el nombre configurado de `development`.
- **Adopción:** `mth init --github` crea el ruleset solo de `main`.
- **Repos adoptados:** `mth update` detecta la protección de `development`, explica el cambio y pide confirmación una vez antes de quitarla en GitHub; en GitLab y sin forja muestra los pasos manuales.
- **Retirada:** solo con `mth github --unprotect-development`, que el guard confirma con la persona con cualquier `autonomy.level`; modifica únicamente el ruleset que creó `mth`. Sin esa opción, `mth github` conserva lo que el ruleset ya protege.
- **Brechas de `mth update`:**

| Brecha | Clase | Se informa cuando |
|---|---|---|
| `flujo` | decisión | `flow_model` es anterior a 2: resume el flujo nuevo (SPEC-0037 a 0039); al aceptarlo se anota `flow_model = 2` |
| `proteccion-development` | decisión | La forja responde que `development` exige PR/MR |
| `ci-push` | informativa | `ci.required`, hay forja y el último commit de `development` no tiene ninguna ejecución |

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | El destino avanza antes del push | Se deshace el merge local y se pide `mth sync` | AC-03 |
| FM-02 | CI de `development` en rojo | No se integra, salvo `fix/` | AC-05 |
| FM-03 | La forja no responde | Con `ci.required`, no se integra | AC-06 |
| FM-06 | La forja rechaza el push por protección | Se deshace el merge y se nombra la protección, sin pedir `sync` | AC-03 |
| FM-07 | Conflicto en la vuelta a `development` | Rama `chore/merge-main-vX-Y-Z` | AC-11 |
| FM-08 | El destino local tiene commits sin subir que no lleva la rama integrada | No se fusiona | AC-03 |
| FM-09 | El mensaje del merge contiene un secreto | No se fusiona | AC-13 |
| FM-10 | El push no responde | Se comprueba si llegó; si no, se deshace el merge | AC-03 |
| FM-11 | El merge falla sin conflicto | Se muestra la causa de git, sin crear rama `chore/` | AC-11 |
| FM-12 | La protección no se puede consultar | No se informa la brecha; `mth integrate` nombra la protección si el push se rechaza | AC-09 |
| FM-13 | `development` la protege algo que `mth` no creó | No se toca; se indica que se quite a mano | AC-09 |
| FM-14 | La retirada pedida no se puede hacer o `development` sigue protegida | `mth github --unprotect-development` falla y dice que sigue protegida | AC-09 |
| FM-15 | La rama o el destino cambian mientras pasan los gates | No se fusiona ni se publica; repetir tras `mth ready` | AC-01 |
| FM-04 | Interrupción entre merge y limpieza | Repetir `mth integrate` completa sin un segundo merge | AC-04 |
| FM-05 | La persona no confirma quitar la protección | No se toca; `mth` explica que el push a `development` fallará | AC-09 |

## Criterios de aceptación

- **AC-01**: CUANDO se ejecuta `mth integrate`, `mth` DEBE fusionar con merge commit, subir el destino y borrar la rama sin abrir PR/MR.
- **AC-02**: `mth` DEBE usar en el merge el mismo formato de mensaje que hoy, sin número de PR.
- **AC-03**: SI el push del destino se rechaza, ENTONCES `mth` DEBE dejar el destino local como el remoto y la rama intacta.
- **AC-04**: CUANDO se repite `mth integrate` tras una interrupción, `mth` DEBE terminar sin crear otro merge.
- **AC-05**: MIENTRAS la CI de `development` esté en rojo, `mth` DEBE rechazar toda integración en ella salvo una `fix/` suelta, la vuelta desde `main` y su rama `chore/` de vuelta.
- **AC-06** [SEG]: SI `ci.required = true`, hay forja y el estado de la CI es desconocido, ENTONCES `mth` NO DEBE integrar en `development`, salvo la vuelta desde `main` y su rama `chore/` de vuelta.
- **AC-07**: CUANDO se publica una versión o un hotfix, `mth` DEBE entrar en `main` por PR/MR con la CI en verde y volver a `development` sin PR/MR.
- **AC-08**: CUANDO `branches.development` es `dev`, las CI generadas DEBEN dispararse en `dev`.
- **AC-09** [SEG]: SI la persona no confirma, ENTONCES `mth update` NO DEBE quitar la protección de `development`.
- **AC-10**: CUANDO se adopta un repo, `mth` DEBE proteger en la forja solo `main`.
- **AC-11**: SI la vuelta a `development` tiene conflictos, ENTONCES `mth` DEBE abortar el merge y crear la rama `chore/` de vuelta, y repetir el comando DEBE completar la publicación.
- **AC-13** [SEG]: SI `secrets.mode = "block"` y el mensaje del merge contiene un secreto, ENTONCES `mth` NO DEBE fusionar.
- **AC-14**: CUANDO un repo adoptado tiene `flow_model` anterior a 2, `mth update --plan` DEBE informar el cambio de flujo como brecha.
- **AC-15** [SEG]: CUANDO se invoca `mth github --unprotect-development`, el guard DEBE pedir confirmación a la persona con cualquier `autonomy.level`.
- **AC-16**: SI `ci.required = true` y el último commit de `development` no tiene ejecución de CI, ENTONCES `mth doctor` y `mth update` DEBEN avisarlo.
- **AC-12**: CUANDO se integra, el mensaje del merge DEBE contener la verificación y el resultado de cada revisor.
