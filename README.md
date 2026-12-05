# ⚡ CentauroADS Links

**Acortador de URLs, compositor de correos y entregas a medida de Centauro ADS.**
En producción en `https://links.centauroads.com`.

Tres piezas en un mismo servicio:

| Pieza | Para qué | Dónde |
|---|---|---|
| **Compositor de correos** | Arma los correos de servicios (plantillas A–H) para pegarlos en Gmail | `/panel` → entrar → compositor |
| **Entregas a medida** | La plantilla H: sube el PDF de Canva, genera el carrusel y un enlace propio con tarjeta de WhatsApp | Dentro del compositor |
| **Líneas de negocio** | El catálogo de servicios que ofrecen los correos: alta, edición, orden, plantillas, ficha y grupos | `/panel/lineas` |
| **Textos de los perfiles** | Lo que dice el correo a cada tipo de cliente: mensaje, asuntos y bloque propio | `/panel/textos` |
| **Equipo** | Quién entra al panel, su rol y su contraseña | `/panel/equipo` |
| **Acortador** | Enlaces cortos con registro de clics | `/admin` y `/{slug}` |

El enlace para el equipo es **`https://mails.centauroads.com`**: pide el correo y después abre el
compositor. El compositor no se abre sin haber entrado. `links.centauroads.com` es el mismo servicio
con el nombre del acortador: sus enlaces cortos no cambian.

---

## Requisitos

| Qué | Versión | Para qué |
|---|---|---|
| Git | cualquiera | bajar el repositorio |
| **Python** | **3.12** (sirve de 3.10 a 3.13) | la aplicación |
| Node.js | 18 o superior | solo para construir las plantillas y para parte de las pruebas |
| Docker | — | solo para desplegar |

> **No uses Python 3.14.** `pydantic==2.10.4` no tiene versión para 3.14 y la instalación falla al
> compilar. En Windows, si 3.14 es tu Python por defecto, usa `py -3.12` como en los pasos de abajo.
> El fichero `.python-version` fija 3.12 para las herramientas que lo leen.

No hace falta nada más: ni base de datos aparte (usa SQLite), ni ffmpeg, ni cuentas externas.

---

## Instalar y arrancar en un equipo nuevo

### 1. Bajar e instalar

```bash
git clone https://github.com/joao1975-rgb/centauroads-links.git
cd centauroads-links

# Windows (PowerShell o Git Bash; con barras normales funciona en los dos)
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt -r requirements-dev.txt

# macOS / Linux
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
```

### 2. Configurar

Copia `.env.example` a `.env` y rellénalo. **`.env` no se sube nunca al repositorio.** Para
empezar en local bastan tres líneas:

```ini
PANEL_BOOTSTRAP=tu.correo@centauroads.com
SUPERADMIN_USER=arranque
SUPERADMIN_PASS=una-clave-larga-inventada-para-este-equipo
```

