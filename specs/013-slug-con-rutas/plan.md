# 013 · Slugs con varios tramos — Plan de implementación

> Para quien ejecute: una tarea a la vez, prueba primero (TDD), un commit por tarea. Pasos con casillas.

**Objetivo:** que `links.centauroads.com/clientes/colgate/propuesta` funcione igual que un enlace de un tramo.

**Arquitectura:** las tres rutas que reciben el slug pasan a aceptar varios tramos (`{slug:path}`); una
sola función `valida_slug()` decide qué slug es válido, con la lista de primeros tramos reservados
calculada desde las rutas reales de la app. Sin migración de base de datos.

**Tecnología:** FastAPI 0.115.6 · Starlette 0.41.3 · SQLite · pytest (entorno de pruebas ya existente).

**Especificación:** `specs/013-slug-con-rutas/spec.md`

## Restricciones globales

- Constitución, Principio I: toda dirección que responde hoy responde igual después. Sin migración, sin tocar `/app/data`.
- Nada se une a `main` ni se despliega sin la orden expresa del usuario (`main` despliega solo en Easypanel).
- Reglas del slug: las de la tabla de `spec.md`, valores exactos.
- Mensajes al usuario del panel, en español llano.

## Foco de revisión (lo que más puede morder)

1. **Enlace antiguo con barra final** (`/vallas/`): hoy redirige a `/vallas` y llega al destino. Debe seguir igual → prueba `test_barra_final_sigue_llegando` (Tarea 2).
2. **Paso `/ir` del click_id con slug de varios tramos**: si el orden de rutas queda mal, `/c/a/b/ir` se lee como slug `a/b/ir` y el clic no cuenta → `test_c_varios_tramos_cuenta_el_clic` (Tarea 3).
3. **Slug que empieza con una palabra del sistema** (`panel/x`, `c/x`, `docs/x`): se crearía y nunca abriría → 422 al crear, `test_primer_tramo_reservado` (Tarea 1).
4. **Barra codificada `%2F`** en un enlace compartido: debe llegar al mismo destino → `test_barra_codificada` (Tarea 2).
5. **Slug con signos raros en la tabla del panel** (inyección de código): el servidor los rechaza y la tabla escapa el texto → `test_slug_con_comillas_se_rechaza` (Tarea 1) + escape en Tarea 4.

---

### Tarea 0: preparar la rama (sin código)

- [ ] `git switch main && git pull` y `git switch -c 013-slug-con-rutas`.
- [ ] Correr pruebas: `/tmp/links-venv/Scripts/python -m pytest -q -W ignore` → **815 passed** (línea base medida el 05/12/2026).
- [ ] Solo lectura en producción (el usuario entra al panel): exportar la lista de slugs actuales y confirmar que ninguno quedará sombreado. Hoy se ven 32.

### Tarea 1: la regla del slug

**Archivos:** crear `app/slugs.py`; modificar `app/main.py:291-315` (create_link); probar en `tests/test_slug_rutas.py` (nuevo).

**Interfaces producidas:**
- `primeros_tramos_reservados(app) -> frozenset[str]`: primer tramo de cada ruta y montaje de `app.routes` + `{"favicon.ico", "m", "e"}` (`m` y `e`: rutas de las ramas de respaldo 002/007, por si se unen).
- `valida_slug(slug: str, reservados: frozenset[str]) -> str | None`: `None` si vale; si no, el mensaje en español.
- `TRAMO = r"[a-z0-9]([a-z0-9-]*[a-z0-9])?"`, slug = `TRAMO(/TRAMO){0,4}`, largo ≤ 100, último tramo distinto de `ir` y de `deliver`.

- [ ] **Prueba que falla** (en `tests/test_slug_rutas.py`, con las fixtures `cliente`/`admin` como en `test_acortador.py`):
  - `clientes/colgate/propuesta` → 200 y el `slug` vuelve igual.
  - `vallas-caracas` (un tramo) → 200, como hoy.
  - 422 para: `/a`, `a/`, `a//b`, `a/-b`, `A/b`, `a/b/c/d/e/f` (6 tramos), 101 caracteres, `a/ir`, `a/deliver`, `panel/x`, `c/x`, `p/x`, `api/x`, `static/x`, `media/x`, `docs/x`, `admin/x`, `a'b`, `a"b`, `a<b`, `a/../b`.
