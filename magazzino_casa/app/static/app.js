'use strict';

/* ================= utilità ================= */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = (n) => (Math.round((Number(n) || 0) * 1000) / 1000).toLocaleString('it-IT');
const euro = (n, dec = 2) => (n == null ? '' : '€ ' + Number(n).toLocaleString('it-IT', { minimumFractionDigits: dec, maximumFractionDigits: dec }));
const oggiISO = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
const dataIt = (s, anno = false) => (s ? new Date(s.length <= 10 ? s + 'T00:00:00' : s).toLocaleDateString('it-IT', { day: 'numeric', month: 'short', ...(anno ? { year: '2-digit' } : {}) }) : '');
const giorniA = (s) => Math.round((new Date(s + 'T00:00:00') - new Date(oggiISO() + 'T00:00:00')) / 86400000);
const quandoScade = (s) => { const g = giorniA(s); return g < 0 ? `scaduto da ${-g} gg` : g === 0 ? 'scade oggi' : g === 1 ? 'scade domani' : `scade tra ${g} gg`; };
const ICONA = { cerca: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
  indietro: '<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg>',
  ingranaggio: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
  modifica: '<svg viewBox="0 0 24 24"><path d="M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4"/></svg>' };

async function api(percorso, { metodo = 'GET', dati } = {}) {
  const r = await fetch('api/' + percorso, {
    method: metodo,
    headers: dati ? { 'Content-Type': 'application/json' } : {},
    body: dati ? JSON.stringify(dati) : undefined,
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.errore || `Errore ${r.status}`);
  return j;
}

let toastTimer;
function toast(msg, errore = false) {
  const t = $('#toast');
  t.textContent = msg;
  t.className = 'toast' + (errore ? ' errore' : '');
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), errore ? 4500 : 2400);
}
const errore = (e) => toast(e.message || String(e), true);
const vibra = () => navigator.vibrate && navigator.vibrate(20);

function caricaScript(src) {
  return new Promise((ok, ko) => {
    const s = document.createElement('script');
    s.src = src; s.onload = ok; s.onerror = () => ko(new Error('Impossibile caricare ' + src));
    document.head.appendChild(s);
  });
}

function thumb(p, cls = 'thumb') {
  const icona = p?.magazzino_icona || '📦';
  const bg = p?.magazzino_colore ? `style="background:color-mix(in srgb, ${p.magazzino_colore} 22%, transparent)"` : '';
  return p?.foto ? `<img class="${cls}" src="${esc(p.foto)}" alt="" loading="lazy" onerror="this.outerHTML='<div class=&quot;${cls}&quot;>${icona}</div>'">`
    : `<div class="${cls}" ${bg}>${icona}</div>`;
}

/* ================= stato ================= */
const S = { vista: 'home', magId: null, stato: null, prodotti: [], filtroMag: 'tutti', testo: '', modoScan: 'carico' };
const magById = (id) => S.stato.magazzini.find((m) => m.id === id);

/* ================= foglio (bottom sheet) ================= */
const foglio = {
  apri(html, onChiudi) {
    $('#foglio-contenuto').innerHTML = html;
    $('#foglio').hidden = false;
    $('.foglio-corpo').scrollTop = 0;
    document.body.style.overflow = 'hidden';
    this.onChiudi = onChiudi;
  },
  chiudi() {
    if ($('#foglio').hidden) return;
    $('#foglio').hidden = true;
    document.body.style.overflow = '';
    const cb = this.onChiudi; this.onChiudi = null;
    if (cb) cb();
  },
  get el() { return $('#foglio-contenuto'); },
};
document.addEventListener('click', (e) => { if (e.target.matches('[data-chiudi]')) foglio.chiudi(); });

/* ================= intestazione e navigazione ================= */
function intestazione({ titolo, sopra = '', indietro = false, azione = '' }) {
  $('#top').innerHTML = `
    ${indietro ? `<button class="icon-btn" id="btn-indietro" aria-label="Indietro">${ICONA.indietro}</button>` : ''}
    <div class="titoli">${sopra ? `<div class="sopra">${esc(sopra)}</div>` : ''}<h1>${titolo}</h1></div>${azione}`;
  if (indietro) $('#btn-indietro').addEventListener('click', () => vai('home'));
}

function vai(vista, opz = {}) {
  if (S.vista === 'scansiona' && vista !== 'scansiona') Scanner.ferma();
  S.vista = vista;
  if (opz.magId) S.magId = opz.magId;
  $$('.tabbar button').forEach((b) => b.classList.toggle('attivo', b.dataset.vista === vista || (vista === 'magazzino' && b.dataset.vista === 'home')));
  window.scrollTo(0, 0);
  ({ home: vistaHome, magazzino: vistaMagazzino, scansiona: vistaScansiona, spesa: vistaSpesa,
    promemoria: vistaPromemoria, conti: vistaConti, impostazioni: vistaImpostazioni })[vista]();
}
$$('.tabbar button').forEach((b) => b.addEventListener('click', () => vai(b.dataset.vista)));

async function caricaStato() { S.stato = await api('stato'); }
async function caricaProdotti() { S.prodotti = await api('prodotti'); }

/* ================= HOME ================= */
function saluto() {
  const h = new Date().getHours();
  return h < 6 ? 'Buonanotte' : h < 13 ? 'Buongiorno' : h < 18 ? 'Buon pomeriggio' : 'Buonasera';
}

