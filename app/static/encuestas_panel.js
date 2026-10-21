'use strict';
/*
 * Utilidades de las pantallas de encuestas del panel (spec 007, US1).
 * - Todo dato se escribe como TEXTO (textContent): lo teclea gente.
 * - Cada formulario estrena una Idempotency-Key al abrirse y la reutiliza en los reintentos del mismo envío.
 *   Se conserva mientras no haya respuesta definitiva (sin red o error del servidor, ≥ 500): así un doble clic
 *   o un corte no duplican nada. Tras una respuesta definitiva (< 500) el formulario estrena otra, porque lo
 *   siguiente ya es otro envío (un contrato nuevo o una corrección).
 */

function el(tag, clase, texto) {
  const n = document.createElement(tag);
  if (clase) n.className = clase;
  if (texto !== undefined && texto !== null) n.textContent = String(texto);
  return n;
}

function nuevaClave() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 15) | 64;
  b[8] = (b[8] & 63) | 128;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
  return h.slice(0, 8) + '-' + h.slice(8, 12) + '-' + h.slice(12, 16) + '-' + h.slice(16, 20) + '-' + h.slice(20);
}

function Envio(ruta) {
  this.ruta = ruta;
  this.clave = nuevaClave();
}

Envio.prototype.enviar = async function (cuerpo) {
  let r;
  try {
    r = await fetch(this.ruta, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': this.clave },
      body: JSON.stringify(cuerpo),
    });
  } catch (e) {
    return { ok: false, estado: 0, datos: { detail: 'Sin conexión: no se guardó. Inténtalo de nuevo; no se duplicará.' } };
  }
  const datos = await r.json().catch(() => ({}));
  if (r.status === 401) irAEntrar();
  if (r.status < 500) this.clave = nuevaClave();
  return { ok: r.ok, estado: r.status, datos };
};

async function pedir(ruta) {
  let r;
  try {
    r = await fetch(ruta);
  } catch (e) {
    return { ok: false, estado: 0, datos: { detail: 'Sin conexión con el panel. Recarga la página.' } };
  }
  const datos = await r.json().catch(() => ({}));
  if (r.status === 401) irAEntrar();
  return { ok: r.ok, estado: r.status, datos };
}

// La sesión venció: a la entrada, que luego devuelve aquí.
function irAEntrar() {
  location.href = '/panel/entrar?destino=' + encodeURIComponent(location.pathname);
}

// Motivos que devuelve el Hub, en palabras del equipo. Uno desconocido no se muestra en crudo.
const MOTIVOS = {
  obligatoria_faltante: 'Falta la respuesta: es obligatoria.',
  fuera_de_escala: 'El valor está fuera de la escala.',
  demasiadas_opciones: 'Marcaste más opciones de las permitidas.',
  opcion_invalida: 'Esa opción no es válida para la pregunta.',
  etapa_no_disponible: 'Esa etapa no se puede llenar desde el panel.',
  reemplaza_a_no_vigente: 'La respuesta que intentas corregir ya no es la vigente. Recarga la página.',
  consentimiento_sin_aprobar: 'El texto del consentimiento aún no está aprobado por el dueño.',
  texto_largo: 'El texto es demasiado largo.',
  hito_no_aplica: 'Ese hito no aplica: el contrato no tiene producción de video.',
  sin_consentimiento: 'Sin consentimiento: no se puede enviar.',
  hito_ya_registrado: 'Ese hito ya estaba registrado en este contrato.',
  ya_recordada: 'Esta invitación ya tuvo su recordatorio.',
  cerrada: 'La invitación ya está cerrada (respondida o caducada): no admite recordatorio.',
  retenida: 'La invitación está en espera por la regla de 14 días: todavía no se puede recordar.',
};

function motivo(codigo) {
  return MOTIVOS[codigo] || 'Revisa este dato: no se pudo guardar así.';
}

function textoError(res) {
  const d = res.datos && res.datos.detail;
  const campos = res.datos && res.datos.campos;
  if (res.datos && Array.isArray(res.datos.errores) && res.datos.errores.length) {
    return res.datos.errores.map((e) => motivo(e.motivo)).join(' ');
  }
  if (res.estado === 400 && Array.isArray(campos) && campos.length) {
    return 'Revisa estos datos: ' + campos.map((c) => (typeof c === 'string' ? c : c.campo || '')).join(', ') + '.';
  }
  if (typeof d === 'string') return MOTIVOS[d] || d;
  const m = res.datos && res.datos.motivo;
  if (typeof m === 'string') return motivo(m);
  if (res.estado === 403) return 'No tienes permiso para esto.';
  if (res.estado === 404) return 'No se encontró: puede que el contrato no sea tuyo o ya no exista.';
  return 'No se pudo completar (error ' + res.estado + '). Inténtalo de nuevo.';
}

function fecha(iso) {
  const p = String(iso || '').slice(0, 10).split('-');
  return p.length === 3 ? p[2] + '/' + p[1] + '/' + p[0] : String(iso || '');
}