- [ ] Correr → falla.
- [ ] Implementar `app/slugs.py` y usar `valida_slug` en `create_link` **antes** de las consultas de unicidad (hoy la forma se valida después). El 409 de slug o destino repetido queda igual.
- [ ] Correr el archivo nuevo y `tests/test_acortador.py` → verde.
- [ ] Commit `feat(013): el slug admite varios tramos separados por /`.

### Tarea 2: la redirección de siempre

**Archivos:** `app/main.py:449` (`redirect_to_target`); pruebas en `tests/test_slug_rutas.py`; ajustar el inventario de rutas en `tests/test_acortador.py:181-183`.

- [ ] **Pruebas que fallan:**
  - `test_varios_tramos_redirige`: GET `/clientes/colgate/propuesta` → 307 a su destino, `click_count` +1.
  - `test_un_tramo_igual_que_antes`: 307, clic +1.
  - `test_barra_final_sigue_llegando`: GET `/vallas-caracas/` → 307 a `/vallas-caracas` (sin contar clic); siguiendo la redirección, se llega al destino y se cuenta **un** clic.
  - `test_barra_codificada`: GET `/clientes%2Fcolgate%2Fpropuesta` → mismo 307.
  - `test_inexistente_404` y `test_inactivo_404`.
  - `test_rutas_del_sistema_intactas`: `/health` 200, `/admin` 200, `/panel/entrar` 200, `/static/click-id.js` 200.
- [ ] Correr → fallan.
- [ ] Cambiar a `@app.get("/{slug:path}")`, que siga siendo la **última** ruta. Si `slug` termina en `/`, responder 307 a la misma dirección sin la barra final (con su query), sin tocar la base.
- [ ] Inventario de `test_acortador.py`: `/{slug}` → `/{slug:path}` (justificado en `spec.md`).
- [ ] Toda la suite → verde. Commit `feat(013): la redirección acepta slugs de varios tramos`.

### Tarea 3: enlace con click_id y registro de entrega

**Archivos:** `app/click_id.py:118-175`, `app/main.py:409-410`; pruebas en `tests/test_click_id.py` y `tests/test_slug_rutas.py`.

- [ ] **Pruebas que fallan:**
  - `test_c_varios_tramos_sirve_la_pagina`: GET `/c/clientes/colgate/propuesta` → 200 y el HTML trae `data-ir="/c/clientes/colgate/propuesta/ir"` (barras sin codificar).
  - `test_c_varios_tramos_cuenta_el_clic`: GET `/c/clientes/colgate/propuesta/ir?click_id=…&q=utm_source%3Dig` → 307 al destino con `click_id` y `utm_source`; clic +1 con `click_id` guardado.
  - `test_c_referer_propio_se_reemplaza`: con Referer = la propia página `/c/clientes/colgate/propuesta`, se guarda `ref`.
  - `test_deliver_varios_tramos`: POST y GET `/api/links/clientes/colgate/propuesta/deliver?channel=wifi` con clave → 200 y una `Delivery`.
- [ ] Correr → fallan.
- [ ] `/c/{slug:path}/ir` declarada **antes** que `/c/{slug:path}`; `quote(slug, safe='/')`; comparación del Referer con `unquote(...)`. `deliver` con `{slug:path}`.
- [ ] Toda la suite → verde. Commit `feat(013): /c/ y /deliver aceptan slugs de varios tramos`.

### Tarea 4: el panel `/admin`

**Archivos:** `app/templates/admin.html` (477-480 ayuda y vista previa, 639-641, 799-800, 846-863 tabla).