async function vistaHome() {
  intestazione({ titolo: `${saluto()} 🌿`, sopra: new Date().toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long' }).replace(/^./, (c) => c.toUpperCase()),
    azione: `<button class="icon-btn" id="btn-imp" aria-label="Impostazioni">${ICONA.ingranaggio}</button>` });
  $('#btn-imp').addEventListener('click', () => vai('impostazioni'));
  let h;
  try { [h] = await Promise.all([api('home'), caricaProdotti()]); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  aggiornaBadgeProm(h.promemoria.length);

  const carte = [];
  if (h.scad.length) carte.push({ c: 'var(--terracotta)', tipo: 'In scadenza', titolo: `${h.scad.length} da consumare presto`,
    righe: h.scad.slice(0, 4).map((l) => [`${l.magazzino_icona || ''} ${l.nome}`, l.testo]) });
  if (h.promemoria.length) carte.push({ c: 'var(--cielo)', tipo: 'Promemoria', titolo: 'Da fare oggi',
    righe: h.promemoria.slice(0, 4).map((r) => [`${r.icona} ${r.nome}`, r.giorni < 0 ? `${-r.giorni} gg di ritardo` : 'oggi']), vista: 'promemoria' });
  if (h.sotto.length) carte.push({ c: 'var(--miele)', tipo: 'Da comprare', titolo: `${h.sotto.length} sotto scorta`,
    righe: h.sotto.slice(0, 4).map((p) => [`${p.magazzino_icona || ''} ${p.nome}`, `${fmt(p.giacenza)} ${p.unita}`]), spesa: h.sotto.map((p) => p.id) });
  if (h.esaur.length) carte.push({ c: 'var(--miele)', tipo: 'Sta per finire', titolo: 'Meglio ordinare',
    righe: h.esaur.slice(0, 4).map((p) => [`${p.magazzino_icona || ''} ${p.nome}`, `~${p.giorni_rimasti} gg`]) });
  if (h.offerte.length || h.buoni_prezzi.length) carte.push({ c: 'var(--salvia)', tipo: 'Buoni prezzi', titolo: 'Occasioni su Amazon',
    righe: [...h.offerte.map((o) => [o.prodotto || o.titolo, euro(o.prezzo)]), ...h.buoni_prezzi.filter((p) => !h.offerte.some((o) => o.prodotto_id === p.id)).map((p) => [p.nome, euro(p.ultimo_prezzo)])].slice(0, 4) });

  const ricHtml = h.ricette?.ricette?.length
    ? `<h3>Stasera: ${esc(h.ricette.ricette[0].titolo)}</h3><p>e altre ${h.ricette.ricette.length - 1} idee con quello che sta per scadere</p>`
    : h.scad.some((l) => l.deperibile)
      ? `<h3>Cosa cucino stasera?</h3><p>Idee per usare ${esc(h.scad.filter((l) => l.deperibile).slice(0, 2).map((l) => l.nome).join(' e '))} prima che scada</p>`
      : '<h3>Cosa cucino stasera?</h3><p>Idee con quello che hai in frigo e in dispensa</p>';

  $('#main').innerHTML = `<div class="dentro">
    <div class="cerca">${ICONA.cerca}<input id="cerca" type="search" placeholder="Cerca in tutta la casa…" value="${esc(S.testo)}"></div>
    <div id="risultati"></div>
    <div id="corpo-home">
      <div class="sezione"><h2>Oggi</h2></div>
      <div class="oggi">${carte.length ? carte.map((c, i) => `
        <div class="card" style="--c:${c.c}" data-carta="${i}">
          <div class="tipo">${c.tipo}</div><h3>${esc(c.titolo)}</h3>
          <ul>${c.righe.map(([a, b]) => `<li><span>${esc(a)}</span><span>${esc(b)}</span></li>`).join('')}</ul>
          ${c.spesa ? '<div class="azioni"><button class="btn piccolo primario" data-tutti-spesa>🛒 Tutti in spesa</button></div>' : ''}
        </div>`).join('') : `<div class="card tutto-ok" style="--c:var(--salvia)"><div class="tipo">Tutto in ordine</div><h3>Niente da fare oggi ✨</h3><ul><li><span>Nessuna scadenza, scorte a posto.</span></li></ul></div>`}
      </div>
      <button class="cucina" id="btn-ricette"><span class="emoji">🍳</span><div>${ricHtml}</div><span class="freccia">›</span></button>
      <div class="sezione"><h2>I tuoi magazzini</h2><span class="nota">${h.totale_prodotti} prodotti</span></div>
      <div class="tessere">${h.magazzini.map((m) => `
        <button class="tessera" style="--c:${m.colore}" data-mag="${m.id}">
          <div class="ico">${m.icona}</div>
          <div><h3>${esc(m.nome)}</h3><div class="num">${m.prodotti ? `${m.prodotti} prodotti` : 'vuoto'}</div></div>
          <div class="pallini">${m.scadenze ? `<span class="chip rosso">⏰ ${m.scadenze}</span>` : ''}${m.sotto ? `<span class="chip miele">↓ ${m.sotto}</span>` : ''}</div>
        </button>`).join('')}
        <button class="tessera aggiungi" id="btn-nuovo-mag"><div style="font-size:26px">＋</div><div>Nuovo magazzino</div></button>
      </div>
      <div class="sezione"><h2>Questo mese</h2><button class="link" data-vai="conti">Dettagli ›</button></div>
      <div class="mini-stat">
        <div class="card"><div class="val">${euro(h.spesa_mese, 0)}</div><div class="lab">spesi in casa</div></div>
        <div class="card"><div class="val">${h.prossimi_promemoria.length + h.promemoria.length}</div><div class="lab">promemoria in 7 giorni</div></div>
      </div>
    </div></div>`;

  const corpo = $('#corpo-home');
  $('#cerca').addEventListener('input', (e) => { S.testo = e.target.value; disegnaRicerca(); });
  disegnaRicerca();
  $$('[data-mag]', corpo).forEach((b) => b.addEventListener('click', () => { S.filtroMag = 'tutti'; vai('magazzino', { magId: Number(b.dataset.mag) }); }));
  $('#btn-nuovo-mag').addEventListener('click', () => formMagazzino(null));
  $('#btn-ricette').addEventListener('click', apriRicette);
  $$('[data-vai]', corpo).forEach((b) => b.addEventListener('click', () => vai(b.dataset.vai)));
  $$('[data-carta]', corpo).forEach((el) => {
    const c = carte[Number(el.dataset.carta)];
    if (c.vista) el.addEventListener('click', () => vai(c.vista));
  });
  const tutti = $('[data-tutti-spesa]', corpo);
  if (tutti) tutti.addEventListener('click', async (e) => {
    e.stopPropagation();
    let n = 0;
    for (const p of h.sotto) { try { if ((await api(`prodotti/${p.id}/spesa`, { metodo: 'POST' })).aggiunto) n++; } catch (err) { errore(err); } }
    toast(n ? `${n} prodotti aggiunti alla spesa` : 'Erano già tutti in lista');
  });
}

function disegnaRicerca() {
  const el = $('#risultati'); const corpo = $('#corpo-home');
  if (!el) return;
  const t = S.testo.trim().toLowerCase();
  corpo.hidden = !!t;
  if (!t) { el.innerHTML = ''; return; }
  const trovati = S.prodotti.filter((p) => [p.nome, p.marca, p.barcode, p.nome_lista, p.magazzino].some((v) => (v || '').toLowerCase().includes(t)));
  el.innerHTML = `<div class="lista" style="margin-top:14px">${trovati.length ? trovati.map(rigaProdotto).join('')
    : `<div class="vuoto">Nessun prodotto trovato.<br><button class="btn piccolo primario" style="margin-top:12px" id="crea-da-ricerca">＋ Crea «${esc(S.testo.trim())}»</button></div>`}</div>`;
  const crea = $('#crea-da-ricerca');
  if (crea) crea.addEventListener('click', () => apriFormProdotto(null, { nome: S.testo.trim() }));
}

/* ================= MAGAZZINO ================= */
function percentuale(p) {
  const rif = Math.max(p.scorta_min * 3, p.scorta_min + 1, 1);
  return Math.max(4, Math.min(100, (p.giacenza / rif) * 100));
}

function rigaProdotto(p) {
  const chips = [];
  if (p.sotto_scorta) chips.push('<span class="chip miele">Da comprare</span>');
  if (p.prossima_scadenza) {
    const g = giorniA(p.prossima_scadenza);
    if (g < 0) chips.push(`<span class="chip rosso">Scaduto</span>`);
    else if (g <= (S.stato?.giorni_preavviso ?? 3)) chips.push(`<span class="chip rosso">${quandoScade(p.prossima_scadenza)}</span>`);
  }
  if (p.giorni_rimasti != null && !p.sotto_scorta && p.giorni_rimasti <= (S.stato?.giorni_anticipo ?? 5)) chips.push(`<span class="chip miele">⏳ ~${p.giorni_rimasti} gg</span>`);
  if (p.buon_prezzo) chips.push('<span class="chip salvia">€ buon prezzo</span>');
  const livello = p.sotto_scorta ? 'bassa' : p.scorta_min && p.giacenza <= p.scorta_min * 2 ? 'media' : '';
  const sotto = [S.vista === 'magazzino' ? null : p.magazzino, p.marca, p.giorni_rimasti != null ? `dura ~${p.giorni_rimasti} gg` : null].filter(Boolean).join(' · ');
  return `<div class="card prodotto" data-id="${p.id}">
    ${thumb(p)}
    <div class="info">
      <div class="nome">${esc(p.nome)}</div>
      ${sotto ? `<div class="sotto">${esc(sotto)}</div>` : ''}
      ${chips.length ? `<div class="chips">${chips.join('')}</div>` : p.scorta_min ? `<div class="barra ${livello}"><i style="width:${percentuale(p)}%"></i></div>` : ''}
    </div>
    <div class="contatore">
      <button class="tondo" data-meno="${p.id}" aria-label="Togli uno">−</button>
      <div class="q">${fmt(p.giacenza)}<small>${esc(p.unita)}</small></div>
      <button class="tondo" data-piu="${p.id}" aria-label="Aggiungi uno">+</button>
    </div>
  </div>`;
}

async function vistaMagazzino() {
  const m = magById(S.magId);
  if (!m) return vai('home');
  intestazione({ titolo: `${esc(m.nome)}`, indietro: true,
    azione: `<button class="icon-btn" id="btn-mod-mag" aria-label="Modifica magazzino">${ICONA.modifica}</button>` });
  $('#btn-mod-mag').addEventListener('click', () => formMagazzino(m));
  await caricaProdotti();
  const prodotti = S.prodotti.filter((p) => p.magazzino_id === m.id);
  const nScad = prodotti.filter((p) => p.prossima_scadenza && giorniA(p.prossima_scadenza) <= S.stato.giorni_preavviso).length;
  const nSotto = prodotti.filter((p) => p.sotto_scorta).length;
  $('#main').innerHTML = `<div class="dentro">
    <div class="testata-mag" style="--c:${m.colore}"><div class="ico">${m.icona}</div>
      <div><div class="dati">${prodotti.length} prodotti${nScad ? ` · ${nScad} in scadenza` : ''}${nSotto ? ` · ${nSotto} da comprare` : ''}</div></div></div>
    <div class="cerca">${ICONA.cerca}<input id="cerca-mag" type="search" placeholder="Cerca in ${esc(m.nome)}…"></div>
    <div class="filtri" id="filtri">
      ${[['tutti', 'Tutti'], ['comprare', 'Da comprare'], ['scadenza', 'In scadenza'], ['finiti', 'Finiti']].map(([k, t]) =>
        `<button data-f="${k}" class="${S.filtroMag === k ? 'attivo' : ''}">${t}</button>`).join('')}
    </div>
    <div class="lista" id="lista-mag"></div>
    <button class="fab" id="btn-nuovo">＋ Prodotto</button></div>`;
  const disegna = () => {
    const t = ($('#cerca-mag')?.value || '').trim().toLowerCase();
    const lista = prodotti.filter((p) => (!t || [p.nome, p.marca, p.nome_lista].some((v) => (v || '').toLowerCase().includes(t)))
      && ({ tutti: true, comprare: p.sotto_scorta || (p.giorni_rimasti != null && p.giorni_rimasti <= S.stato.giorni_anticipo),
        scadenza: p.prossima_scadenza && giorniA(p.prossima_scadenza) <= S.stato.giorni_preavviso, finiti: p.giacenza <= 0 })[S.filtroMag]);
    lista.sort((a, b) => (b.sotto_scorta - a.sotto_scorta) || ((a.prossima_scadenza || '9') < (b.prossima_scadenza || '9') ? -1 : 1));
    $('#lista-mag').innerHTML = prodotti.length
      ? (lista.length ? lista.map(rigaProdotto).join('') : '<div class="vuoto">Nessun prodotto con questo filtro.</div>')
      : `<div class="vuoto"><div class="grande">${m.icona}</div><p>${esc(m.nome)} è vuoto.</p><p>Tocca <b>📷</b> in basso per scansionare i prodotti, oppure <b>＋ Prodotto</b>.</p></div>`;
  };
  disegna();
  $('#cerca-mag').addEventListener('input', disegna);
  $('#filtri').addEventListener('click', (e) => { const b = e.target.closest('[data-f]'); if (!b) return; S.filtroMag = b.dataset.f; $$('#filtri button').forEach((x) => x.classList.toggle('attivo', x === b)); disegna(); });
  $('#btn-nuovo').addEventListener('click', () => apriFormProdotto(null, { magazzino_id: m.id }));
}

function ridisegnaVista() {
  if (S.vista === 'magazzino') vistaMagazzino();
  else if (S.vista === 'home') vistaHome();
}

document.addEventListener('click', async (e) => {
  const piu = e.target.closest('[data-piu]'); const meno = e.target.closest('[data-meno]');
  if (piu || meno) {
    e.stopPropagation(); vibra();
    const id = (piu || meno).dataset[piu ? 'piu' : 'meno'];
    const card = (piu || meno).closest('.prodotto');
    try {
      const p = await api(`prodotti/${id}/movimento`, { metodo: 'POST', dati: { tipo: piu ? 'carico' : 'scarico', quantita: 1 } });
      const i = S.prodotti.findIndex((x) => x.id === p.id);
      if (i >= 0) S.prodotti[i] = p;
      if (card) card.outerHTML = rigaProdotto(p);
    } catch (err) { errore(err); }
    return;
  }
  const card = e.target.closest('.prodotto[data-id]');
  if (card && !$('#foglio').contains(card)) apriDettaglio(card.dataset.id);
});

/* ================= dettaglio prodotto ================= */
async function apriDettaglio(id) {
  try { mostraDettaglio(await api(`prodotti/${id}`)); } catch (e) { errore(e); }
}

function graficoPrezzi(prezzi) {
  if (prezzi.length < 2) return '';
  const W = 320, H = 110, P = 14;
  const vals = prezzi.map((x) => x.prezzo);
  const min = Math.min(...vals), max = Math.max(...vals), span = max - min || 1;
  const t0 = new Date(prezzi[0].data).getTime(), t1 = new Date(prezzi[prezzi.length - 1].data).getTime(), ts = t1 - t0 || 1;
  const pt = prezzi.map((x) => [P + ((new Date(x.data).getTime() - t0) / ts) * (W - 2 * P), P + (1 - (x.prezzo - min) / span) * (H - 2 * P - 10)]);
  const linea = pt.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
  const area = `${linea} L${pt[pt.length - 1][0].toFixed(1)},${H - 8} L${pt[0][0].toFixed(1)},${H - 8} Z`;
  const iMin = vals.indexOf(min);
  return `<svg class="grafico-prezzi" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <defs><linearGradient id="gp" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--salvia)" stop-opacity=".35"/><stop offset="1" stop-color="var(--salvia)" stop-opacity="0"/></linearGradient></defs>
    <path d="${area}" fill="url(#gp)"/><path d="${linea}" fill="none" stroke="var(--salvia-scura)" stroke-width="2.2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
    ${pt.map((p, i) => `<circle cx="${p[0]}" cy="${p[1]}" r="${i === iMin ? 4.5 : 2.6}" fill="${i === iMin ? 'var(--terracotta)' : 'var(--salvia-scura)'}"/>`).join('')}
  </svg><div class="nota" style="display:flex;justify-content:space-between;margin-top:0"><span>${dataIt(prezzi[0].data, true)}</span><span>minimo ${euro(min)}</span><span>${dataIt(prezzi[prezzi.length - 1].data, true)}</span></div>`;
}

function mostraDettaglio(p) {
  const st = S.stato;
  const lotti = p.lotti.length ? `<div class="card" style="padding:6px 14px"><table class="tabella">${p.lotti.map((l) => `<tr>
      <td><b>${fmt(l.quantita)}</b> ${esc(p.unita)}</td>
      <td>${l.scadenza ? `${giorniA(l.scadenza) <= st.giorni_preavviso ? `<span class="chip rosso">${quandoScade(l.scadenza)}</span>` : `<span class="nota">scade ${dataIt(l.scadenza, true)}</span>`}` : '<span class="nota">senza scadenza</span>'}</td>
      <td><button class="btn piccolo rosso" data-butta="${l.id}">Butta</button></td></tr>`).join('')}</table></div>` : '<p class="nota">Nessuna confezione in casa.</p>';
  const linkAmazon = p.link_amazon || (p.asin ? `https://www.${st.dominio_amazon}/dp/${p.asin}` : null);
  const linkKeepa = p.asin ? `https://keepa.com/#!product/${st.keepa_dominio}-${p.asin}` : null;
  const prezziUlt = [...p.prezzi].reverse().slice(0, 6);

  foglio.apri(`
    <div class="testa">${thumb(p)}<div style="min-width:0">
      <h2>${esc(p.nome)}</h2>
      <div class="nota" style="margin:2px 0">${esc([p.marca, `${p.magazzino_icona || ''} ${p.magazzino || 'Senza magazzino'}`].filter(Boolean).join(' · '))}</div>
    </div></div>
    <div class="giacenza">
      <button class="tondo" data-mov="scarico" aria-label="Togli uno">−</button>
      <div class="q">${fmt(p.giacenza)}<small>${esc(p.unita)} in casa</small></div>
      <button class="tondo" data-mov="carico" aria-label="Aggiungi uno">+</button>
    </div>
    <div class="info-box">
      <div><b>${p.scorta_min ? fmt(p.scorta_min) : '—'}</b><span>scorta minima</span></div>
      <div><b>${p.giorni_rimasti != null ? `${p.giorni_rimasti} giorni` : '—'}</b><span>${p.consumo_giorno ? `${fmt(Math.round(p.consumo_giorno * 7 * 10) / 10)} ${esc(p.unita)}/sett.` : 'durata stimata'}</span></div>
      <div><b>${p.ultimo_prezzo ? euro(p.ultimo_prezzo) : '—'}</b><span>${p.buon_prezzo ? '✓ buon prezzo' : 'ultimo prezzo'}</span></div>
    </div>
    ${p.consumo_giorno == null && p.giacenza > 0 ? '<p class="nota" style="text-align:center">La durata si calcola da sola dopo qualche giorno d\'uso.</p>' : ''}
    <div class="azioni">
      <button class="btn primario" id="d-carica">Carica</button>
      <button class="btn" id="d-scarica">Usa</button>
      <button class="btn" id="d-imposta">Conta</button>
    </div>
    <div class="azioni" style="margin-top:8px"><button class="btn largo" id="d-spesa">🛒 Aggiungi alla spesa</button></div>

    <div class="sezione"><h2>Confezioni</h2></div>${lotti}
    <div class="sezione"><h2>Prezzi</h2><button class="link" id="d-prezzo">＋ Prezzo</button></div>
    ${p.prezzi.length ? `<div class="card">${graficoPrezzi(p.prezzi)}<table class="tabella">${prezziUlt.map((x) => `<tr>
      <td>${dataIt(x.data, true)}</td><td>${x.fonte === 'keepa' ? '<span class="chip cielo">Keepa</span>' : x.fonte === 'acquisto' ? '<span class="chip salvia">pagato</span>' : esc(x.nota || 'manuale')}</td><td><b>${euro(x.prezzo)}</b></td></tr>`).join('')}</table></div>`
      : '<p class="nota">Nessun prezzo ancora. Si riempie da solo con gli acquisti e con gli alert di Keepa.</p>'}
    ${p.prezzo_target ? `<p class="nota">Prezzo obiettivo: <b>${euro(p.prezzo_target)}</b> (impostalo uguale su Keepa).</p>` : ''}
    <div class="collegamenti">
      ${linkAmazon ? `<a href="${esc(linkAmazon)}" target="_blank" rel="noopener">Amazon ↗</a>` : ''}
      ${linkKeepa ? `<a href="${esc(linkKeepa)}" target="_blank" rel="noopener">Imposta alert su Keepa ↗</a>` : ''}
    </div>
    ${p.note ? `<p class="nota">📝 ${esc(p.note)}</p>` : ''}
    <div class="sezione"><h2>Movimenti</h2></div>
    ${p.movimenti.length ? `<div class="card" style="padding:6px 14px"><table class="tabella">${p.movimenti.slice(0, 8).map((m) => `<tr><td>${dataIt(m.data)}</td><td class="nota">${esc(m.origine || '')}</td><td><b>${m.tipo === 'carico' ? '+' : '−'}${fmt(m.quantita)}</b></td></tr>`).join('')}</table></div>` : '<p class="nota">Nessun movimento.</p>'}
    <div class="azioni">
      <button class="btn" id="d-modifica">✏️ Modifica</button>
      <button class="btn" id="d-foto">📷 Foto</button>
    </div>
    <input type="file" id="d-file" accept="image/*" capture="environment" hidden>
  `, () => ridisegnaVista());

  const el = foglio.el;
  const ricarica = (n) => mostraDettaglio(n);
  $$('[data-mov]', el).forEach((b) => b.addEventListener('click', async () => {
    vibra();
    try { ricarica(await api(`prodotti/${p.id}/movimento`, { metodo: 'POST', dati: { tipo: b.dataset.mov, quantita: 1 } })); } catch (e) { errore(e); }
  }));
  $('#d-carica', el).addEventListener('click', () => chiediMovimento(p, 'carico'));
  $('#d-scarica', el).addEventListener('click', () => chiediMovimento(p, 'scarico'));
  $('#d-imposta', el).addEventListener('click', () => chiediMovimento(p, 'imposta'));
  $('#d-spesa', el).addEventListener('click', async () => {
    try { toast((await api(`prodotti/${p.id}/spesa`, { metodo: 'POST' })).aggiunto ? 'Aggiunto alla lista della spesa' : 'È già nella lista della spesa'); } catch (e) { errore(e); }
  });
  $$('[data-butta]', el).forEach((b) => b.addEventListener('click', async () => {
    if (!confirm('Togliere questa confezione (buttata o scaduta)?')) return;
    try { ricarica(await api(`lotti/${b.dataset.butta}/elimina`, { metodo: 'POST' })); } catch (e) { errore(e); }
  }));
  $('#d-prezzo', el).addEventListener('click', async () => {
    const v = prompt(`Prezzo visto per ${p.nome} (€):`, p.ultimo_prezzo ?? '');
    if (!v) return;
    const nota = prompt('Dove? (es. Lidl, Amazon) – facoltativo', '') || '';
    try { ricarica(await api(`prodotti/${p.id}/prezzo`, { metodo: 'POST', dati: { prezzo: v, nota } })); } catch (e) { errore(e); }
  });
  $('#d-modifica', el).addEventListener('click', () => apriFormProdotto(p));
  $('#d-foto', el).addEventListener('click', () => $('#d-file', el).click());
  $('#d-file', el).addEventListener('change', async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try { ricarica(await api(`prodotti/${p.id}/foto`, { metodo: 'POST', dati: { dati: await riduciFoto(f) } })); toast('Foto salvata'); } catch (err) { errore(err); }
  });
}

