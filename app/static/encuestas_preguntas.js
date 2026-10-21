'use strict';
/*
 * Preguntas de encuesta (spec 007): las arma a partir del JSON del Hub, aplica las condiciones, prellena y junta
 * las respuestas en la forma de los ítems de E1/E2. La usan el panel (llenar.html) y el formulario público
 * (formulario.html), sin depender de ninguno de los dos.
 * - Cada opción es un radio o una casilla nativos con aspecto de botón: teclado y lector de pantalla incluidos.
 * - Escalas con TODAS sus etiquetas; «No aplica / No sé» aparte; «Otro (¿cuál?)» con texto de hasta 200.
 * - Todo dato se escribe con textContent.
 */
window.Preguntas = (function () {
  function el(tag, clase, texto) {
    const n = document.createElement(tag);
    if (clase) n.className = clase;
    if (texto !== undefined && texto !== null) n.textContent = String(texto);
    return n;
  }

  function opcion(nombre, tipo, valor, contenido, numero) {
    const l = el('label', 'opcion');
    const i = el('input');
    i.type = tipo;
    i.name = nombre;
    i.value = valor;
    const s = el('span');
    if (numero !== undefined) s.appendChild(el('b', '', numero));
    s.appendChild(el('span', '', contenido));
    l.append(i, s);
    return { l, i };
  }

  // «Otro (¿cuál?)»: la opción con abre_texto pide un texto corto, que viaja en `texto` del mismo ítem.
  function campoOtro(opcionInput, nombre, caja) {
    const c = el('div', 'campo');
    const t = el('input');
    t.id = nombre + '-cual';
    t.maxLength = 200;
    // Enter en un campo de una línea enviaría el formulario entero, aunque falten pantallas.
    t.addEventListener('keydown', (e) => { if (e.key === 'Enter') e.preventDefault(); });
    const l = el('label', '', '¿Cuál?');
    l.htmlFor = t.id;
    c.append(l, t);
    c.hidden = true;
    caja.appendChild(c);
    return { i: opcionInput, t, c };
  }

  function mostrarOtro(b) {
    if (b.otro) b.otro.c.hidden = !b.otro.i.checked;
  }

  function limitar(b) {
    if (b.p.tipo !== 'varias' || !b.p.maximo_elecciones) return;
    const marcadas = b.entradas.filter((i) => i.checked).length;
    for (const i of b.entradas) i.disabled = !i.checked && marcadas >= b.p.maximo_elecciones;
  }

  function esTexto(b) {
    return b.entradas[0] && b.entradas[0].tagName === 'TEXTAREA';
  }

  function bloque(p, mostrarCodigo) {
    const f = el('fieldset', 'pregunta');
    const leyenda = el('legend', '', p.texto);
    const nota = (mostrarCodigo ? p.codigo : '') + (p.obligatoria ? (mostrarCodigo ? ' · ' : '') + 'obligatoria' : '');
    if (nota) leyenda.appendChild(el('span', 'codigo', nota));
    f.appendChild(leyenda);
    const nombre = 'p' + p.pregunta_version_id;
    const b = { p, nodo: f, entradas: [], na: null, otro: null };
    if (p.tipo === 'texto' || (!p.escala && !(p.opciones || []).length)) {
      const t = el('textarea');
      t.maxLength = 2000;
      t.name = nombre;
      t.setAttribute('aria-label', p.texto);
      f.appendChild(t);
      b.entradas.push(t);
    } else if (p.tipo === 'escala' && p.escala) {
      const caja = el('div', 'opciones');
      const etiquetas = p.escala.etiquetas || [];
      for (let k = 0; k < p.escala.puntos; k++) {
        const valor = p.escala.valor_minimo + k;
        const o = opcion(nombre, 'radio', String(valor), etiquetas[k] || '', valor);
        caja.appendChild(o.l);
        b.entradas.push(o.i);
      }
      f.appendChild(caja);
      if (p.escala.admite_no_aplica) {
        const aparte = el('div', 'opciones aparte');
        const o = opcion(nombre, 'radio', 'na', 'No aplica / No sé');
        aparte.appendChild(o.l);
        f.appendChild(aparte);
        b.na = o.i;
      }
    } else {
      const varias = p.tipo === 'varias';
      if (varias && p.maximo_elecciones) f.appendChild(el('p', 'ayuda', 'Elige hasta ' + p.maximo_elecciones + '.'));
      const caja = el('div', 'opciones lista');
      for (const op of p.opciones) {
        const o = opcion(nombre, varias ? 'checkbox' : 'radio', op.codigo, op.texto);
        caja.appendChild(o.l);
        b.entradas.push(o.i);
        if (op.abre_texto && !b.otro) b.otro = campoOtro(o.i, nombre, caja);
      }
      f.appendChild(caja);
    }
    return b;
  }

  function respuesta(b) {
    if (b.na && b.na.checked) return { no_aplica: true };
    if (esTexto(b)) {
      const t = b.entradas[0].value.trim();
      return t ? { texto: t } : null;
    }
    const marcadas = b.entradas.filter((i) => i.checked).map((i) => i.value);
    if (!marcadas.length) return null;
    if (b.p.tipo === 'escala') return { valor: Number(marcadas[0]) };
    const cual = b.otro && b.otro.i.checked ? b.otro.t.value.trim() : '';
    return cual ? { opciones: marcadas, texto: cual } : { opciones: marcadas };
  }

  // Las condiciones se evalúan en orden: una pregunta oculta no cuenta como respondida para las que siguen.
  // Las de servicio ya las resolvió el Hub al armar la encuesta (solo vienen las del contrato).
  function cumple(condicion, valores) {
    if (!condicion || !condicion.respuesta) return true;
    const r = condicion.respuesta;
    const v = valores[r.codigo];
    if (!v || v.no_aplica) return false;
    if (r.en) return (v.opciones || []).some((x) => r.en.includes(x));
    if (r.entre) return typeof v.valor === 'number' && v.valor >= r.entre[0] && v.valor <= r.entre[1];
    return true;
  }

  function prellenar(b, previo) {
    if (!previo) return;
    if (previo.no_aplica && b.na) b.na.checked = true;
    else if (previo.texto !== undefined && esTexto(b)) b.entradas[0].value = previo.texto;
    else if (previo.valor !== undefined && previo.valor !== null) {
      for (const i of b.entradas) i.checked = i.value === String(previo.valor);
    } else if (previo.opciones) {
      for (const i of b.entradas) i.checked = previo.opciones.includes(i.value);
      if (b.otro && previo.texto) b.otro.t.value = previo.texto;
    }
    limitar(b);
    mostrarOtro(b);
  }

  /* contenedor: donde van los fieldset; ajustes: { mostrarCodigo, alCambiar } */
  function crear(contenedor, preguntas, prellenado, ajustes) {
    const a = ajustes || {};
    const bloques = [];

    function actualizar() {
      const valores = {};
      for (const b of bloques) {
        const visible = cumple(b.p.condicion, valores);
        b.nodo.hidden = !visible;
        if (visible) valores[b.p.codigo] = respuesta(b);
      }
    }

    for (const p of preguntas || []) {
      const b = bloque(p, a.mostrarCodigo);
      b.nodo.addEventListener('change', () => { limitar(b); mostrarOtro(b); actualizar(); if (a.alCambiar) a.alCambiar(); });
      b.nodo.addEventListener('input', () => { b.nodo.classList.remove('invalida'); if (a.alCambiar) a.alCambiar(); });
      bloques.push(b);
      contenedor.appendChild(b.nodo);
      prellenar(b, (prellenado || {})[p.pregunta_version_id]);
    }
    actualizar();

    const visibles = () => bloques.filter((b) => !b.nodo.hidden);
    return {
      bloques,
      visibles,
      // Ítems de las preguntas visibles con respuesta (las ocultas por condición no viajan).
      items: () => visibles().map((b) => [b, respuesta(b)]).filter(([, r]) => r)
        .map(([b, r]) => ({ pregunta_version_id: b.p.pregunta_version_id, ...r })),
      faltantes: () => visibles().filter((b) => b.p.obligatoria && !respuesta(b))
        .map((b) => ({ pregunta: b.p.codigo, motivo: 'obligatoria_faltante' })),
      // Para el borrador local: {pregunta_version_id: respuesta}, en la misma forma que `prellenado`.
      estado: () => Object.fromEntries(bloques.map((b) => [b.p.pregunta_version_id, respuesta(b)]).filter(([, r]) => r)),
      buscar: (pregunta) => bloques.find((b) => b.p.codigo === pregunta || String(b.p.pregunta_version_id) === String(pregunta)),
    };
  }

  return { crear, cumple };
})();