- [ ] Texto de ayuda bajo «Slug personalizado»: «Puedes usar / para rutas: clientes/colgate/propuesta». Ejemplo del campo: `clientes/colgate/propuesta`.
- [ ] En la tabla, el slug pasa por la función de escape existente (o `data-slug` + `textContent`) en `href`, texto y botón copiar.
- [ ] Prueba `test_admin_muestra_ayuda_de_barra` (el HTML de `/admin` contiene la ayuda) + toda la suite → verde.
- [ ] **Prueba real con clics** (regla 10) en local, con el navegador integrado: crear `clientes/prueba/uno`, ver la vista previa, copiar, abrir el enlace, ver el clic en estadísticas; un enlace de un tramo, igual. Capturas como evidencia.
- [ ] Commit `feat(013): el panel explica y muestra los slugs con /`.

### Tarea 5: documentación y cierre

- [ ] README (sección del acortador): las reglas del slug. `tasks.md` de la 013 marcado.
- [ ] Revisión del cambio completo con `/code-review` y `security-review`; corregir lo que salga.
- [ ] Suite completa → **815 + nuevas, 0 fallos**. Push de la rama y PR. **Alto aquí.**

### Tarea 6: despliegue (solo con orden expresa del usuario)

- [ ] Unir el PR a `main` → Easypanel despliega solo.
- [ ] Comprobar: `/health` 200; dos enlaces antiguos reales siguen dando 307 a su destino; crear `prueba/varios/tramos` → 307, `/c/` funciona, clic visible; desactivarlo después.
- [ ] Si algo falla: revertir el commit de unión en `main` (vuelve el código anterior en ~1 min; no hay datos que deshacer).

---

## Análisis de riesgo

| # | Riesgo | Prob. | Impacto | Mitigación | Prueba que lo vigila |
|---|---|---|---|---|---|
| R1 | Enlaces impresos o compartidos dejan de abrir (vallas, QR) | Baja | **Muy alto** | Cambio compatible: el mismo slug de un tramo pasa por la misma consulta; la barra final conserva su redirección actual | `test_la_redireccion_sigue_funcionando` (existente), `test_un_tramo_igual_que_antes`, `test_barra_final_sigue_llegando` |
| R2 | Un slug nuevo tapa una pantalla del sistema (`/panel/...`, `/api/...`) o queda tapado por ella | Media | Alto | Primer tramo reservado, calculado de las rutas reales, no de una lista a mano | `test_primer_tramo_reservado`, `test_rutas_del_sistema_intactas` |
| R3 | `/c/` cuenta mal o no redirige por el orden de rutas | Media | Alto (se pierde la medición de anuncios) | `/ir` declarada primero; `ir` prohibido como último tramo | `test_c_varios_tramos_cuenta_el_clic` |
| R4 | El proxy de Easypanel altera `%2F` | Baja | Medio | Las barras viajan sin codificar (`safe='/'`) | `test_c_varios_tramos_sirve_la_pagina` + prueba en producción (Tarea 6) |
| R5 | Inyección de código por el slug en la tabla del panel | Baja | Alto | Alfabeto estricto en el servidor + escape en la tabla | `test_slug_con_comillas_se_rechaza` |
| R6 | Integraciones externas (Kommo/N8N, portal WiFi) | Baja | Medio | `deliver` y `/{slug}` siguen aceptando lo mismo de hoy | `test_deliver_varios_tramos` + inventario de rutas |
| R7 | Las ramas de respaldo 002/007 chocan al unirlas después | Alta (si se unen) | Medio | Ellas reescriben `redirect_to_target`; al unirlas, conservar `{slug:path}` y la barra final. `m` y `e` ya quedan reservados | Inventario de rutas de `test_acortador.py` |
| R8 | El despliegue cae en horario de uso | Baja | Medio | Desplegar en horario tranquilo; reversión de un commit | `/health` + enlaces antiguos (Tarea 6) |
| R9 | Slug de 3 tramos supera la columna (100) | Baja | Bajo | Tope de 100 en la validación | caso de 101 caracteres |

**Complejidad:** media-baja. Unas 60 líneas de código y unas 30 pruebas nuevas, en 3 archivos de la app y 1 plantilla.

**Lo que no cubre:** `/p/<slug>` (entregas, slugs automáticos de un tramo) y editar slugs existentes.