function chiediMovimento(p, tipo, { origine = 'manuale', dopo } = {}) {
  const titoli = { carico: 'Carica', scarico: 'Usa / togli', imposta: 'Quanti ne hai adesso?' };
  const iniziale = tipo === 'imposta' ? p.giacenza : 1;
  foglio.apri(`
    <div class="testa">${thumb(p)}<div><h2>${titoli[tipo]}</h2><div class="nota" style="margin:2px 0">${esc(p.nome)} · ora ${fmt(p.giacenza)} ${esc(p.unita)}</div></div></div>
    <div class="giacenza">
      <button class="tondo" data-delta="-1">−</button>
      <input id="m-q" type="number" inputmode="decimal" min="0" step="any" value="${iniziale}" style="width:120px;text-align:center;font:650 36px var(--serif);padding:8px">
      <button class="tondo" data-delta="1">+</button>
    </div>
    <p class="nota" style="text-align:center">${esc(p.unita)}</p>
    ${tipo !== 'scarico' ? `<div class="riga">
      <div><label for="m-scad">Scadenza</label><input id="m-scad" type="date" min="${oggiISO()}"></div>
      ${tipo === 'carico' ? `<div><label for="m-prezzo">Prezzo cad. €</label><input id="m-prezzo" type="number" inputmode="decimal" min="0" step="0.01" placeholder="${p.ultimo_prezzo ?? ''}"></div>` : ''}
    </div>` : ''}
    <div class="azioni"><button class="btn" data-chiudi>Annulla</button><button class="btn primario" id="m-ok">Conferma</button></div>
  `);
  const el = foglio.el; const inp = $('#m-q', el);
  $$('[data-delta]', el).forEach((b) => b.addEventListener('click', () => {
    inp.value = Math.max(0, (parseFloat(String(inp.value).replace(',', '.')) || 0) + Number(b.dataset.delta));
  }));
  $('#m-ok', el).addEventListener('click', async () => {
    const dati = { tipo, quantita: String(inp.value).replace(',', '.'), origine };
    if ($('#m-scad', el)) dati.scadenza = $('#m-scad', el).value || null;
    if ($('#m-prezzo', el)) dati.prezzo = $('#m-prezzo', el).value || null;
    try {
      const n = await api(`prodotti/${p.id}/movimento`, { metodo: 'POST', dati });
      toast(`${n.nome}: ora ${fmt(n.giacenza)} ${n.unita}`);
      if (dopo) { foglio.onChiudi = null; foglio.chiudi(); dopo(n); } else mostraDettaglio(n);
    } catch (e) { errore(e); }
  });
}

