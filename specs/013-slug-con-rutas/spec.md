# 013 · Enlaces cortos con rutas de varios niveles

**Estado:** borrador para aprobación · **Fecha:** 2026-12-05 · **Pedido del usuario:** «el slug pueda
construir rutas con más de un "/"».

## Qué se quiere

Hoy un enlace corto es un solo tramo: `links.centauroads.com/propuesta-colgate`. Se quiere poder
crear enlaces con varios tramos, por ejemplo:

- `links.centauroads.com/colgate/propuesta`
- `links.centauroads.com/clientes/colgate/2026/propuesta`

y que se comporten igual que los de un tramo: redirección 307 directa, clic registrado, estadísticas,
botón de copiar, enlace con click_id (`/c/...`) y registro de entrega por canal (`/deliver`).

## Historias

1. **Crear** (panel `/admin`): escribo `clientes/colgate/propuesta` en «Slug personalizado», la
   vista previa muestra la dirección completa y el enlace se crea.
2. **Abrir**: quien abre `links.centauroads.com/clientes/colgate/propuesta` llega al destino con un
   307, sin página intermedia, y el clic cuenta.
3. **Con click_id**: `links.centauroads.com/c/clientes/colgate/propuesta` funciona igual que hoy
   `/c/<slug>`, con sus parámetros reenviados.
4. **Entrega por canal**: `POST /api/links/clientes/colgate/propuesta/deliver?channel=wifi` registra
   la entrega (lo usan Kommo/N8N y el plan del portal WiFi).

## Reglas del slug (nuevas)

| Regla | Valor |
|---|---|
| Caracteres | minúsculas `a-z`, números `0-9`, guion `-` y barra `/` |
| Forma de cada tramo | igual que el slug de hoy: empieza y termina en letra o número |
| Tramos | de 1 a 5 |
| Largo total | máximo 100 caracteres (lo que admite la columna `links.slug`) |
| Barras | ni al principio, ni al final, ni dos seguidas |
| Primer tramo reservado | el primer tramo de cualquier ruta de la aplicación (hoy: `admin`, `api`, `static`, `health`, `c`, `p`, `panel`, `media`, `docs`, `redoc`, `openapi.json`), más `favicon.ico`, `m` y `e` (rutas de las ramas de respaldo 002 y 007) |
| Último tramo reservado | `ir` y `deliver` (los usan `/c/<slug>/ir` y `/api/links/<slug>/deliver`) |

Los slugs de un tramo que ya existen cumplen estas reglas: **ningún enlace actual cambia**.

## Fuera de alcance

- `/p/<slug>` y `/p/<slug>/<espacio>` (entregas a medida): sus slugs los genera el sistema
  (`e` + 7 caracteres) y siguen siendo de un tramo.
- Editar el slug de un enlace existente (hoy no se puede y sigue sin poderse).
- Mayúsculas, acentos, espacios u otros signos.

## Justificación ante la constitución (Principio I)

Se amplía el contrato de tres rutas existentes: `/{slug}`, `/c/{slug}` (+ `/ir`) y
`/api/links/{slug}/deliver`. La ampliación es compatible: toda dirección que responde hoy responde
igual después. No hay migración de base de datos ni se toca el volumen `/app/data`.

## Criterios de aceptación

- Todas las pruebas existentes siguen en verde.
- Las pruebas nuevas cubren cada regla de la tabla y cada historia.
- En local: un slug de tres tramos se crea, redirige (307), cuenta el clic, funciona por `/c/` y
  por `/deliver`; un slug de un tramo se comporta exactamente como antes.
- En producción, tras el despliegue autorizado: `/health` 200, un enlace antiguo real sigue
  redirigiendo y un enlace de prueba de varios tramos funciona y luego se desactiva.