Todas las variables, con lo que hace cada una, están en [Variables de entorno](#variables-de-entorno).

### 3. Arrancar

```bash
# Windows
.venv/Scripts/python -m uvicorn app.main:app --env-file .env --port 8005
# macOS / Linux
.venv/bin/python -m uvicorn app.main:app --env-file .env --port 8005
```

`--env-file` carga el `.env` (viene con `uvicorn[standard]`, no hay que instalar nada más).
Comprueba que responde: `http://localhost:8005/health` → `{"status":"ok",...}`.

### 4. Primer acceso

Abre **`http://localhost:8005/panel`** y entra con la credencial de superadmin: en «Correo» el valor
de `SUPERADMIN_USER` y en «Contraseña» el de `SUPERADMIN_PASS`. Llegas al **Centro de control**
(`/panel/inicio`), con tres salidas: el compositor, la administración (Líneas de negocio y Textos de
los perfiles) y los accesos (**Equipo**), donde se dan de alta las cuentas del equipo, se les cambia el
rol y se les pone contraseña.

La cuenta del superadmin es una fila más de la lista, sin contraseña guardada: la suya es siempre
`SUPERADMIN_PASS` y se cambia en el entorno (EasyPanel), no en el panel. Desde el panel no se le puede
dar de baja, cambiar el rol o el correo, ni poner contraseña.

Después de entrar, los administradores llegan al Centro de control y los comerciales al compositor.

Si prefieres la consola, la credencial de superadmin también pone la primera contraseña a una cuenta
que ya esté en la lista (`PANEL_BOOTSTRAP` o Equipo):

```bash
curl -X POST http://localhost:8005/api/panel/arranque/contrasena \
  -H "Content-Type: application/json" \
  -d '{"user":"arranque","password":"<SUPERADMIN_PASS>","email":"tu.correo@centauroads.com","nueva":"<tu contraseña, 12+ caracteres>"}'
```

```powershell
# Lo mismo en PowerShell
Invoke-RestMethod -Method Post -Uri http://localhost:8005/api/panel/arranque/contrasena `
  -ContentType "application/json" `
  -Body '{"user":"arranque","password":"<SUPERADMIN_PASS>","email":"tu.correo@centauroads.com","nueva":"<tu contraseña>"}'
```

Responde `{"ok":true,...}` y esa cuenta ya puede entrar con su correo y esa contraseña.

Quien tenga Google no necesita contraseña si está configurado `GOOGLE_CLIENT_ID`.

> Si vas a entrar desde otro equipo de la red local por `http://192.168…` (sin HTTPS), añade
> `COOKIE_INSEGURA=1`: sin HTTPS el navegador no guarda la sesión. En `localhost` no hace falta.
> Ojo: eso vale para los navegadores. Herramientas como PowerShell (`Invoke-WebRequest`) no envían
> la cookie por `http` ni en `localhost`: para probar el API con scripts, añade `COOKIE_INSEGURA=1`.

### 5. Pruebas y plantillas

```bash
.venv/Scripts/python -m pytest            # Windows   (macOS/Linux: .venv/bin/python -m pytest)
node prototipos/mail/build.js             # construye las 16 plantillas y el compositor publicable
```

`build.js` tiene dos guardias: el contacto vigente en todos los correos, y que las plantillas no
cambien ni un byte sin querer. Si un cambio en una plantilla es deliberado:
`GOLDEN_UPDATE=1 node prototipos/mail/build.js`.

> En Windows, después de construir, git puede marcar `app/static/email/compositor.html` como
> modificado aunque el contenido sea idéntico: son los finales de línea. `.gitattributes` lo evita.

---

## Variables de entorno

Se definen en `.env` (local) o en EasyPanel (producción). Ninguna es un dato del código.

| Variable | Obligatoria | Qué hace |
|---|---|---|
| `SESSION_SECRET` | **En producción, sí** | Firma las sesiones del panel. Si falta, se genera una y se guarda en `data/session.key`: funciona mientras esa carpeta no se pierda. Defínela para no depender del disco |
| `PANEL_BOOTSTRAP` | Para el primer acceso | Correos separados por comas que entran como administradores. Sin nadie en la lista, **no entra nadie**. Es idempotente y no reactiva bajas |
| `SUPERADMIN_USER` / `SUPERADMIN_PASS` | Para el primer acceso | Credencial de arranque: pone la primera contraseña a alguien de la lista y cambia la clave del acortador. Sin ellas esas rutas responden 503. No es un usuario del panel |
| `ADMIN_KEY` | No | Clave del acortador (cabecera `X-Admin-Key`). Si falta, se genera una y se guarda en `data/admin.key` (nunca se escribe en el log) |
| `GOOGLE_CLIENT_ID` | No | Activa «Entrar con Google». Sin ella solo se entra con contraseña y el botón no se muestra |
| `CORS_ORIGINS` | No | Orígenes propios que pueden llamar a la API desde otro dominio, separados por comas. Vacío = ninguno (el panel se sirve desde el mismo dominio). Nunca `*` |
| `DATABASE_URL` | No | Por defecto `sqlite:///./data/centaurads_links.db`. Acepta PostgreSQL |
| `DATA_DIR` | No | Carpeta de datos de las entregas (PDF convertidos, carruseles). Por defecto `data` |
| `COOKIE_INSEGURA` | No | `1` permite la sesión sin HTTPS. Solo para probar en la red local; **nunca en producción** |
| `ADMIN_KEY_FILE` / `SESSION_SECRET_FILE` | No | Dónde se guardan las claves generadas. Por defecto `data/admin.key` y `data/session.key` |

Todo lo que genera la aplicación vive en **`data/`**: la base de datos, las dos claves generadas y
las entregas. En producción esa carpeta es un volumen persistente; perderla es perder todo.

---

## Líneas de negocio y entregas

### Líneas de negocio (`/panel/lineas`)

Lo que los correos ofrecen como servicios ya no está escrito en el código: vive en la base y lo
administra el equipo (especificación 003). Los administradores añaden, editan, ordenan, retiran y
devuelven líneas; los comerciales las ven sin poder cambiarlas.

- **Plantillas**: cada línea dice en cuáles de la A a la H sale.
- **Ficha técnica** (opcional): con ubicación, medidas o tráfico, la línea entra en la tabla de
  agencias y en el inventario de la E. El precio «desde» solo sale con el modo de precios encendido.
- **Grupos de la plantilla D**: se crean y se renombran aquí; cada línea elige el suyo.
- **Fotos**: se reducen a 1072 px y se guardan en el volumen (`/app/data/lineas`), nunca se borran
  (un correo enviado puede apuntar a ellas).
- **Catálogo de serie**: `build.js` lo exporta de `render.js` a `app/static/email/catalogo-serie.json`
  y el servidor se siembra de ahí **solo si las tablas están vacías**.
- El compositor pide el catálogo al abrirse. Lo editado aquí llega a los compositores del equipo
  sin pisar lo que cada persona escribió a mano.

### Estilo del título (en el compositor)

Junto al título, dos selectores (especificación 007):

- **Tipografía**: Centauro (la de hoy), Impacto (Impact en mayúsculas + Georgia), Editorial (Georgia
  itálica + Arial) o Moderna (Arial Black + Verdana). Cambia título y texto de todo el correo. Solo
  fuentes de sistema, con sus respaldos: Gmail no carga fuentes de internet.
- **Tamaño del título**: Base (el de hoy en cada plantilla), Grande (×1,25) o Máximo (×1,5). Es un solo
  tamaño para escritorio y móvil, así que si la palabra más larga no cabe a lo ancho de un teléfono
  (327 px) el motor lo baja lo justo —hasta el 60 % del base— y el compositor lo avisa. Las parejas
  anchas (Moderna, Editorial) se ajustan antes que Impacto, que es condensada.
- En la H se guardan con la entrega.

### Textos de los perfiles (`/panel/textos`)

Lo que dice el correo a cada tipo de cliente (Agencias, Cliente nuevo, Phygital y General) lo cambia
un administrador sin programar (especificación 005); los comerciales lo ven sin poder cambiarlo.

- **Mensaje**: texto previo, título, subtítulo, entrada, cierre y botón de cada perfil. Admiten
  `{destinatario}` y `{empresa}`. El General no tiene mensaje propio: usa lo que se escribe en el
  compositor.
- **Asuntos**: los tres de cada perfil, General incluido. La etiqueta (Directo, Beneficio,
  Curiosidad) no cambia.
- **Bloque propio**: los tres pasos de la ruta del cliente nuevo, las casillas y la nota del puente
  de phygital, y las cabeceras de la tabla de agencias.
- **Solo se guardan los cambios** (tabla `textos_perfil`). Lo demás es el texto de serie, que vive en
  `render.js`; `build.js` lo exporta a `app/static/email/textos-perfil-serie.json` y el servidor solo
  acepta las claves de ese archivo. «Volver al de serie» borra el cambio.
- Cada cambio queda en el registro con quién lo hizo y el texto que había antes.
- El compositor pide los cambios al abrirse; si no llegan, sigue con los de serie y lo avisa.

### Entregas (plantilla H)

- **La entrega**, arriba del panel: cuál se está editando, **abrir una guardada** desde cualquier
  computadora y **empezar una nueva** (sin ella, guardar la del siguiente cliente pisaba la anterior).
- **Dueño**: una entrega la ven y la modifican quien la creó y los administradores; para los demás
  no existe.
- **Espacios que la acompañan** (especificación 004): cada espacio puede llevar, **solo en esa
  entrega**, su enlace, nombre, cobertura y su propio carrusel, armado con el mismo flujo que la
  presentación principal. «Volver al estándar» lo deja como el catálogo. Las plantillas A–G y las
  demás entregas no lo ven.
- **Guardado automático** (especificación 009): con la entrega ya guardada y su contacto elegido,
  lo que cambia en el paso 1 (enlace, título, textos, estilo) y en los espacios (incluidos y orden)
  se guarda solo al segundo, y el paso 1 dice «Guardado» o «Sin guardar: <motivo>». El enlace del
  cliente (`/p/<slug>`) lleva a lo **guardado**: por eso no se copia nada con cambios sin guardar
  (se guarda y se pide repetir). Si el enlace de Canva cambia y la entrega ya tiene imágenes, se
  avisa de que siguen siendo las de la presentación anterior.
- **Orden de los espacios** (009): ↑ y ↓ junto a cada espacio (del catálogo o a medida). Es de cada
  entrega (`orden_espacios`) y lo siguen el correo, el texto plano y WhatsApp.
- **WhatsApp por bloques** (010): WhatsApp solo dibuja la tarjeta del PRIMER enlace de cada
  mensaje. El mensaje principal lleva la de la propuesta (sin lista de enlaces); cada espacio va en
  su propio mensaje con su **enlace propio** `/p/<slug>/<espacio>`, cuya tarjeta lleva su foto (la
  portada ligera de su carrusel o la del catálogo), su nombre y su ubicación, y lleva a la
  presentación de ese espacio. En el paso 05 se eligen con casillas y «Copiar el siguiente · n de N»
  los copia en orden. Cada apertura se apunta con su espacio (`aperturas_espacios`).
  **«Copiar imagen de servicios»** copia una sola imagen con la portada y el nombre de cada espacio,
  en el orden de la entrega, para pegarla en WhatsApp como foto.
- **Imágenes de Vallas en la propuesta** (especificación 011): en el paso 03, «Usar las imágenes de
  Vallas» sube como páginas elegibles la foto del catálogo de Vallas, las de su banco (y extras) y su
  portada, sin repetidas; se eligen de 2 a 4 como con un PDF. Pide confirmación si ya hay imágenes.
- **Guía personalizada** (plantilla I, especificación 012): la F («Que te conozcan / Que te recuerden /
  Que te compren») por cliente. Se guarda como una entrega (contacto, guardado automático, enlace
  `/p/<slug>`, aperturas, WhatsApp por bloques). Sus textos y de 1 a 3 fases editables: se apagan y
  se reordenan; cada una con un producto del catálogo (sin repetir) y su presentación propia (enlace
  y PDF) o la del catálogo. `/p/<slug>` lleva a la presentación de la primera fase encendida. H e I
  tienen cada una su entrega abierta: cambiar de pestaña no guarda una encima de la otra.
- **Productos a medida** (especificación 008): «+ Añadir otro producto» pone, **solo en esa
  entrega**, algo que no está en el catálogo (nombre obligatorio, una línea de texto, enlace y su
  carrusel con la misma galería). Sale en el correo después de los espacios del catálogo; sin
  enlace, sin «Ver presentación». Como mucho 5 por entrega; hay que guardar la entrega antes.
  «Quitar» lo saca del correo (sus imágenes se quedan para los correos ya enviados).
  **«Pasar al catálogo»** (solo administradores) crea la línea de negocio con su nombre, texto,
  enlace y la primera imagen como foto, en todas las plantillas; si ya hay una línea con ese nombre,
  no crea nada. En esa entrega pasa a ser ese espacio, con su carrusel.
- El rótulo de la esquina y el texto corto de WhatsApp se guardan con la entrega.

---

## Direcciones

| Dirección | Qué es | Acceso |
|---|---|---|
| `/panel` | Pantalla de entrada (la que se comparte) | público |
| `/panel/inicio` | Centro de control: compositor, administración y accesos | administradores; un comercial va al compositor |
| `/static/email/compositor.html` | El compositor | **con sesión**; sin ella lleva a `/panel/entrar` y vuelve |
| `/panel/lineas` | Líneas de negocio | con sesión; editar, solo administradores |
| `/panel/textos` | Textos de los perfiles | con sesión; cambiar, solo administradores |
| `/panel/equipo` | Equipo | con sesión; gestionar a otros, solo administradores |
| `/static/email/*.png`, `*.gif`, `*.jpg` | Imágenes de los correos | público (las cargan los clientes) |
| `/media/lineas/{archivo}` | Fotos de las líneas de negocio | público (las cargan los clientes) |
| `/media/e/{clave}/…` | Imágenes de una entrega (y de sus espacios), con una clave que no se adivina | público |
| `/media/entregas/{id}/…` | Imágenes de las entregas **anteriores** a la clave, para no romper correos enviados | público |
| `/p/{slug}` | Enlace propio de una entrega: tarjeta para WhatsApp y robots, redirección a Canva para personas | público |
| `/p/{slug}/{espacio}` | Enlace propio de un espacio de la entrega (010): su tarjeta para WhatsApp; las personas van a su presentación | público |
| `/admin` | Panel del acortador | clave `X-Admin-Key` |
| `/{slug}` | Enlace corto → destino; el slug puede tener varios tramos (`a/b/c`, 013) | público |
| `/c/{slug}` | El mismo enlace corto, pero abre el destino con `?click_id=` y `fingerprint=`, y reenvía los parámetros de la llamada (ver abajo) | público |
| `/health` | Estado del servicio | público |

---

## Despliegue en EasyPanel (producción)

Servicio **`centauro-links`** en EasyPanel (DigitalOcean), dominio `links.centauroads.com`.

| Parámetro | Valor |
|---|---|
| Fuente | GitHub, rama `main` de este repositorio |
| Build | `Dockerfile` (Python 3.12) |
| Puerto | **8005**. La aplicación escucha también en el 8000, que usaba la configuración antigua del dominio |
| Volumen | montado en **`/app/data`** |
| Variables | las de la tabla de arriba; como mínimo `SESSION_SECRET`, `PANEL_BOOTSTRAP` y `SUPERADMIN_*` |

- **El repositorio es público.** Si se hace privado, EasyPanel falla con «Repository not found»
  hasta que se le da un token de GitHub de solo lectura en la configuración de la fuente del servicio.
- **Para verificar un despliegue**, no basta con `/health`: comprueba algo que **ese** commit
  cambia. Un fichero servido (`git hash-object` de `/static/email/render.js?cb=<n>`), una ruta nueva
  (que pase de 404 a 401) o un campo nuevo en `/openapi.json`, que es público.
- **El despliegue es automático** (webhook de GitHub → «Deployment Trigger» de EasyPanel, en
  `application/json`). Si un push no despliega aunque GitHub diga 200, reenvía la última entrega
  del webhook desde GitHub (Settings → Webhooks → Recent Deliveries → Redeliver).
- Con Docker en local: `docker compose up --build` y abre `http://localhost:8005/panel`.

## Copias de seguridad

`scripts/backup_sqlite.sh` hace copias en caliente de la base, cifradas y verificadas, a
DigitalOcean Spaces. Cómo configurarlo, restaurar y programarlo: [`scripts/BACKUP.md`](scripts/BACKUP.md).

---

## API del acortador

Los endpoints de `/api/links` requieren la clave en la cabecera `X-Admin-Key: <clave>` (solo la
cabecera: `?admin_key=` ya no se acepta porque quedaba en los logs y en el historial).

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/api/links` | Listar todos los enlaces |
| `POST` | `/api/links` | Crear enlace nuevo |
| `PUT` | `/api/links/{id}` | Actualizar enlace |
| `DELETE` | `/api/links/{id}` | Eliminar enlace |
| `GET` | `/api/links/{id}/stats` | Estadísticas de clics |

```bash
curl -X POST "http://localhost:8005/api/links" -H "X-Admin-Key: $ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "slug": "propuesta-fifa-2026",
    "target_url": "https://www.canva.com/design/DAHFJ8q9h9E/...",
    "name": "Propuesta FIFA World Cup 2026",
    "category": "propuesta"
  }'