/* ================= form prodotto ================= */
function sceltaMagazzino(selezionato) {
  return `<div class="scelta-mag">${S.stato.magazzini.map((m) => `<label><input type="radio" name="magazzino_id" value="${m.id}" ${selezionato === m.id ? 'checked' : ''}><span>${m.icona} ${esc(m.nome)}</span></label>`).join('')}</div>`;
}

function apriFormProdotto(p, { barcode = '', suggerimento = null, nome = '', magazzino_id = null, dopo } = {}) {
  const nuovo = !p;
  const v = p || { nome: suggerimento?.nome || nome, marca: suggerimento?.marca || '', magazzino_id: suggerimento?.magazzino_id || magazzino_id || (S.vista === 'magazzino' ? S.magId : null),
    unita: 'pz', scorta_min: 1, barcode, foto: suggerimento?.foto || '' };
  const unita = ['pz', 'conf', 'bottiglie', 'scatolette', 'sacchi', 'rotoli', 'kg', 'g', 'l', 'ml'];
  foglio.apri(`
    <h2>${nuovo ? 'Nuovo prodotto' : 'Modifica prodotto'}</h2>
    ${suggerimento ? `<p class="nota">✨ Trovato su ${esc(suggerimento.fonte)}: controlla i dati.</p>` : ''}
    ${barcode && !suggerimento && nuovo ? `<p class="nota">Codice ${esc(barcode)} non trovato online: scrivi tu il nome.</p>` : ''}
    <form id="fp" autocomplete="off">
      <label>Nome *</label><input name="nome" required value="${esc(v.nome)}" placeholder="es. Crocchette sterilizzati 1,5 kg">
      <label>Magazzino</label>${sceltaMagazzino(v.magazzino_id)}
      <div class="riga">
        <div><label>Marca</label><input name="marca" value="${esc(v.marca || '')}"></div>
        <div><label>Unità</label><input name="unita" list="unita" value="${esc(v.unita)}"><datalist id="unita">${unita.map((u) => `<option value="${u}">`).join('')}</datalist></div>
      </div>
      <label>Avvisami quando ne restano</label><input name="scorta_min" type="number" inputmode="decimal" min="0" step="any" value="${v.scorta_min ?? 0}">
      ${nuovo ? `<div class="riga">
        <div><label>Quanti ne hai ora</label><input name="quantita_iniziale" type="number" inputmode="decimal" min="0" step="any" value="1"></div>
        <div><label>Scadenza</label><input name="scadenza" type="date"></div>
      </div>` : ''}
      <label>Come lo dite ad Alexa</label><input name="nome_lista" value="${esc(v.nome_lista || '')}" placeholder="es. crocchette">
      <label>Link Amazon (per offerte e acquisto)</label><input name="link_amazon" type="url" value="${esc(v.link_amazon || '')}" placeholder="https://www.amazon.it/dp/…">
      <div class="riga">
        <div><label>Prezzo obiettivo €</label><input name="prezzo_target" type="number" inputmode="decimal" min="0" step="0.01" value="${v.prezzo_target ?? ''}"></div>
        <div><label>Codice a barre</label><input name="barcode" inputmode="numeric" value="${esc(v.barcode || '')}"></div>
      </div>
      <input type="hidden" name="asin" value="${esc(v.asin || '')}">
      <label>Note</label><textarea name="note" rows="2">${esc(v.note || '')}</textarea>
      <input type="hidden" name="foto" value="${esc(v.foto || '')}">
      <div class="azioni">
        ${nuovo ? '<button type="button" class="btn" data-chiudi>Annulla</button>' : '<button type="button" class="btn rosso" id="fp-elimina">Elimina</button>'}
        <button class="btn primario" type="submit">Salva</button>
      </div>
    </form>`);
  const form = $('#fp', foglio.el);
  if (nuovo && !v.nome) setTimeout(() => form.nome.focus(), 200);
  form.link_amazon.addEventListener('change', () => {
    const m = form.link_amazon.value.match(/(?:\/dp\/|\/gp\/product\/|\/gp\/aw\/d\/)([A-Z0-9]{10})/i);
    form.asin.value = m ? m[1].toUpperCase() : '';
  });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const dati = Object.fromEntries(new FormData(form));
    if (!dati.magazzino_id) dati.magazzino_id = '';
    try {
      const salvato = nuovo ? await api('prodotti', { metodo: 'POST', dati }) : await api(`prodotti/${p.id}`, { metodo: 'PUT', dati });
      toast('Salvato');
      await caricaProdotti();
      if (dopo) { foglio.onChiudi = null; foglio.chiudi(); dopo(salvato); } else mostraDettaglio(salvato);
    } catch (err) { errore(err); }
  });
  const del = $('#fp-elimina', foglio.el);
  if (del) del.addEventListener('click', async () => {
    if (!confirm(`Eliminare «${p.nome}» dal magazzino?`)) return;
    try { await api(`prodotti/${p.id}`, { metodo: 'DELETE' }); toast('Eliminato'); foglio.chiudi(); } catch (err) { errore(err); }
  });
}

