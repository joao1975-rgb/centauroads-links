# 014 · Enlace principal con huella

**Estado:** implementado en local, sin desplegar · **Fecha:** 2026-12-05 · **Pedido del usuario:** que el
enlace corto principal `/{slug}` pueda comportarse como `/c/{slug}` (calcular click_id y fingerprint y
agregarlos al destino), activado por enlace desde el diálogo de edición.

## Qué hace

En «Editar enlace» hay un grupo **Enlace principal con huella** con dos casillas: *Agregar click_id* y
*Agregar fingerprint (huella)*. Con al menos una encendida, abrir `links.centauroads.com/<slug>`:

1. carga la misma página que `/c/<slug>` (`click_id.html` + `static/click-id.js`), que calcula los valores;
2. sigue a `/c/<slug>/ir?desde=enlace&…`, que cuenta el clic y redirige (307) al destino agregando
   **solo** lo que se activó: `click_id`, `fingerprint` o ambos. Mismos nombres de parámetro que en `/c/`.

## Reglas

- Columnas nuevas en `links`: `calcula_click_id` y `calcula_fingerprint`, BOOLEAN, nulas, sin valor por
  defecto en SQL. NULL = apagado. La migración las añade al arrancar (aditiva, idempotente).
- API: `PUT /api/links/{id}` acepta ambas (`Optional[bool]`); si no vienen, no se tocan. `LinkOut` las
  devuelve siempre como `true`/`false`. La creación no cambia (apagado).
- `/{slug}`: la barra final y el 404 (inexistente o inactivo) no cambian. Con casillas apagadas, o con un
  User-Agent de robot (`es_robot` en `app/click_id.py`: WhatsApp, Facebook, Google, Bing, Telegram, X…),
  es exactamente el de hoy: cuenta el clic y 307 al destino.
- La página no cuenta el clic; lo cuenta `/ir`. La respuesta lleva `Cache-Control: no-store` y
  `X-Robots-Tag: noindex`.
- `/c/<slug>/ir` recibe `desde=enlace` opcional. La fila del clic guarda siempre los dos valores
  calculados (medición); al destino solo va lo activado. Sin `desde` (flujo `/c/`) siempre van los dos.
- El Referer de `/ir` se reemplaza por `ref` también cuando es la página `/<slug>`, no solo `/c/<slug>`.
- Sin JavaScript, el `noscript` abre el destino igual (con el fbc si había `fbclid` y los parámetros).

## Compatibilidad con el principio I

El contrato de `/{slug}` solo cambia para los enlaces cuyo dueño lo activa; por defecto está apagado
y los enlaces existentes (columnas NULL) siguen con el 307 directo. Las columnas son opcionales y
solo se añaden, así que el código anterior sigue funcionando sobre la base migrada. Los robots de
vista previa mantienen el 307.

## Riesgos

- Vistas previas y Google Ads: los robots no ejecutan JavaScript; la regla por User-Agent los manda
  directo. Un robot nuevo que no esté en la lista vería la página (con su `noscript`), sin sumar clic.
- Navegador sin JavaScript: cae al destino por `noscript` y por el temporizador de 2,5 s de la página.
- Latencia: la página suma cerca de 1 s antes de llegar al destino.
