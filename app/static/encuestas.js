'use strict';
/*
 * Formulario público de encuestas (spec 007, US2; contrato U1).
 * - Datos de la página: JSON en <script id="datos"> (lo arma el servidor al abrir el código).
 * - Una pregunta por pantalla en móvil (la hoja de estilos decide; aquí solo se marca la actual).
 * - Borrador en localStorage bajo `clave_borrador`, con try/catch: si el almacenamiento falla, la encuesta
 *   funciona igual sin borrador. Se borra al enviar.
 * - Turnstile se resuelve en la página y se valida en el servidor al enviar. Cada token sirve una vez.
 * - Todo dato se escribe con textContent.
 */
(function () {
  const $ = (id) => document.getElementById(id);
  const datos = JSON.parse($('datos').textContent);
  const enc = datos.encuesta || {};
  const TITULOS = { inicio: 'El arranque de tu campaña', ficha_ig: 'La ficha de Instagram de tu marca',
                    cierre: 'El cierre de tu campaña', led: 'Tu opinión sobre nuestras pantallas' };
  const MOTIVOS = {
    obligatoria_faltante: 'Falta tu respuesta.',
    fuera_de_escala: 'Elige un valor de la escala.',
    demasiadas_opciones: 'Marcaste más opciones de las permitidas.',
    opcion_invalida: 'Esa opción no es válida.',
    texto_largo: 'El texto es demasiado largo.',
  };
  const FALLOS = {
    0: 'No hay conexión. Tus respuestas siguen guardadas en este navegador: inténtalo de nuevo.',
    403: 'No pudimos verificar el envío. Inténtalo de nuevo.',
    413: 'Las respuestas son demasiado largas. Acorta los textos e inténtalo de nuevo.',
    429: 'Demasiados intentos desde tu conexión. Espera un minuto y vuelve a intentarlo.',
    503: 'El envío no está disponible en este momento. Tus respuestas siguen guardadas en este navegador: '
         + 'inténtalo más tarde.',
  };

  let token = '';
  let widget = null;
  let paso = 0;

  function el(tag, clase, texto) {
    const n = document.createElement(tag);
    if (clase) n.className = clase;
    if (texto !== undefined) n.textContent = String(texto);
    return n;
  }

  function aviso(texto, tipo) {
    $('estado').textContent = texto;
    $('estado').className = 'estado' + (tipo ? ' ' + tipo : '');
  }

  // --- Borrador local ------------------------------------------------------------------------------
  const clave = enc.clave_borrador ? String(enc.clave_borrador) : '';

  function leerBorrador() {
    if (!clave) return null;
    try {
      const b = JSON.parse(window.localStorage.getItem(clave) || 'null');
      return b && typeof b === 'object' ? b : null;
    } catch (e) {
      return null;
    }
  }

  const borrador = leerBorrador();
  const iniciadaEn = (borrador && borrador.iniciada_en) || new Date().toISOString();

  function guardarBorrador() {
    if (!clave) return;
    try {
      window.localStorage.setItem(clave, JSON.stringify({ iniciada_en: iniciadaEn, respuestas: preguntas.estado() }));
    } catch (e) { /* sin almacenamiento: se sigue sin borrador */ }
  }

  function borrarBorrador() {
    try {
      if (clave) window.localStorage.removeItem(clave);
    } catch (e) { /* nada que borrar */ }
  }

  // --- Preguntas y pasos ---------------------------------------------------------------------------
  const prellenado = Object.assign({}, enc.prellenado || {}, (borrador && borrador.respuestas) || {});
  const preguntas = Preguntas.crear($('preguntas'), enc.preguntas, prellenado,
                                    { alCambiar: () => { guardarBorrador(); mostrarPaso(false); } });
  preguntas.bloques.forEach((b) => { b.nodo.tabIndex = -1; });

  function mostrarPaso(enfocar) {
    const vis = preguntas.visibles();
    paso = Math.max(0, Math.min(paso, vis.length - 1));
    preguntas.bloques.forEach((b) => b.nodo.classList.toggle('actual', b === vis[paso]));
    $('progreso').textContent = vis.length ? 'Pregunta ' + (paso + 1) + ' de ' + vis.length : '';
    $('anterior').disabled = paso === 0;
    $('encuesta').classList.toggle('al-final', paso >= vis.length - 1);
    if (enfocar && vis[paso]) vis[paso].nodo.focus();
  }

  function irA(bloque) {
    const i = preguntas.visibles().indexOf(bloque);
    if (i >= 0) paso = i;
    mostrarPaso(false);
    if (bloque) bloque.nodo.focus();
  }

  $('anterior').addEventListener('click', () => { paso -= 1; mostrarPaso(true); });
  $('siguiente').addEventListener('click', () => {
    const actual = preguntas.visibles()[paso];
    const falta = actual && preguntas.faltantes().some((f) => f.pregunta === actual.p.codigo);
    if (falta) {
      actual.nodo.classList.add('invalida');
      aviso('Esta pregunta es obligatoria.', 'error');
      actual.nodo.focus();
      return;
    }
    aviso('');
    paso += 1;
    mostrarPaso(true);
  });

  function mostrarErrores(lista) {
    const ul = $('errores');
    ul.replaceChildren();
    for (const e of lista) {
      const b = preguntas.buscar(e.pregunta);
      if (b) b.nodo.classList.add('invalida');
      ul.appendChild(el('li', '', (b ? b.p.texto + ': ' : '') + (MOTIVOS[e.motivo] || 'Revisa esta respuesta.')));
    }
    ul.hidden = !lista.length;
    if (lista.length) irA(preguntas.buscar(lista[0].pregunta));
  }

  // --- Turnstile -------------------------------------------------------------------------------------
  function reiniciarVerificacion() {
    token = '';
    try {
      if (window.turnstile && widget !== null) window.turnstile.reset(widget);
    } catch (e) { /* el widget se recarga solo */ }
  }

  if (datos.sitio_turnstile) {
    window.alCargarTurnstile = function () {
      widget = window.turnstile.render('#turnstile', {
        sitekey: datos.sitio_turnstile, language: 'es',
        callback: (t) => { token = t; },
        'expired-callback': () => { token = ''; },
        'error-callback': () => { token = ''; },
      });
    };
    const s = document.createElement('script');
    s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=alCargarTurnstile';
    s.async = true;
    document.head.appendChild(s);
  } else {
    $('turnstile').appendChild(el('p', 'estado error', 'El envío no está disponible por ahora. Tus respuestas se '
                                                      + 'guardan en este navegador.'));
  }

  // --- Enviar -----------------------------------------------------------------------------------------
  function terminar(texto, tipo) {
    borrarBorrador();
    $('encuesta').hidden = true;
    $('errores').hidden = true;
    aviso(texto, tipo);
    $('estado').focus();
  }

  $('encuesta').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const faltan = preguntas.faltantes();
    mostrarErrores(faltan);
    if (faltan.length) { aviso('Faltan respuestas obligatorias.', 'error'); return; }
    if (!token) { aviso('Un momento: estamos verificando el envío. Vuelve a pulsar «Enviar» en unos segundos.'); return; }
    $('enviar').disabled = true;
    aviso('Enviando…');
    let estado = 0;
    let respuesta = {};
    try {
      const r = await fetch(location.pathname, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items: preguntas.items(), iniciada_en: iniciadaEn, turnstile: token }),
      });
      estado = r.status;
      respuesta = await r.json().catch(() => ({}));
    } catch (e) { /* sin red: estado 0 */ }
    $('enviar').disabled = false;
    if (estado === 201) {
      borrarBorrador();
      $('encuesta').hidden = true;
      $('errores').hidden = true;
      aviso('');
      $('gracias').hidden = false;
      $('gracias').focus();
      return;
    }
    reiniciarVerificacion();
    if (estado === 409) return terminar('Esta encuesta ya fue respondida. ¡Gracias!', 'ok');
    if (estado === 410) return terminar('Esta encuesta caducó. Si quieres darnos tu opinión, pídele un enlace nuevo a '
                                        + 'tu asesor de Centauro ADS.', 'error');
    if (estado === 422 && Array.isArray(respuesta.errores)) {
      mostrarErrores(respuesta.errores);
      aviso('Revisa las respuestas marcadas.', 'error');
      return;
    }
    aviso(FALLOS[estado] || 'No se pudo enviar. Inténtalo de nuevo en unos minutos.', 'error');
    $('estado').focus();
  });

  // --- Arranque ---------------------------------------------------------------------------------------
  const etapa = String(enc.etapa || '');
  $('titulo').textContent = etapa.startsWith('entrega') ? '¿Cómo va tu campaña?' : (TITULOS[etapa] || $('titulo').textContent);
  document.title = $('titulo').textContent + ' · Centauro ADS';
  const servicios = (enc.contexto && enc.contexto.servicios) || [];
  if (servicios.length) $('contexto').textContent = 'Sobre: ' + servicios.join(', ') + '. Te toma un par de minutos.';
  $('anonima').hidden = enc.modo !== 'anonima';
  $('baja').href = '/e/' + encodeURIComponent(datos.codigo) + '/baja';
  if (borrador) aviso('Retomamos tus respuestas guardadas en este navegador.');
  mostrarPaso(false);
})();