function riduciFoto(file, lato = 640) {
  return new Promise((ok, ko) => {
    const img = new Image();
    img.onload = () => {
      const s = Math.min(1, lato / Math.max(img.width, img.height));
      const c = document.createElement('canvas');
      c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(img.src);
      ok(c.toDataURL('image/jpeg', 0.8));
    };
    img.onerror = () => ko(new Error('Immagine non leggibile'));
    img.src = URL.createObjectURL(file);
  });
}

/* ================= form magazzino ================= */
const EMOJI_MAG = ['🥛', '❄️', '🥫', '🍝', '🍷', '☕', '🧽', '🧴', '🐱', '🐶', '🌱', '🧰', '🧺', '💊', '👶', '📦'];
const COLORI = ['#7fa7a0', '#8fa9c4', '#c9a26b', '#9bb07f', '#c79a9a', '#b48fb0', '#7f9f6a', '#d4a373', '#a3a380', '#e09f7d'];

function formMagazzino(m) {
  const nuovo = !m;
  const v = m || { nome: '', icona: '📦', colore: COLORI[7], deperibile: 0 };
  foglio.apri(`
    <h2>${nuovo ? 'Nuovo magazzino' : `Modifica ${esc(v.nome)}`}</h2>
    <label>Nome</label><input id="mg-nome" value="${esc(v.nome)}" placeholder="es. Cantina">
    <label>Icona</label><div class="emoji-scelta" id="mg-ico">${EMOJI_MAG.map((e) => `<button type="button" class="${e === v.icona ? 'attivo' : ''}">${e}</button>`).join('')}</div>
    <label>Colore</label><div class="colori" id="mg-col">${COLORI.map((c) => `<button type="button" data-c="${c}" style="background:${c}" class="${c === v.colore ? 'attivo' : ''}"></button>`).join('')}</div>
    <div class="interruttore"><span>Cibo deperibile<br><span class="nota" style="margin:0">usato per le ricette anti-spreco</span></span><input type="checkbox" id="mg-dep" ${v.deperibile ? 'checked' : ''}></div>
    <div class="azioni">
      ${nuovo ? '<button class="btn" data-chiudi>Annulla</button>' : '<button class="btn rosso" id="mg-del">Elimina</button>'}
      <button class="btn primario" id="mg-ok">Salva</button>
    </div>
    ${nuovo ? '' : `<div class="azioni"><button class="btn piccolo" id="mg-su">↑ Sposta prima</button><button class="btn piccolo" id="mg-giu">↓ Sposta dopo</button></div>`}`);
  const el = foglio.el;
  let icona = v.icona, colore = v.colore;
  $('#mg-ico', el).addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; icona = b.textContent; $$('#mg-ico button', el).forEach((x) => x.classList.toggle('attivo', x === b)); });
  $('#mg-col', el).addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; colore = b.dataset.c; $$('#mg-col button', el).forEach((x) => x.classList.toggle('attivo', x === b)); });
  const fine = async (lista) => { S.stato.magazzini = lista; foglio.chiudi(); vai(S.vista === 'magazzino' && magById(S.magId) ? 'magazzino' : S.vista === 'impostazioni' ? 'impostazioni' : 'home'); };
  $('#mg-ok', el).addEventListener('click', async () => {
    const dati = { nome: $('#mg-nome', el).value, icona, colore, deperibile: $('#mg-dep', el).checked };
    try { await fine(await api(nuovo ? 'magazzini' : `magazzini/${m.id}`, { metodo: nuovo ? 'POST' : 'PUT', dati })); toast('Salvato'); } catch (e) { errore(e); }
  });
  if (!nuovo) {
    $('#mg-del', el).addEventListener('click', async () => {
      if (!confirm(`Eliminare il magazzino «${m.nome}»? I prodotti restano, senza magazzino.`)) return;
      try { await fine(await api(`magazzini/${m.id}`, { metodo: 'DELETE' })); } catch (e) { errore(e); }
    });
    const sposta = async (d) => {
      const ids = S.stato.magazzini.map((x) => x.id); const i = ids.indexOf(m.id); const j = i + d;
      if (j < 0 || j >= ids.length) return;
      [ids[i], ids[j]] = [ids[j], ids[i]];
      try { await fine(await api('magazzini/ordine', { metodo: 'POST', dati: { ids } })); } catch (e) { errore(e); }
    };
    $('#mg-su', el).addEventListener('click', () => sposta(-1));
    $('#mg-giu', el).addEventListener('click', () => sposta(1));
  }
}

/* ================= scanner ================= */
const FORMATI = ['ean_13', 'ean_8', 'upc_a', 'upc_e', 'code_128', 'code_39', 'itf'];
const Scanner = {
  stream: null, timer: null, controlli: null, pausa: false, ultimo: '', ultimoT: 0,
  async nativo() {
    if (!('BarcodeDetector' in window)) return null;
    try {
      const ok = await BarcodeDetector.getSupportedFormats();
      const usa = FORMATI.filter((x) => ok.includes(x));
      return usa.length ? new BarcodeDetector({ formats: usa }) : null;
    } catch { return null; }
  },
  async zxing() {
    if (!window.ZXingBrowser) await caricaScript('https://cdn.jsdelivr.net/npm/@zxing/browser@0.1.5/umd/zxing-browser.min.js');
    return new window.ZXingBrowser.BrowserMultiFormatReader();
  },
  trovato(codice, cb) {
    const ora = Date.now();
    if (this.pausa || (codice === this.ultimo && ora - this.ultimoT < 3000)) return;
    this.ultimo = codice; this.ultimoT = ora;
    if (navigator.vibrate) navigator.vibrate(80);
    cb(codice);
  },
  async avvia(video, cb) {
    this.ferma(); this.pausa = false;
    const det = await this.nativo();
    if (det) {
      this.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 1280 } }, audio: false });
      video.srcObject = this.stream;
      await video.play();
      const giro = async () => {
        if (!this.stream) return;
        try { const r = await det.detect(video); if (r.length) this.trovato(r[0].rawValue, cb); } catch { /* fotogramma non pronto */ }
        this.timer = setTimeout(giro, 250);
      };
      giro();
      return;
    }
    const lettore = await this.zxing();
    this.controlli = await lettore.decodeFromConstraints({ video: { facingMode: 'environment' } }, video, (res) => { if (res) this.trovato(res.getText(), cb); });
  },
  ferma() {
    clearTimeout(this.timer);
    if (this.controlli) { try { this.controlli.stop(); } catch { /* già fermo */ } this.controlli = null; }
    if (this.stream) { this.stream.getTracks().forEach((t) => t.stop()); this.stream = null; }
  },
  async daFoto(file) {
    const det = await this.nativo();
    const url = URL.createObjectURL(file);
    try {
      if (det) { const r = await det.detect(await createImageBitmap(file)); if (r.length) return r[0].rawValue; }
      return (await (await this.zxing()).decodeFromImageUrl(url)).getText();
    } catch { return null; } finally { URL.revokeObjectURL(url); }
  },
};