```

Categorías: `propuesta`, `presentacion`, `video`, `portafolio`, `campaña`, `general`.

### Reglas del slug (013)

El slug puede tener **varios tramos separados por `/`**: `links.centauroads.com/clientes/colgate/propuesta`
funciona igual que un enlace de un tramo (307 directo, clic, estadísticas, `/c/...` y `/deliver`).

- Minúsculas, números y guiones en cada tramo; cada tramo empieza y termina en letra o número.
- De 1 a 5 tramos y hasta 100 caracteres. Sin `/` al principio ni al final, ni dos seguidas.
- El primer tramo no puede ser una ruta del sistema (`admin`, `api`, `c`, `p`, `panel`, `media`,
  `static`, `health`, `docs`, `redoc`, `openapi.json`, `favicon.ico`, `m`, `e`). La lista se calcula
  de las rutas reales de la aplicación (`app/slugs.py`).
- El último tramo no puede ser `ir` ni `deliver`.
- Con barra final (`/vallas/`) se redirige a la dirección sin barra, como siempre.

Detalle y razones en `specs/013-slug-con-rutas/`.

Por cada clic se registran IP, navegador, procedencia y fecha; se consultan en `/api/links/{id}/stats`.

### Enlace con `click_id` (`/c/{slug}`)

Cualquier enlace corto sirve también con `/c/` delante, sin crear nada nuevo:
`links.centauroads.com/mi-slug` → `links.centauroads.com/c/mi-slug`. Esa dirección carga
`/static/click-id.js`, que calcula dos valores, los guarda con el clic (paso `/c/{slug}/ir`) y abre
el destino con `?click_id=<valor>&fingerprint=<huella>`:

- `fingerprint`: siempre, la huella del dispositivo, `fp.<28 hex>` (mismo teléfono → mismo valor).
- `click_id`:

| Llega… | `click_id` |
|---|---|
| desde un anuncio de Meta (`?fbclid=…`) | el fbc de Meta, `fb.1.<milisegundos>.<fbclid>`; queda en la cookie `_fbc` 90 días |
| sin `fbclid`, pero con la cookie `_fbc` de un clic anterior | ese mismo fbc |
| sin ninguno de los dos | la huella (igual que `fingerprint`) |

- Los dos se ven en el panel, en «Estadísticas de Audiencia» (columna `click_id / fingerprint`), y
  en `/api/links/{id}/stats`. Las columnas `clicks.click_id` y `clicks.fingerprint` las añade la
  migración al arrancar; los clics anteriores quedan vacíos.
- El clic cuenta en las estadísticas igual que en `/{slug}`, que **no cambia** (sigue siendo un 307
  directo). Lo cuenta `/c/{slug}/ir`, no la página: los robots que solo leen la página no suman.
- **Reenvía los parámetros de la llamada** (`utm_*`, `fbclid`…) al destino; `/{slug}` no lo hace.
  Si el destino ya tenía ese parámetro, gana el de la llamada. `click_id` y `fingerprint` siempre son
  los calculados (los que lleguen en la llamada se ignoran). Máximo 30 parámetros, 1000 caracteres cada uno.
  Ejemplo: `/c/promo?utm_campaign=Nov&fbclid=X` → `destino?utm_campaign=Nov&fbclid=X&click_id=fb.1.…&fingerprint=fp.…`.
- Sin JavaScript se abre el destino igualmente, con el fbc si había `fbclid` y los parámetros (sin huella).
- La regla del fbc es la de `meta-events` (`public/centauro-meta.js`); las señales de la huella son
  las que recoge `qr-tracking` en `/tracking`, quitando las que cambian entre visitas.
- En Meta Ads, el enlace del anuncio es el de `/c/`: Meta le añade el `fbclid` solo.

#### Enlace principal con huella (opcional, por enlace)

En «Editar enlace» → **Enlace principal con huella** se puede encender «Agregar click_id» y/o
«Agregar fingerprint (huella)». Con alguna encendida, el enlace corto normal `/{slug}` carga la misma
página que `/c/{slug}` y abre el destino agregando solo lo encendido (`click_id`, `fingerprint` o ambos).

- Apagado por defecto: sin tocar nada, `/{slug}` es el 307 directo de siempre.
- Los robots de vista previa (WhatsApp, Facebook, Google, Bing, Telegram…) siguen yendo directo con 307.
- El clic se cuenta al pasar por `/c/{slug}/ir?desde=enlace` y guarda siempre los dos valores calculados.
- La página suma cerca de 1 s. Sin JavaScript, el destino se abre igual.
- API: `calcula_click_id` y `calcula_fingerprint` en `PUT /api/links/{id}` y en la respuesta.
  Detalle en `specs/014-enlace-principal-huella/`.

---

## Seguridad

- **Panel de correos:** entrada con contraseña (argon2) o con Google, limitada a una lista de
  autorizados. Sesión en cookie firmada, solo HTTPS, 8 horas. Una baja corta el acceso al momento.
- **Límite de intentos**: 10 fallos de contraseña o 5 de superadmin por dirección bloquean 15 minutos.
- **Entregas con dueño**: solo quien la creó y los administradores.
- **Origen**: las escrituras en `/api/` con una cabecera `Origin` ajena (ni el propio dominio ni
  `CORS_ORIGINS`) se rechazan con 403; las que no la mandan (guiones, `curl`) pasan.
- **Marcos**: ninguna página se deja meter dentro de otro sitio (`X-Frame-Options`, `frame-ancestors`).
- **Subidas**: en las entregas, PDF o imágenes de hasta 25 MB, 20 ficheros por vez y 40 megapíxeles
  por imagen; las fotos de las líneas de negocio, hasta 8 MB.
- **Acortador:** clave `X-Admin-Key`.
- Ningún secreto en el código ni en el repositorio: todo por variables de entorno. `gitleaks`
  revisa cada commit (`.gitleaks.toml`). En un clon nuevo el gancho no se activa solo:
  `git config core.hooksPath .githooks` (necesita [gitleaks](https://github.com/gitleaks/gitleaks) instalado).
- HTTPS lo pone EasyPanel (Let's Encrypt).

---

**Desarrollado para Centauro ADS**