function vistaScansiona() {
  intestazione({ titolo: 'Scansiona', sopra: 'Codice a barre' });
  const note = { carico: 'Inquadra il codice: ti chiedo quanti, scadenza e prezzo.', scarico: 'Inquadra il codice: tolgo una confezione (quella che scade prima).', conta: 'Giro di inventario: inquadra e scrivi quanti ne hai.' };
  $('#main').innerHTML = `<div class="dentro">
    <div class="modi" id="modi">
      ${[['carico', '＋ Carica'], ['scarico', '− Usa'], ['conta', '# Conta']].map(([k, t]) => `<button data-modo="${k}" class="${S.modoScan === k ? 'attivo' : ''}">${t}</button>`).join('')}
    </div>
    <div class="scanner"><video id="video" playsinline muted></video><div class="mirino"></div><div class="msg" id="scan-msg">Avvio fotocamera…</div></div>
    <p class="nota" style="text-align:center">${note[S.modoScan]}</p>
    <div class="azioni">
      <button class="btn" id="scan-foto">📸 Fotografa</button>
      <button class="btn" id="scan-manuale">⌨️ Scrivi codice</button>
    </div>
    <div class="azioni" style="margin-top:8px"><button class="btn largo" id="scan-senza">Prodotto senza codice a barre</button></div>
    <input type="file" id="scan-file" accept="image/*" capture="environment" hidden></div>`;
  $('#modi').addEventListener('click', (e) => { const b = e.target.closest('[data-modo]'); if (!b) return; S.modoScan = b.dataset.modo; vistaScansiona(); });
  $('#scan-foto').addEventListener('click', () => $('#scan-file').click());
  $('#scan-file').addEventListener('change', async (e) => {
    const f = e.target.files[0]; e.target.value = '';
    if (!f) return;
    toast('Leggo il codice…');
    const c = await Scanner.daFoto(f);
    if (c) gestisciCodice(c); else toast('Codice non leggibile: riprova più vicino e con più luce', true);
  });
  $('#scan-manuale').addEventListener('click', () => { const c = prompt('Codice a barre (le cifre sotto le barre):'); if (c && c.trim()) gestisciCodice(c.trim()); });
  $('#scan-senza').addEventListener('click', () => { Scanner.pausa = true; apriFormProdotto(null, { dopo: riprendiScanner }); foglio.onChiudi = riprendiScanner; });
  avviaVideo();
}

async function avviaVideo() {
  const msg = $('#scan-msg');
  const noCam = (t) => { msg.innerHTML = `<div>${t}</div>`; $('.mirino').hidden = true; };
  if (!navigator.mediaDevices?.getUserMedia) return noCam('Fotocamera dal vivo non disponibile qui.<br>Usa <b>«Fotografa»</b>: funziona uguale.');
  try { await Scanner.avvia($('#video'), gestisciCodice); msg.hidden = true; }
  catch { noCam('Fotocamera dal vivo non disponibile in questa schermata.<br>Usa <b>«Fotografa»</b>: funziona uguale.'); }
}

function riprendiScanner() { Scanner.pausa = false; }

async function gestisciCodice(codice) {
  Scanner.pausa = true;
  let r;
  try { r = await api(`barcode/${encodeURIComponent(codice)}`); } catch (e) { errore(e); Scanner.pausa = false; return; }
  if (r.prodotto) {
    const p = r.prodotto;
    if (S.modoScan === 'scarico') {
      try { const n = await api(`prodotti/${p.id}/movimento`, { metodo: 'POST', dati: { tipo: 'scarico', quantita: 1, origine: 'scanner' } }); toast(`−1 ${n.nome}: ora ${fmt(n.giacenza)} ${n.unita}`); } catch (e) { errore(e); }
      setTimeout(() => (Scanner.pausa = false), 1200);
      return;
    }
    chiediMovimento(p, S.modoScan === 'conta' ? 'imposta' : 'carico', { origine: 'scanner', dopo: riprendiScanner });
    foglio.onChiudi = riprendiScanner;
    return;
  }
  apriFormProdotto(null, { barcode: codice, suggerimento: r.suggerimento, dopo: riprendiScanner });
  foglio.onChiudi = riprendiScanner;
}

/* ================= lista spesa ================= */
async function vistaSpesa() {
  intestazione({ titolo: 'Lista della spesa', sopra: 'Condivisa con Alexa' });
  $('#main').innerHTML = `<div class="dentro">
    <form class="aggiungi-riga" id="spesa-form"><input id="spesa-testo" placeholder="Aggiungi qualcosa…" autocomplete="off"><button class="btn primario" aria-label="Aggiungi">＋</button></form>
    <div id="spesa-lista"><div class="vuoto">Carico la lista…</div></div></div>`;
  $('#spesa-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const t = $('#spesa-testo').value.trim();
    if (!t) return;
    try { const r = await api('spesa', { metodo: 'POST', dati: { testo: t } }); $('#spesa-testo').value = ''; toast(r.aggiunto ? 'Aggiunto' : 'Già in lista'); setTimeout(disegnaSpesa, 700); } catch (err) { errore(err); }
  });
  disegnaSpesa();
}

async function disegnaSpesa() {
  const el = $('#spesa-lista');
  if (!el) return;
  let r;
  try { [r] = await Promise.all([api('spesa'), caricaProdotti()]); } catch (e) { el.innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  const daFare = r.voci.filter((v) => v.stato === 'needs_action');
  const fatte = r.voci.filter((v) => v.stato === 'completed');
  aggiornaBadgeSpesa(daFare.length);
  const inLista = new Set(daFare.map((v) => v.prodotto_id).filter(Boolean));
  const suggeriti = S.prodotti.filter((p) => !inLista.has(p.id) && (p.sotto_scorta || (p.giorni_rimasti != null && p.giorni_rimasti <= S.stato.giorni_anticipo)));
  const voce = (v) => `<div class="card voce ${v.stato === 'completed' ? 'fatta' : ''}">
      <button class="spunta" data-uid="${esc(v.uid)}" data-stato="${v.stato}" aria-label="Spunta">${v.stato === 'completed' ? '✓' : ''}</button>
      <div class="testo">${v.magazzino_icona ? `${v.magazzino_icona} ` : ''}${esc(v.testo)}</div>
      <button class="x" data-rimuovi="${esc(v.uid)}" aria-label="Rimuovi">✕</button></div>`;
  el.innerHTML = `
    <div class="lista" style="margin-top:14px">${daFare.length ? daFare.map(voce).join('') : '<div class="vuoto"><div class="grande">🧺</div>Lista vuota.<br>Aggiungi da qui o dite <b>«Alexa, aggiungi … alla lista della spesa»</b>.</div>'}</div>
    ${suggeriti.length ? `<div class="sezione"><h2>Suggeriti</h2><span class="nota">stanno finendo</span></div><div class="lista">${suggeriti.map((p) => `<div class="card voce"><div class="testo">${p.magazzino_icona || ''} ${esc(p.nome)} <span class="nota">${fmt(p.giacenza)} ${esc(p.unita)}</span></div><button class="btn piccolo primario" data-suggerisci="${p.id}">＋</button></div>`).join('')}</div>` : ''}
    ${fatte.length ? `<div class="sezione"><h2>Presi</h2><button class="link" id="spesa-pulisci">Svuota</button></div><div class="lista">${fatte.map(voce).join('')}</div>` : ''}
    <div class="alexa"><span class="stato ${r.connesso ? 'ok' : ''}"></span>${r.connesso ? 'Sincronizzata con Alexa' : 'Collegamento a Home Assistant in corso…'} · quando spunti un prodotto ti chiedo quanti caricarne</div>`;
  $$('[data-uid]', el).forEach((btn) => btn.addEventListener('click', async () => {
    const completa = btn.dataset.stato === 'needs_action'; vibra();
    try {
      const res = await api(`spesa/${encodeURIComponent(btn.dataset.uid)}/${completa ? 'completa' : 'riapri'}`, { metodo: 'POST' });
      if (completa && res.prodotto) chiediMovimento(res.prodotto, 'carico', { origine: 'spesa', dopo: () => setTimeout(disegnaSpesa, 400) });
      setTimeout(disegnaSpesa, 700);
    } catch (e) { errore(e); }
  }));
  $$('[data-rimuovi]', el).forEach((btn) => btn.addEventListener('click', async () => {
    try { await api(`spesa/${encodeURIComponent(btn.dataset.rimuovi)}`, { metodo: 'DELETE' }); setTimeout(disegnaSpesa, 600); } catch (e) { errore(e); }
  }));
  $$('[data-suggerisci]', el).forEach((btn) => btn.addEventListener('click', async () => {
    try { await api(`prodotti/${btn.dataset.suggerisci}/spesa`, { metodo: 'POST' }); toast('Aggiunto'); setTimeout(disegnaSpesa, 700); } catch (e) { errore(e); }
  }));
  const pul = $('#spesa-pulisci', el);
  if (pul) pul.addEventListener('click', async () => { try { await api('spesa/pulisci', { metodo: 'POST' }); setTimeout(disegnaSpesa, 600); } catch (e) { errore(e); } });
}
function aggiornaBadgeSpesa(n) { const b = $('#badge-spesa'); b.textContent = n; b.hidden = !n; }
function aggiornaBadgeProm(n) { const b = $('#badge-prom'); b.textContent = n; b.hidden = !n; }

/* ================= promemoria ================= */
function anello(r) {
  const fr = Math.max(0, Math.min(1, 1 - r.giorni / r.ogni_giorni));
  const col = r.giorni <= 0 ? 'var(--terracotta)' : r.giorni <= 2 ? 'var(--miele)' : 'var(--salvia)';
  const C = 2 * Math.PI * 23;
  return `<div class="anello"><svg viewBox="0 0 54 54"><circle cx="27" cy="27" r="23" stroke="var(--bg2)"/><circle cx="27" cy="27" r="23" stroke="${col}" stroke-linecap="round" stroke-dasharray="${(fr * C).toFixed(1)} ${C.toFixed(1)}"/></svg>${r.icona}</div>`;
}
function quandoProm(r) {
  return r.giorni < 0 ? `in ritardo di ${-r.giorni} ${-r.giorni === 1 ? 'giorno' : 'giorni'}` : r.giorni === 0 ? 'oggi' : r.giorni === 1 ? 'domani' : `tra ${r.giorni} giorni · ${dataIt(r.prossimo)}`;
}

async function vistaPromemoria() {
  intestazione({ titolo: 'Promemoria', sopra: 'Manutenzione di casa' });
  let lista;
  try { lista = await api('promemoria'); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  aggiornaBadgeProm(lista.filter((r) => r.giorni <= 0).length);
  const blocco = (titolo, xs) => xs.length ? `<div class="sezione"><h2>${titolo}</h2></div><div class="lista">${xs.map((r) => `
    <div class="card prom ${r.giorni <= 0 ? 'scaduto' : ''}" data-prom="${r.id}">
      ${anello(r)}
      <div class="info"><div class="nome">${esc(r.nome)}</div><div class="quando">${quandoProm(r)}</div>
        <div class="nota" style="margin:2px 0 0">ogni ${r.ogni_giorni} giorni${r.prodotto ? ` · usa ${fmt(r.quantita_prodotto)} ${esc(r.prodotto_unita)} di ${esc(r.prodotto)}` : ''}</div></div>
      <button class="btn piccolo ${r.giorni <= 0 ? 'primario' : ''}" data-fatto="${r.id}">✓ Fatto</button>
    </div>`).join('')}</div>` : '';
  $('#main').innerHTML = `<div class="dentro">
    ${blocco('Da fare', lista.filter((r) => r.giorni <= 0))}
    ${blocco('Prossimi 7 giorni', lista.filter((r) => r.giorni > 0 && r.giorni <= 7))}
    ${blocco('Più avanti', lista.filter((r) => r.giorni > 7))}
    ${lista.length ? '' : '<div class="vuoto"><div class="grande">🔔</div>Nessun promemoria.</div>'}
    <p class="nota" style="text-align:center;margin-top:18px">Ti avviso alle ${esc(S.stato.ora_avvisi)} del giorno giusto, con il pulsante «Fatto» nella notifica.</p>
    <button class="fab" id="btn-nuovo-prom">＋ Promemoria</button></div>`;
  $$('[data-fatto]').forEach((b) => b.addEventListener('click', async (e) => {
    e.stopPropagation(); vibra();
    try {
      const r = await api(`promemoria/${b.dataset.fatto}/fatto`, { metodo: 'POST' });
      toast(r.esito?.scaricato ? `Fatto! Scaricato ${fmt(r.esito.scaricato)} dal magazzino` : 'Fatto! 👍');
      vistaPromemoria();
    } catch (err) { errore(err); }
  }));
  $$('[data-prom]').forEach((c) => c.addEventListener('click', () => formPromemoria(lista.find((r) => r.id === Number(c.dataset.prom)))));
  $('#btn-nuovo-prom').addEventListener('click', () => formPromemoria(null));
}

const EMOJI_PROM = ['🐾', '🧺', '💧', '🧂', '🍳', '🐱', '🌱', '🔥', '🚗', '💊', '🧹', '🪴', '🔋', '🛁', '❄️', '🔔'];

async function formPromemoria(r) {
  if (!S.prodotti.length) await caricaProdotti();
  const nuovo = !r;
  const v = r || { nome: '', icona: '🔔', ogni_giorni: 30, prossimo: '', prodotto_id: null, quantita_prodotto: 1, note: '' };
  foglio.apri(`
    <h2>${nuovo ? 'Nuovo promemoria' : esc(v.nome)}</h2>
    <label>Cosa fare</label><input id="pr-nome" value="${esc(v.nome)}" placeholder="es. Pulire la lavastoviglie">
    <label>Icona</label><div class="emoji-scelta" id="pr-ico">${EMOJI_PROM.map((e) => `<button type="button" class="${e === v.icona ? 'attivo' : ''}">${e}</button>`).join('')}</div>
    <div class="riga">
      <div><label>Ogni quanti giorni</label><input id="pr-ogni" type="number" inputmode="numeric" min="1" value="${v.ogni_giorni}"></div>
      <div><label>Prossima volta</label><input id="pr-pross" type="date" value="${esc(v.prossimo)}"></div>
    </div>
    <label>Usa un prodotto del magazzino (facoltativo)</label>
    <div class="riga">
      <div style="flex:2"><select id="pr-prod"><option value="">— nessuno —</option>${S.prodotti.map((p) => `<option value="${p.id}" ${p.id === v.prodotto_id ? 'selected' : ''}>${p.magazzino_icona || ''} ${esc(p.nome)}</option>`).join('')}</select></div>
      <div><input id="pr-qta" type="number" inputmode="decimal" min="0" step="any" value="${v.quantita_prodotto}" aria-label="Quantità"></div>
    </div>
    <p class="nota">Quando premi «Fatto» la quantità viene scaricata da sola (es. 1 sacco di lettiera, 1 confezione di sale).</p>
    <label>Note</label><textarea id="pr-note" rows="2">${esc(v.note || '')}</textarea>
    <div class="azioni">
      ${nuovo ? '<button class="btn" data-chiudi>Annulla</button>' : '<button class="btn rosso" id="pr-del">Elimina</button>'}
      <button class="btn primario" id="pr-ok">Salva</button>
    </div>
    ${nuovo ? '' : '<div class="azioni"><button class="btn piccolo" id="pr-rimanda">⏭ Rimanda a domani</button></div>'}`, () => S.vista === 'promemoria' && vistaPromemoria());
  const el = foglio.el;
  let icona = v.icona;
  $('#pr-ico', el).addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; icona = b.textContent; $$('#pr-ico button', el).forEach((x) => x.classList.toggle('attivo', x === b)); });
  $('#pr-ok', el).addEventListener('click', async () => {
    const dati = { nome: $('#pr-nome', el).value, icona, ogni_giorni: $('#pr-ogni', el).value, prossimo: $('#pr-pross', el).value,
      prodotto_id: $('#pr-prod', el).value, quantita_prodotto: $('#pr-qta', el).value, note: $('#pr-note', el).value, magazzino_id: v.magazzino_id || '' };
    try { await api(nuovo ? 'promemoria' : `promemoria/${r.id}`, { metodo: nuovo ? 'POST' : 'PUT', dati }); toast('Salvato'); foglio.chiudi(); } catch (e) { errore(e); }
  });
  if (!nuovo) {
    $('#pr-del', el).addEventListener('click', async () => { if (!confirm(`Eliminare «${r.nome}»?`)) return; try { await api(`promemoria/${r.id}`, { metodo: 'DELETE' }); foglio.chiudi(); } catch (e) { errore(e); } });
    $('#pr-rimanda', el).addEventListener('click', async () => { try { await api(`promemoria/${r.id}/rimanda`, { metodo: 'POST' }); toast('Rimandato a domani'); foglio.chiudi(); } catch (e) { errore(e); } });
  }
}

/* ================= conti ================= */
const MESI = ['gen', 'feb', 'mar', 'apr', 'mag', 'giu', 'lug', 'ago', 'set', 'ott', 'nov', 'dic'];
async function vistaConti() {
  intestazione({ titolo: 'Conti di casa', sopra: 'Spesa per magazzino' });
  let d;
  try { d = await api('statistiche'); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  const oggi = new Date();
  const mesi = [];
  for (let i = 5; i >= 0; i--) { const x = new Date(oggi.getFullYear(), oggi.getMonth() - i, 1); mesi.push(`${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}`); }
  const meseOra = mesi[5];
  const nomi = [...new Set(d.righe.map((r) => r.magazzino))];
  const colore = Object.fromEntries(d.righe.map((r) => [r.magazzino, r.colore]));
  const tot = (m) => d.righe.filter((r) => r.mese === m).reduce((a, r) => a + r.totale, 0);
  const max = Math.max(1, ...mesi.map(tot));
  const W = 340, H = 200, bw = 34, gap = (W - 20 - bw * 6) / 5;
  const barre = mesi.map((m, i) => {
    let y = H - 24; const x = 10 + i * (bw + gap);
    const pezzi = nomi.map((n) => {
      const v = d.righe.find((r) => r.mese === m && r.magazzino === n)?.totale || 0;
      const h = (v / max) * (H - 50); y -= h;
      return h > 0 ? `<rect x="${x}" y="${y.toFixed(1)}" width="${bw}" height="${h.toFixed(1)}" fill="${colore[n]}" rx="3"/>` : '';
    }).join('');
    const t = tot(m);
    return `${pezzi}<text x="${x + bw / 2}" y="${H - 8}" text-anchor="middle" font-size="11" fill="var(--tenue)">${MESI[Number(m.slice(5)) - 1]}</text>
      ${t ? `<text x="${x + bw / 2}" y="${(y - 5).toFixed(1)}" text-anchor="middle" font-size="10.5" font-weight="700" fill="var(--ink)">${Math.round(t)}</text>` : ''}`;
  }).join('');
  const questo = d.righe.filter((r) => r.mese === meseOra).sort((a, b) => b.totale - a.totale);
  const stimati = questo.reduce((a, r) => a + r.stimati, 0);
  const totMese = tot(meseOra), totPrima = tot(mesi[4]);
  $('#main').innerHTML = `<div class="dentro">
    <div class="card">
      <div class="nota" style="margin:0">${MESI[oggi.getMonth()]} ${oggi.getFullYear()}</div>
      <div class="totale-grande">${euro(totMese)}</div>
      ${totPrima ? `<div class="nota">${totMese >= totPrima ? '▲' : '▼'} ${euro(Math.abs(totMese - totPrima), 0)} rispetto al mese scorso</div>` : ''}
    </div>
    <div class="sezione"><h2>Ultimi 6 mesi</h2></div>
    <div class="card">${d.righe.length ? `<svg class="grafico" viewBox="0 0 ${W} ${H}">${barre}</svg>
      <div class="legenda">${nomi.map((n) => `<span><i style="background:${colore[n]}"></i>${esc(n)}</span>`).join('')}</div>`
      : '<div class="vuoto">Ancora nessun acquisto con prezzo.<br>Quando carichi un prodotto, scrivi il <b>prezzo</b>: qui vedrai quanto spendete.</div>'}</div>
    ${questo.length ? `<div class="sezione"><h2>Questo mese</h2></div><div class="card" style="padding:6px 14px"><table class="tabella">${questo.map((r) => `<tr><td>${r.icona} ${esc(r.magazzino)}</td><td class="nota">${r.acquisti} acquisti</td><td><b>${euro(r.totale)}</b></td></tr>`).join('')}</table></div>
      ${stimati ? `<p class="nota">${stimati} acquisti senza prezzo sono stimati con l'ultimo prezzo noto.</p>` : ''}` : ''}
  </div>`;
}

/* ================= ricette ================= */
async function apriRicette(nuove = false) {
  foglio.apri(`<h2>Cosa cucino? 🍳</h2><div class="caricamento"><div class="pentola">🥘</div><div>Sto pensando a qualcosa di buono…</div></div>`);
  let d;
  try { d = await api('ricette' + (nuove === true ? '?nuove=1' : '')); }
  catch (e) { foglio.el.innerHTML = `<h2>Cosa cucino? 🍳</h2><div class="vuoto"><div class="grande">🤔</div>${esc(e.message)}</div>`; return; }
  const usa = new Set((d.in_scadenza || []).map((x) => x.toLowerCase()));
  foglio.el.innerHTML = `
    <h2>Cosa cucino? 🍳</h2>
    ${d.in_scadenza?.length ? `<p class="nota">Da usare presto: <b>${esc(d.in_scadenza.join(', '))}</b></p>` : '<p class="nota">Idee con quello che hai in casa.</p>'}
    <div class="lista">${d.ricette.map((r, i) => `
      <details class="card ricetta" ${i === 0 ? 'open' : ''}>
        <summary><h3>${esc(r.titolo)}</h3><div class="desc">${esc(r.descrizione || '')}</div>
          <div class="chips">${r.tempo_minuti ? `<span class="chip cielo">⏱ ${esc(r.tempo_minuti)} min</span>` : ''}${r.difficolta ? `<span class="chip salvia">${esc(r.difficolta)}</span>` : ''}
          ${(r.usa || []).map((x) => `<span class="chip ${usa.has(String(x).toLowerCase()) ? 'rosso' : 'miele'}">${esc(x)}</span>`).join('')}</div></summary>
        <div class="corpo">
          ${r.ingredienti?.length ? `<b>Ingredienti</b><ul>${r.ingredienti.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
          ${r.passi?.length ? `<b>Preparazione</b><ol>${r.passi.map((x) => `<li>${esc(x)}</li>`).join('')}</ol>` : ''}
          ${r.consiglio ? `<div class="consiglio">💡 ${esc(r.consiglio)}</div>` : ''}
        </div>
      </details>`).join('')}</div>
    <div class="azioni"><button class="btn largo" id="ric-nuove">🔄 Altre idee</button></div>`;
  $('#ric-nuove', foglio.el).addEventListener('click', () => apriRicette(true));
}

/* ================= impostazioni ================= */
async function vistaImpostazioni() {
  intestazione({ titolo: 'Impostazioni', indietro: true });
  await caricaStato();
  const st = S.stato;
  $('#main').innerHTML = `<div class="dentro">
    <div class="sezione"><h2>Magazzini</h2><button class="link" id="imp-nuovo">＋ Nuovo</button></div>
    <div class="lista">${st.magazzini.map((m) => `<div class="card voce" data-modmag="${m.id}" style="cursor:pointer">
      <div class="thumb" style="width:42px;height:42px;font-size:22px;background:color-mix(in srgb, ${m.colore} 25%, transparent)">${m.icona}</div>
      <div class="testo">${esc(m.nome)}${m.deperibile ? ' <span class="chip rosso">deperibile</span>' : ''}</div><span class="nota">›</span></div>`).join('')}</div>
    <div class="sezione"><h2>Collegamenti</h2></div>
    <div class="card">
      <p style="margin:0 0 8px"><span class="stato ${st.connesso ? 'ok' : ''}"></span>${st.connesso ? 'Collegato a Home Assistant' : st.ha ? 'Collegamento in corso…' : 'Modalità prova (senza Home Assistant)'}</p>
      <table class="tabella">
        <tr><td>Lista spesa</td><td><b>${esc(st.lista_spesa)}</b></td></tr>
        <tr><td>Notifiche</td><td><b>${esc(st.notifiche)}</b></td></tr>
        <tr><td>Avvisi scadenze e promemoria</td><td><b>${esc(st.ora_avvisi)}</b></td></tr>
        <tr><td>Idee ricette</td><td><b>${esc(st.ora_ricette)}</b></td></tr>
        <tr><td>Preavviso scadenze</td><td><b>${st.giorni_preavviso} giorni</b></td></tr>
        <tr><td>Avviso "sta per finire"</td><td><b>${st.giorni_anticipo} giorni prima</b></td></tr>
      </table>
      <p class="nota">Si cambiano in Home Assistant → Impostazioni → App → Magazzino Casa → Configurazione.</p>
      <button class="btn largo" id="imp-test">Invia una notifica di prova</button>
    </div>
    <p class="nota" style="text-align:center;margin-top:20px">Magazzino Casa ${esc(st.versione)} · fatto con cura 🌿</p></div>`;
  $('#imp-nuovo').addEventListener('click', () => formMagazzino(null));
  $$('[data-modmag]').forEach((c) => c.addEventListener('click', () => formMagazzino(magById(Number(c.dataset.modmag)))));
  $('#imp-test').addEventListener('click', async () => { try { await api('test-notifica', { metodo: 'POST' }); toast('Notifica inviata'); } catch (e) { errore(e); } });
}

/* ================= avvio ================= */
(async function avvio() {
  try {
    await caricaStato();
    vai('home');
    api('spesa').then((r) => aggiornaBadgeSpesa(r.voci.filter((v) => v.stato === 'needs_action').length)).catch(() => {});
  } catch (e) {
    $('#main').innerHTML = `<div class="vuoto">Errore di avvio: ${esc(e.message)}</div>`;
  }
})();
document.addEventListener('visibilitychange', () => {
  if (document.hidden) Scanner.ferma();
  else if (S.vista === 'scansiona') avviaVideo();
  else if ($('#foglio').hidden && (S.vista === 'home' || S.vista === 'magazzino')) ridisegnaVista();
});
