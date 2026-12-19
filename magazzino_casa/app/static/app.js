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
    promemoria: vistaPromemoria, conti: vistaConti, impostazioni: vistaImpostazioni, salute: vistaSalute, garanzie: vistaGaranzie })[vista]();
}
$$('.tabbar button').forEach((b) => b.addEventListener('click', () => vai(b.dataset.vista)));

async function caricaStato() { S.stato = await api('stato'); S.persone = S.stato.chi_paga; }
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
      <button class="cucina menu" id="btn-menu"><span class="emoji">🍽️</span><div><h3>Cene della settimana</h3><p>${h.menu_oggi ? `Stasera: <b>${esc(h.menu_oggi.piatto)}</b>` : 'Sette cene pensate su cosa c\'è in casa e sul pranzo dell\'asilo'}</p></div><span class="freccia">›</span></button>
      <button class="cucina garanzie" id="btn-garanzie"><span class="emoji">🧾</span><div><h3>Garanzie e manuali</h3><p>${h.garanzie_in_scadenza ? `<b>${h.garanzie_in_scadenza} in scadenza</b> · ` : ''}Scontrini, garanzie e libretti d'istruzioni degli oggetti di casa</p></div><span class="freccia">›</span></button>
      <button class="cucina salute" id="btn-salute"><span class="emoji">🩺</span><div><h3>Salute</h3><p>${h.dosi_oggi?.length ? `<b>💊 ${h.dosi_oggi.map((d) => `${esc(d.farmaco.split(' ')[0])} alle ${d.previsto.slice(11, 16)}`).join(', ')}</b><br>` : ''}${h.farmaci_scaduti ? `<b>${h.farmaci_scaduti} farmaci scaduti</b> · ` : ''}Sintomi, terapie, bambini e farmacia di turno</p></div><span class="freccia">›</span></button>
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
  $('#btn-salute').addEventListener('click', () => { if (h.dosi_oggi?.length) S.saluteTab = 'terapie'; vai('salute'); });
  $('#btn-menu').addEventListener('click', () => apriMenuSettimana());
  $('#btn-garanzie').addEventListener('click', () => vai('garanzie'));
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
    ${m.nome === 'Farmaci' ? '<button class="cucina salute" id="btn-vai-salute"><span class="emoji">🩺</span><div><h3>Salute</h3><p>Cerca per sintomo, diario dei bambini, farmacia di turno</p></div><span class="freccia">›</span></button>' : ''}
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
  if ($('#btn-vai-salute')) $('#btn-vai-salute').addEventListener('click', () => vai('salute'));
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
    ${p.consumo_giorno == null && p.giacenza > 0 && p.magazzino !== 'Farmaci' ? '<p class="nota" style="text-align:center">La durata si calcola da sola dopo qualche giorno d\'uso.</p>' : ''}
    ${p.magazzino === 'Farmaci' ? '<div id="d-farmaco" style="margin-top:12px"></div>' : ''}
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
  if ($('#d-farmaco', el)) sezioneFarmaco(p, $('#d-farmaco', el));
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
    unita: suggerimento?.unita || 'pz', scorta_min: suggerimento?.farmaco ? 0 : 1, barcode, foto: suggerimento?.foto || '' };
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
      ${nuovo ? `<input type="hidden" name="farmaco" value="${esc(suggerimento?.farmaco ? JSON.stringify(suggerimento.farmaco) : '')}">
      <div id="fp-aifa" class="nota" ${magById(Number(v.magazzino_id))?.nome === 'Farmaci' ? '' : 'hidden'}>${suggerimento?.farmaco ? `💊 ${esc(suggerimento.farmaco.principio_attivo)} · AIC ${esc(suggerimento.farmaco.aic)}` : '<button type="button" class="btn piccolo" id="fp-cerca-aifa">🔎 Cerca nella banca dati AIFA</button> per avere il foglietto'}</div>` : ''}
      <label>Note</label><textarea name="note" rows="2">${esc(v.note || '')}</textarea>
      <input type="hidden" name="foto" value="${esc(v.foto || '')}">
      <div class="azioni">
        ${nuovo ? '<button type="button" class="btn" data-chiudi>Annulla</button>' : '<button type="button" class="btn rosso" id="fp-elimina">Elimina</button>'}
        <button class="btn primario" type="submit">Salva</button>
      </div>
    </form>`);
  const form = $('#fp', foglio.el);
  if (nuovo && !v.nome) setTimeout(() => form.nome.focus(), 200);
  const aifaBox = $('#fp-aifa', foglio.el);
  if (aifaBox) {
    form.addEventListener('change', (e) => { if (e.target.name === 'magazzino_id') aifaBox.hidden = magById(Number(e.target.value))?.nome !== 'Farmaci'; });
    aifaBox.addEventListener('click', (e) => {
      if (!e.target.closest('#fp-cerca-aifa')) return;
      const stato = Object.fromEntries(new FormData(form));
      cercaAifa(stato.nome, (info) => apriFormProdotto(null, { barcode: info.aic, dopo,
        suggerimento: { nome: info.nome_breve, fonte: 'banca dati AIFA', magazzino_id: Number(stato.magazzino_id) || null, farmaco: info, unita: 'conf' } }));
    });
  }
  form.link_amazon.addEventListener('change', () => {
    const m = form.link_amazon.value.match(/(?:\/dp\/|\/gp\/product\/|\/gp\/aw\/d\/)([A-Z0-9]{10})/i);
    form.asin.value = m ? m[1].toUpperCase() : '';
  });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const dati = Object.fromEntries(new FormData(form));
    if (!dati.magazzino_id) dati.magazzino_id = '';
    if (dati.farmaco) { try { dati.farmaco = JSON.parse(dati.farmaco); } catch (_) { delete dati.farmaco; } } else delete dati.farmaco;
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

/* ================= conti di casa ================= */
const MESI = ['gen', 'feb', 'mar', 'apr', 'mag', 'giu', 'lug', 'ago', 'set', 'ott', 'nov', 'dic'];
const MESI_LUNGHI = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre'];
const meseOggi = () => oggiISO().slice(0, 7);
const spostaMese = (m, d) => { const x = new Date(Number(m.slice(0, 4)), Number(m.slice(5)) - 1 + d, 1); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}`; };
const nomeMese = (m) => `${MESI_LUNGHI[Number(m.slice(5)) - 1]} ${m.slice(0, 4)}`;
S.contiTab = 'mese'; S.contiMese = meseOggi(); S.contiFiltro = null; S.categorie = null;

function descrizioneBreve(d) {
  let t = String(d || '').replace(/\s+/g, ' ').trim();
  let m;
  if ((m = t.match(/BONIFICO A ?Fav: ?(.+?) IBAN/i))) return `Bonifico a ${m[1].replace(/\s+/g, ' ')}`;
  if ((m = t.match(/S\.D\.D\. CRED\. ?(.+?) ID\.MANDATO/i))) return `Addebito ${m[1].trim()}`;
  if ((m = t.match(/Ord: ?(.+?)(?: Stipendio| ID Pag|$)/i)) && /EMOLUMENTI/i.test(t)) return `Stipendio – ${m[1].split(' DI ')[0]}`;
  if (/PRELEVAMENTO/i.test(t)) return 'Prelievo bancomat';
  if (/ADDEBITO NEXI/i.test(t)) return 'Addebito carta Nexi';
  if (/DELEGA UNIFICATA F24/i.test(t)) return 'F24';
  return t.replace(/\b\w{6,}\d{4,}\w*\b/g, '').replace(/\s+/g, ' ').slice(0, 60).trim();
}
const contata = (x) => !(x.entrata || x.esclusa || x.cat_esclusa || x.doppione_di);

function leggiFile(file) {
  return new Promise((ok, ko) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => ko(new Error('File non leggibile')); r.readAsDataURL(file); });
}

async function caricaCategorie(forza = false) { if (!S.categorie || forza) S.categorie = await api('spese/categorie'); return S.categorie; }

async function vistaConti() {
  intestazione({ titolo: 'Conti di casa', sopra: 'Spese, bollette ed energia' });
  $('#main').innerHTML = `<div class="dentro">
    <div class="filtri" id="conti-tab" style="margin-top:0">
      ${[['mese', 'Mese'], ['movimenti', 'Movimenti'], ['ricorrenti', 'Ricorrenti'], ['patrimonio', 'Patrimonio'], ['energia', 'Energia'], ['altro', '730 e budget']].map(([k, t]) =>
        `<button data-t="${k}" class="${S.contiTab === k ? 'attivo' : ''}">${t}</button>`).join('')}
    </div>
    <div id="conti-corpo"><div class="vuoto">Carico…</div></div>
    <button class="fab" id="btn-spesa">＋ Spesa</button></div>`;
  $('#conti-tab').addEventListener('click', (e) => { const b = e.target.closest('[data-t]'); if (!b) return; S.contiTab = b.dataset.t; if (b.dataset.t !== 'movimenti') S.contiFiltro = null; vistaConti(); });
  $('#btn-spesa').addEventListener('click', () => menuAggiungiSpesa());
  try {
    await caricaCategorie();
    await ({ mese: contiMese, movimenti: contiMovimenti, ricorrenti: contiRicorrenti, patrimonio: contiPatrimonio, energia: contiEnergia, altro: contiAltro })[S.contiTab]();
  } catch (e) { $('#conti-corpo').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; }
}

function navMese() {
  return `<div class="nav-mese"><button class="icon-btn" data-m="-1" aria-label="Mese prima">‹</button><b>${nomeMese(S.contiMese)}</b>
    <button class="icon-btn" data-m="1" aria-label="Mese dopo" ${S.contiMese >= meseOggi() ? 'disabled' : ''}>›</button></div>`;
}
function legaNavMese(el) {
  $$('[data-m]', el).forEach((b) => b.addEventListener('click', () => { S.contiMese = spostaMese(S.contiMese, Number(b.dataset.m)); vistaConti(); }));
}

async function contiMese() {
  const r = await api(`spese/riepilogo?mese=${S.contiMese}`);
  const el = $('#conti-corpo');
  const prec = r.andamento.find((a) => a.mese === spostaMese(S.contiMese, -1));
  const diff = prec && prec.totale ? r.totale - prec.totale : null;
  const max = Math.max(1, ...r.andamento.map((a) => Math.max(a.totale, a.entrate || 0)));
  const W = 340, H = 150, bw = 20, gap = (W - 10 - bw * 12) / 11;
  const barre = r.andamento.map((a, i) => {
    const h = (a.totale / max) * (H - 36); const x = 5 + i * (bw + gap); const sel = a.mese === S.contiMese;
    const he = ((a.entrate || 0) / max) * (H - 36);
    return `<rect x="${x}" y="${H - 20 - h}" width="${bw}" height="${Math.max(h, 1)}" rx="4" fill="${sel ? 'var(--terracotta)' : 'var(--miele)'}" opacity="${sel ? 1 : .55}" data-mese="${a.mese}" style="cursor:pointer"/>
      ${a.entrate ? `<rect x="${x - 2}" y="${(H - 20 - he).toFixed(1)}" width="${bw + 4}" height="3" rx="1.5" fill="var(--salvia-scura)"/>` : ''}
      <text x="${x + bw / 2}" y="${H - 6}" text-anchor="middle" font-size="10" fill="var(--tenue)">${MESI[Number(a.mese.slice(5)) - 1][0].toUpperCase()}</text>`;
  }).join('');
  const s = r.saldo;
  let saldoTxt = '';
  if (s && Math.abs(s.differenza) >= 1) {
    const [a, b] = s.persone; const deve = s.differenza > 0 ? b : a; const avere = s.differenza > 0 ? a : b;
    saldoTxt = `<b>${esc(deve)}</b> deve <b>${euro(Math.abs(s.differenza))}</b> a <b>${esc(avere)}</b>`;
  } else if (s) saldoTxt = 'Siete in pari 🤝';
  el.innerHTML = `
    ${navMese()}
    <div class="card">
      <div class="nota" style="margin:0">Uscite</div>
      <div class="totale-grande">${euro(r.totale)}</div>
      ${diff != null ? `<div class="nota">${diff >= 0 ? '▲' : '▼'} ${euro(Math.abs(diff), 0)} rispetto a ${MESI_LUNGHI[Number(prec.mese.slice(5)) - 1]}</div>` : ''}
      <div class="chips" style="margin-top:8px">${Object.entries(r.per_persona).map(([p, v]) => `<span class="chip salvia">${esc(p)} ${euro(v, 0)}</span>`).join('')}</div>
    </div>
    ${S.contiMese === oggiISO().slice(0, 7) ? '<div id="box-prev" style="margin-top:12px"></div>' : ''}
    ${r.entrate ? `<div class="mini-stat" style="margin-top:12px">
      <div class="card"><div class="val" style="color:var(--salvia-scura)">${euro(r.entrate, 0)}</div><div class="lab">entrate</div>
        <div class="chips">${r.entrate_categorie.map((c) => `<span class="chip salvia" data-ent="${c.categoria_id}">${c.icona} ${esc(c.categoria)} ${euro(c.totale, 0)}</span>`).join('')}</div></div>
      <div class="card"><div class="val" style="color:${r.risparmio >= 0 ? 'var(--salvia-scura)' : 'var(--terracotta)'}">${r.risparmio >= 0 ? '' : '−'}${euro(Math.abs(r.risparmio), 0)}</div>
        <div class="lab">${r.risparmio >= 0 ? 'messi da parte' : 'più delle entrate'}</div>
        <div class="chips">${Object.entries(r.entrate_persona).map(([p, v]) => `<span class="chip cielo">${esc(p)} +${euro(v, 0)}</span>`).join('')}</div></div>
    </div>` : ''}
    ${r.da_controllare ? `<button class="card avviso-riga" id="vai-controllo"><span>❓</span><div><b>${r.da_controllare === 1 ? '1 spesa da controllare' : `${r.da_controllare} spese da controllare`}</b><div class="nota" style="margin:0">Scegli la categoria: l'app la ricorderà</div></div><span class="freccia">›</span></button>` : ''}
    <div class="sezione"><h2>Per categoria</h2></div>
    <div class="card" style="padding:6px 14px">${r.categorie.length ? r.categorie.map((c) => {
      const perc = c.budget ? Math.min(100, (c.totale / c.budget) * 100) : (c.totale / r.totale) * 100;
      const stato = c.budget ? (c.totale > c.budget ? 'bassa' : c.totale > c.budget * 0.8 ? 'media' : '') : '';
      return `<div class="riga-cat" data-cat="${c.categoria_id}">
        <span class="ico-cat" style="background:color-mix(in srgb, ${c.colore} 25%, transparent)">${c.icona}</span>
        <div class="info"><div class="testa-cat"><span>${esc(c.categoria)}</span><b>${euro(c.totale)}</b></div>
          <div class="barra ${stato}"><i style="width:${perc.toFixed(1)}%;${stato ? '' : `background:${c.colore}`}"></i></div>
          ${c.budget ? `<div class="nota" style="margin:3px 0 0">budget ${euro(c.budget, 0)} · ${Math.round((c.totale / c.budget) * 100)}%</div>` : ''}</div></div>`;
    }).join('') : '<div class="vuoto">Nessuna spesa in questo mese.<br>Importa un estratto conto o aggiungi una spesa.</div>'}</div>
    <div class="sezione"><h2>Ultimi 12 mesi</h2></div>
    <div class="card"><svg class="grafico" viewBox="0 0 ${W} ${H}" style="height:150px">${barre}</svg>
      <div class="legenda"><span><i style="background:var(--miele)"></i>uscite</span><span><i style="background:var(--salvia-scura);height:3px"></i>entrate</span></div></div>
    ${saldoTxt ? `<div class="sezione"><h2>Tra voi</h2></div><div class="card"><div style="font-size:17px">${saldoTxt}</div>
      <div class="nota">Ultimi 12 mesi: spese comuni divise a metà, più i giroconti tra voi. Conta solo gli estratti importati.</div></div>` : ''}
    <div class="azioni"><button class="btn" id="b-importa">📄 Importa estratto</button><button class="btn" id="b-foto">📷 Scontrino</button></div>`;
  legaNavMese(el);
  $$('[data-mese]', el).forEach((b) => b.addEventListener('click', () => { S.contiMese = b.dataset.mese; vistaConti(); }));
  $$('[data-cat], [data-ent]', el).forEach((b) => b.addEventListener('click', () => { S.contiTab = 'movimenti'; S.contiFiltro = Number(b.dataset.cat || b.dataset.ent); vistaConti(); }));
  if ($('#box-prev', el)) cardPrevisione($('#box-prev', el));
  const vc = $('#vai-controllo', el); if (vc) vc.addEventListener('click', () => { S.contiTab = 'movimenti'; S.contiFiltro = 'controllo'; vistaConti(); });
  $('#b-importa', el).addEventListener('click', importaEstratto);
  $('#b-foto', el).addEventListener('click', fotoScontrino);
}

async function contiMovimenti() {
  const f = S.contiFiltro;
  const q = f === 'controllo' ? 'da_controllare=1' : `mese=${S.contiMese}${f ? `&categoria=${f}` : ''}`;
  const lista = await api(`spese?${q}`);
  const cat = f && f !== 'controllo' ? S.categorie.find((c) => c.id === f) : null;
  const el = $('#conti-corpo');
  const perGiorno = {};
  lista.forEach((x) => (perGiorno[x.data] = perGiorno[x.data] || []).push(x));
  el.innerHTML = `
    ${f === 'controllo' ? '' : navMese()}
    ${f ? `<div class="chips" style="margin-bottom:10px"><span class="chip ${f === 'controllo' ? 'rosso' : 'salvia'}">${f === 'controllo' ? '❓ Da controllare' : `${cat?.icona || ''} ${esc(cat?.nome || '')}`}</span>
      <button class="btn piccolo" id="togli-filtro">✕ Tutte</button></div>` : ''}
    ${lista.length ? Object.entries(perGiorno).map(([g, xs]) => `
      <div class="sezione" style="margin:16px 4px 6px"><span class="nota" style="margin:0;text-transform:capitalize">${new Date(g + 'T00:00:00').toLocaleDateString('it-IT', { weekday: 'short', day: 'numeric', month: 'short' })}</span></div>
      <div class="card" style="padding:4px 12px">${xs.map((x) => `
        <div class="mov ${contata(x) || (x.entrata && x.cat_tipo === 'entrata' && !x.doppione_di) ? '' : 'spenta'}" data-spesa="${x.id}">
          <span class="ico-cat" style="background:color-mix(in srgb, ${x.colore || '#b8b2a7'} 25%, transparent)">${x.icona || '📎'}</span>
          <div class="info"><div class="nome">${esc(descrizioneBreve(x.descrizione))}</div>
            <div class="nota" style="margin:0">${esc(x.categoria || '')}${x.chi ? ` · ${esc(x.chi)}` : ''}${x.doppione_di ? ' · già contata' : x.esclusa ? ' · non contata' : ''}${x.detraibile_eff ? ' · 730' : ''}</div></div>
          <b class="${x.entrata ? 'entrata' : ''}">${x.entrata ? '+' : ''}${euro(x.importo)}</b>
        </div>`).join('')}</div>`).join('')
      : '<div class="vuoto"><div class="grande">🧾</div>Nessun movimento.</div>'}`;
  if (f !== 'controllo') legaNavMese(el);
  const tf = $('#togli-filtro', el); if (tf) tf.addEventListener('click', () => { S.contiFiltro = null; vistaConti(); });
  $$('[data-spesa]', el).forEach((r) => r.addEventListener('click', () => formSpesa(lista.find((x) => x.id === Number(r.dataset.spesa)))));
}

function sceltaCategoria(selezionata, entrata = false) {
  return `<div class="griglia-cat">${S.categorie.filter((c) => c.nome !== 'Carta di credito' && ((c.tipo === 'entrata') === entrata || c.nome === 'Trasferimenti tra noi')).map((c) =>
    `<label><input type="radio" name="categoria_id" value="${c.id}" ${c.id === selezionata ? 'checked' : ''}><span>${c.icona}<small>${esc(c.nome)}</small></span></label>`).join('')}</div>`;
}

function formSpesa(x) {
  const nuova = !x;
  const v = x || { data: oggiISO(), importo: '', descrizione: '', categoria_id: null, chi: S.persone?.[0] || '' };
  const persone = S.persone || ['Io'];
  foglio.apri(`
    <h2>${nuova ? 'Nuova spesa' : 'Spesa'}</h2>
    ${x ? `<p class="nota">${esc(x.descrizione)}</p>` : ''}
    <div class="riga">
      <div><label>Importo €</label><input id="sp-imp" type="number" inputmode="decimal" step="0.01" min="0" value="${v.importo}" style="font:650 24px var(--serif)"></div>
      <div><label>Data</label><input id="sp-data" type="date" value="${v.data}"></div>
    </div>
    <label>Descrizione</label><input id="sp-desc" value="${esc(nuova ? '' : descrizioneBreve(v.descrizione))}" placeholder="es. Divano IKEA">
    ${nuova ? `<div class="modi" id="sp-tipo" style="margin:14px 0 0"><button type="button" class="attivo" data-e="0">Uscita</button><button type="button" data-e="1">Entrata</button></div>` : ''}
    <label>Categoria</label><div id="sp-cat">${sceltaCategoria(v.categoria_id, !!v.entrata)}</div>
    <label id="sp-chi-lab">${v.entrata ? 'Di chi' : 'Chi ha pagato'}</label><div class="modi" id="sp-chi" style="margin:0">${persone.map((p) => `<button type="button" class="${p === v.chi ? 'attivo' : ''}">${esc(p)}</button>`).join('')}</div>
    <div class="interruttore"><span>Detraibile nel 730</span><input type="checkbox" id="sp-detr" ${v.detraibile_eff ? 'checked' : ''}></div>
    ${!nuova ? `<div class="interruttore"><span>Non contarla nei totali</span><input type="checkbox" id="sp-escl" ${v.esclusa ? 'checked' : ''}></div>` : ''}
    <div class="azioni">${nuova ? '<button class="btn" data-chiudi>Annulla</button>' : '<button class="btn rosso" id="sp-del">Elimina</button>'}<button class="btn primario" id="sp-ok">Salva</button></div>`);
  const el = foglio.el;
  let chi = v.chi;
  let entrata = !!v.entrata;
  const tipo = $('#sp-tipo', el);
  if (tipo) tipo.addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; entrata = b.dataset.e === '1';
    $$('#sp-tipo button', el).forEach((y) => y.classList.toggle('attivo', y === b)); $('#sp-cat', el).innerHTML = sceltaCategoria(null, entrata);
    $('#sp-chi-lab', el).textContent = entrata ? 'Di chi' : 'Chi ha pagato'; });
  $('#sp-chi', el).addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; chi = b.textContent; $$('#sp-chi button', el).forEach((y) => y.classList.toggle('attivo', y === b)); });
  if (nuova) setTimeout(() => $('#sp-imp', el).focus(), 200);
  if (!nuova && x.fonte === 'foto') api(`spese/scontrino/${x.id}`).then((r) => {
    if (!r.righe.length || r.caricato) return;
    const b = document.createElement('button'); b.className = 'btn largo'; b.style.marginTop = '12px'; b.textContent = `📦 Carica ${r.righe.length} prodotti in magazzino`;
    b.addEventListener('click', () => caricoScontrino(x.id, r.righe, x));
    $('.azioni', el)?.before(b);
  }).catch(() => {});
  $('#sp-ok', el).addEventListener('click', async () => {
    const cat = $('input[name=categoria_id]:checked', el)?.value || '';
    const dati = { importo: $('#sp-imp', el).value, data: $('#sp-data', el).value, categoria_id: cat, chi, detraibile: $('#sp-detr', el).checked };
    if (nuova || $('#sp-desc', el).value !== descrizioneBreve(v.descrizione)) dati.descrizione = $('#sp-desc', el).value;
    if (nuova) dati.entrata = entrata;
    if (!nuova) dati.esclusa = $('#sp-escl', el).checked;
    try {
      if (nuova) { await api('spese', { metodo: 'POST', dati }); toast('Spesa aggiunta'); }
      else {
        const r = await api(`spese/${x.id}`, { metodo: 'PUT', dati });
        toast(r.applicate ? `Salvato. Ho sistemato anche altre ${r.applicate} spese simili` : 'Salvato');
      }
      foglio.chiudi(); vistaConti();
    } catch (e) { errore(e); }
  });
  const del = $('#sp-del', el);
  if (del) del.addEventListener('click', async () => { if (!confirm('Eliminare questa spesa?')) return; try { await api(`spese/${x.id}`, { metodo: 'DELETE' }); foglio.chiudi(); vistaConti(); } catch (e) { errore(e); } });
}

function menuAggiungiSpesa() {
  foglio.apri(`<h2>Aggiungi</h2>
    <div class="lista" style="margin-top:12px">
      <button class="card avviso-riga" id="ag-man"><span>✍️</span><div><b>Spesa a mano</b><div class="nota" style="margin:0">Importo, categoria e chi ha pagato</div></div></button>
      <button class="card avviso-riga" id="ag-foto"><span>📷</span><div><b>Foto di scontrino o fattura</b><div class="nota" style="margin:0">La legge l'assistente AI</div></div></button>
      <button class="card avviso-riga" id="ag-imp"><span>📄</span><div><b>Estratto conto o carta (PDF)</b><div class="nota" style="margin:0">Cassa Rurale e Nexi, di chiunque in famiglia</div></div></button>
    </div>`);
  $('#ag-man').addEventListener('click', () => formSpesa(null));
  $('#ag-foto').addEventListener('click', () => { foglio.chiudi(); fotoScontrino(); });
  $('#ag-imp').addEventListener('click', () => { foglio.chiudi(); importaEstratto(); });
}

function scegliFile(accept, capture = false) {
  return new Promise((ok) => {
    const i = document.createElement('input'); i.type = 'file'; i.accept = accept; if (capture) i.capture = 'environment';
    i.onchange = () => ok(i.files[0] || null); i.click();
  });
}

async function importaEstratto() {
  const f = await scegliFile('application/pdf');
  if (!f) return;
  foglio.apri(`<h2>Importo l'estratto…</h2><div class="caricamento"><div class="pentola">📄</div><div>${esc(f.name)}</div></div>`);
  try {
    const r = await api('spese/importa', { metodo: 'POST', dati: { dati: await leggiFile(f) } });
    foglio.el.innerHTML = `<h2>Fatto ✓</h2><div class="card"><p style="margin:0"><b>${r.nuovi}</b> movimenti nuovi${r.doppi ? `, ${r.doppi} già presenti` : ''}.</p>
      <p class="nota">${r.tipo === 'nexi' ? 'Carta Nexi' : 'Conto Cassa Rurale'} di <b>${esc(r.chi || '—')}</b></p></div>
      <div class="azioni"><button class="btn primario" id="imp-ok">Vedi i movimenti</button></div>`;
    $('#imp-ok').addEventListener('click', () => { foglio.chiudi(); S.contiTab = 'mese'; vistaConti(); });
  } catch (e) { foglio.el.innerHTML = `<h2>Non ci sono riuscito</h2><div class="vuoto">${esc(e.message)}</div>`; }
}

async function fotoScontrino() {
  const f = await scegliFile('image/*,application/pdf', true);
  if (!f) return;
  foglio.apri(`<h2>Leggo lo scontrino…</h2><div class="caricamento"><div class="pentola">🧾</div><div>Un attimo</div></div>`);
  try {
    const dati = f.type === 'application/pdf' ? await leggiFile(f) : await riduciFoto(f, 1600);
    const x = await api('spese/scontrino', { metodo: 'POST', dati: { dati } });
    toast(`Letto: ${euro(x.importo)}`);
    if (x.righe?.length) caricoScontrino(x.id, x.righe, x);
    else formSpesa(x);
  } catch (e) { foglio.el.innerHTML = `<h2>Non ci sono riuscito</h2><div class="vuoto">${esc(e.message)}</div>`; }
}

async function contiRicorrenti() {
  const r = await api('spese/ricorrenti');
  const el = $('#conti-corpo');
  el.innerHTML = `
    <div class="lista">${r.ricorrenti.length ? r.ricorrenti.map((x) => `
      <div class="card prom" data-ric="${x.id}">
        <div class="ico-cat" style="width:46px;height:46px;font-size:22px">${x.icona || '🔁'}</div>
        <div class="info"><div class="nome">${esc(x.nome)}</div>
          <div class="nota" style="margin:2px 0 0">${x.importo ? euro(x.importo) + ' · ' : ''}ogni ${x.ogni_mesi === 1 ? 'mese' : x.ogni_mesi === 12 ? 'anno' : x.ogni_mesi + ' mesi'}${x.prossima ? ` · prossimo ${dataIt(x.prossima, true)}` : ''}</div></div>
        ${x.giorni != null && x.giorni <= x.avviso_giorni ? `<span class="chip miele">${x.giorni <= 0 ? 'oggi' : `tra ${x.giorni} gg`}</span>` : ''}
      </div>`).join('') : '<div class="vuoto"><div class="grande">🔁</div>Nessuna spesa ricorrente.<br>Aggiungi assicurazioni, abbonamenti e rinnovi: ti avviso prima.</div>'}</div>
    ${r.suggeriti.length ? `<div class="sezione"><h2>Suggerite</h2><span class="nota">trovate negli estratti</span></div>
      <div class="lista">${r.suggeriti.map((s, i) => `<div class="card voce"><div class="testo">${esc(s.nome)}<div class="nota" style="margin:0">${euro(s.importo)} · ${s.volte} volte · ${esc(s.categoria || '')}</div></div><button class="btn piccolo primario" data-sug="${i}">＋</button></div>`).join('')}</div>` : ''}
    <div class="azioni"><button class="btn largo" id="ric-nuova">＋ Spesa ricorrente</button></div>`;
  $$('[data-ric]', el).forEach((c) => c.addEventListener('click', () => formRicorrente(r.ricorrenti.find((x) => x.id === Number(c.dataset.ric)))));
  $$('[data-sug]', el).forEach((b) => b.addEventListener('click', () => { const s = r.suggeriti[Number(b.dataset.sug)]; formRicorrente({ nome: s.nome, importo: s.importo, ogni_mesi: 1, parole: s.parole, categoria_id: s.categoria_id, avviso_giorni: 5 }, true); }));
  $('#ric-nuova', el).addEventListener('click', () => formRicorrente(null));
}

function formRicorrente(x, daSuggerimento = false) {
  const nuova = !x?.id;
  const v = x || { nome: '', importo: '', ogni_mesi: 12, prossima: '', parole: '', categoria_id: null, avviso_giorni: 15, nota: '' };
  foglio.apri(`
    <h2>${nuova ? 'Spesa ricorrente' : esc(v.nome)}</h2>
    <label>Nome</label><input id="rc-nome" value="${esc(v.nome)}" placeholder="es. Assicurazione Kia">
    <div class="riga">
      <div><label>Importo €</label><input id="rc-imp" type="number" inputmode="decimal" step="0.01" value="${v.importo ?? ''}"></div>
      <div><label>Ogni</label><select id="rc-ogni">${[[1, 'mese'], [2, '2 mesi'], [3, '3 mesi'], [6, '6 mesi'], [12, 'anno']].map(([n, t]) => `<option value="${n}" ${Number(v.ogni_mesi) === n ? 'selected' : ''}>${t}</option>`).join('')}</select></div>
    </div>
    <div class="riga">
      <div><label>Prossimo addebito</label><input id="rc-pross" type="date" value="${esc(v.prossima || '')}"></div>
      <div><label>Avvisami giorni prima</label><input id="rc-avv" type="number" inputmode="numeric" min="0" value="${v.avviso_giorni ?? 7}"></div>
    </div>
    <label>Riconoscila negli estratti (parole)</label><input id="rc-par" value="${esc(v.parole || '')}" placeholder="es. unipol">
    <p class="nota">Quando la trovo in un estratto, sposto da sola la data del prossimo addebito.</p>
    <label>Categoria</label>${sceltaCategoria(v.categoria_id)}
    <div class="azioni">${nuova ? '<button class="btn" data-chiudi>Annulla</button>' : '<button class="btn rosso" id="rc-del">Elimina</button>'}<button class="btn primario" id="rc-ok">Salva</button></div>`);
  const el = foglio.el;
  $('#rc-ok', el).addEventListener('click', async () => {
    const dati = { nome: $('#rc-nome', el).value, importo: $('#rc-imp', el).value, ogni_mesi: $('#rc-ogni', el).value, prossima: $('#rc-pross', el).value,
      avviso_giorni: $('#rc-avv', el).value, parole: $('#rc-par', el).value, categoria_id: $('input[name=categoria_id]:checked', el)?.value || '' };
    try { await api(nuova ? 'spese/ricorrenti' : `spese/ricorrenti/${x.id}`, { metodo: nuova ? 'POST' : 'PUT', dati }); toast('Salvato'); foglio.chiudi(); vistaConti(); } catch (e) { errore(e); }
  });
  const del = $('#rc-del', el);
  if (del) del.addEventListener('click', async () => { if (!confirm(`Eliminare «${v.nome}»?`)) return; try { await api(`spese/ricorrenti/${x.id}`, { metodo: 'DELETE' }); foglio.chiudi(); vistaConti(); } catch (e) { errore(e); } });
}

async function contiEnergia() {
  const e = await api(`spese/energia?mese=${S.contiMese}`);
  const el = $('#conti-corpo');
  const kwh = (v) => (v == null ? '—' : `${fmt(Math.round(v))} kWh`);
  const fv = e.fotovoltaico, au = e.auto;
  const mancano = Object.entries(e.configurato).filter(([, v]) => !v).length;
  el.innerHTML = `
    ${navMese()}
    <div class="sezione" style="margin-top:6px"><h2>☀️ Fotovoltaico</h2></div>
    <div class="card"><div class="info-box" style="margin:0">
      <div><b>${kwh(fv.produzione)}</b><span>prodotti</span></div><div><b>${kwh(fv.autoconsumo)}</b><span>usati in casa</span></div><div><b>${fv.risparmio != null ? euro(fv.risparmio, 0) : '—'}</b><span>risparmiati</span></div></div>
      <div class="nota">Prelevati dalla rete: ${kwh(fv.prelievo)} · immessi: ${kwh(fv.immissione)}${e.prezzo_kwh ? ` · energia a ${euro(e.prezzo_kwh, 3)}/kWh` : ''}</div></div>
    <div class="sezione"><h2>🚗 Auto</h2></div>
    <div class="card"><div class="info-box" style="margin:0">
      <div><b>${au.totale ? euro(au.totale, 0) : '—'}</b><span>costo del mese</span></div><div><b>${kwh(au.ricarica_kwh)}</b><span>ricaricati a casa</span></div><div><b>${au.al_km ? euro(au.al_km, 3) : '—'}</b><span>al km</span></div></div>
      <div class="nota">Ricariche a casa ${au.costo_ricarica != null ? euro(au.costo_ricarica) : '—'} + pedaggi, parcheggi e altre spese auto ${euro(au.altre_spese)}${au.km ? ` · ${fmt(Math.round(au.km))} km` : ''}</div></div>
    <div id="box-bollette-attesa"></div>
    <div class="sezione"><h2>🧾 Bollette della luce</h2></div>
    <div class="lista">${e.bollette.length ? e.bollette.map((b) => `<div class="card">
      <div class="testa-cat"><b>${esc(b.fornitore)} ${b.periodo_dal ? `· ${dataIt(b.periodo_dal)} – ${dataIt(b.periodo_al, true)}` : ''}</b><b>${euro(b.importo)}</b></div>
      ${b.confronto ? `<p class="nota" style="color:${b.confronto.anomalia ? 'var(--terracotta)' : 'inherit'}">${b.confronto.anomalia ? '⚠️ ' : '✓ '}${esc(b.confronto.messaggio)}</p>` : `<p class="nota">${b.kwh ? `${fmt(b.kwh)} kWh in bolletta` : 'kWh non letti dalla mail'}</p>`}</div>`).join('')
      : '<div class="card"><p class="nota" style="margin:0">Le bollette arrivano dalla mail quando colleghiamo le caselle: qui le confronto con i kWh misurati dal contatore di casa.</p></div>'}</div>
    <div class="sezione"><h2>🩺 Salute dell'impianto</h2></div><div id="box-impianto"><div class="card"><p class="nota" style="margin:0">Carico…</p></div></div>
    ${mancano ? `<p class="nota" style="text-align:center;margin-top:14px">${mancano} sensori non ancora collegati (Impostazioni → App → Magazzino Casa).</p>` : ''}`;
  legaNavMese(el);
  boxImpianto($('#box-impianto', el));
  boxBolletteAttesa($('#box-bollette-attesa', el), el);
}

async function boxBolletteAttesa(box, el) {
  try {
    const tutte = await api('spese/bollette');
    const attesa = tutte.filter((b) => !b.confermata);
    const anni = tutte.filter((b) => b.confermata && b.anno);
    box.innerHTML = (attesa.length ? `<div class="sezione"><h2>⏳ Bollette da confermare</h2></div><div class="lista">${attesa.map((b) => `<div class="card" data-bid="${b.id}">
      <div class="testa-cat"><b>${esc(b.fornitore)}${b.scadenza ? ` · scade ${dataIt(b.scadenza, true)}` : ''}</b><b>${euro(b.importo)}</b></div>
      ${b.anno ? `<p class="nota" style="color:${b.anno.anomalia ? 'var(--terracotta)' : 'inherit'}">${b.anno.anomalia ? '⚠️ ' : ''}${esc(b.anno.messaggio)}</p>` : ''}
      <p class="nota">Le prime 3 bollette di ogni fornitore vanno controllate; poi si registrano da sole.</p>
      <div class="azioni"><button class="btn" data-ok>✓ Giusta</button><button class="btn sec" data-no>Scarta</button></div></div>`).join('')}</div>` : '')
      + (anni.length ? `<div class="sezione"><h2>📆 Rispetto all'anno scorso</h2></div><div class="lista">${anni.slice(0, 5).map((b) => `<div class="card">
      <div class="testa-cat"><b>${esc(b.fornitore)}</b><b>${euro(b.importo)}</b></div>
      <p class="nota" style="color:${b.anno.anomalia ? 'var(--terracotta)' : 'inherit'}">${b.anno.anomalia ? '⚠️ ' : ''}${esc(b.anno.messaggio)}</p></div>`).join('')}</div>` : '');
    box.querySelectorAll('[data-bid]').forEach((c) => {
      const id = c.dataset.bid;
      c.querySelector('[data-ok]').onclick = async () => { try { await api(`spese/bollette/${id}/conferma`, { metodo: 'POST', dati: {} }); toast('Bolletta registrata'); contiEnergia(); } catch (e) { toast(e.message, true); } };
      c.querySelector('[data-no]').onclick = async () => { try { await api(`spese/bollette/${id}`, { metodo: 'DELETE' }); toast('Bolletta scartata'); contiEnergia(); } catch (e) { toast(e.message, true); } };
    });
  } catch (e) { box.innerHTML = ''; }
}

async function boxImpianto(box) {
  try {
    const r = await api('impianto');
    const righe = r.fv.map((f) => {
      const giorni = Object.entries(f.storia).slice(-7);
      if (!giorni.length) return `<div class="riga-prev"><b>${esc(f.nome)}</b><span>primo controllo stasera alle 21</span><b></b></div>`;
      const barre = giorni.map(([g, [reale, prev]]) => { const p = prev ? Math.min(150, Math.round((reale / prev) * 100)) : null;
        return `<div class="barra-g" title="${dataIt(g)}: ${fmt(reale)} di ${fmt(prev)} kWh"><span style="height:${p == null ? 0 : Math.max(4, p / 1.5)}px;background:${p != null && p < 70 ? 'var(--terracotta)' : 'var(--salvia)'}"></span><small>${new Date(g + 'T12:00').toLocaleDateString('it-IT', { weekday: 'narrow' })}</small></div>`; }).join('');
      const [ur, up] = giorni[giorni.length - 1][1];
      return `<div class="impianto-fv"><div><b>${esc(f.nome)}</b><div class="nota" style="margin:0">ieri/oggi ${fmt(ur)} kWh su ${fmt(up)} previsti</div></div><div class="barre">${barre}</div></div>`;
    }).join('');
    const notti = Object.entries(r.pozzo_notti || {}).slice(-7);
    box.innerHTML = `<div class="card">${righe || '<p class="nota" style="margin:0">Collega i sensori del fotovoltaico nell\'opzione fv_confronto.</p>'}
      ${r.batteria_max_oggi != null ? `<p class="nota">🔋 Carica massima della batteria oggi: <b>${fmt(r.batteria_max_oggi)}%</b></p>` : ''}
      ${notti.length ? `<p class="nota">💧 Pompa di notte (1–5): ${notti.map(([g, v]) => `${new Date(g + 'T12:00').toLocaleDateString('it-IT', { weekday: 'short' })} ${Math.round(v * 1000)} Wh`).join(' · ')}</p>` : ''}
      <p class="nota">Avviso se il fotovoltaico rende sotto il 70% della previsione per 3 giorni, se la batteria non si carica in una giornata di sole, se la pompa lavora di notte o si accende troppe volte.</p></div>`;
  } catch (e) { box.innerHTML = ''; }
}

async function contiPatrimonio() {
  const p = await api('patrimonio');
  const el = $('#conti-corpo');
  const st = p.storico;
  const grafico = st.length > 1 ? (() => {
    const W = 340, H = 90, vs = st.map((x) => x.netto), mn = Math.min(...vs), mx = Math.max(...vs);
    const x = (i) => 10 + (i / (st.length - 1)) * (W - 20), y = (v) => H - 12 - ((v - mn) / (mx - mn || 1)) * (H - 24);
    return `<svg viewBox="0 0 ${W} ${H}" class="grafico-netto"><path d="${vs.map((v, i) => `${i ? 'L' : 'M'}${x(i)},${y(v)}`).join(' ')}" fill="none" stroke="var(--salvia-scura)" stroke-width="2"/>
      ${vs.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="3" fill="var(--salvia-scura)"/>`).join('')}</svg>`;
  })() : '';
  el.innerHTML = `
    <div class="card previsione">
      <div class="nota" style="margin:0">Patrimonio netto</div>
      <div class="totale-grande" style="color:${p.netto < 0 ? 'var(--terracotta)' : 'var(--salvia-scura)'}">${euro(p.netto)}</div>
      ${grafico}
      <div class="riga-prev"><b>Conti</b><span>${p.conti.map((c) => `${esc(c.chi)} al ${dataIt(c.saldo_data)}`).join(' · ') || 'importa un estratto conto'}</span><b>${euro(p.totale_conti, 0)}</b></div>
      ${p.conti.map((c) => `<div class="riga-prev sotto"><span>${esc(c.chi)}</span><span></span><span>${euro(c.saldo, 0)}</span></div>`).join('')}
      <div class="riga-prev"><b>Mutui e prestiti</b><span>${p.rate_mese ? `rate ${euro(p.rate_mese, 0)}/mese` : ''}</span><b>− ${euro(p.totale_debiti, 0)}</b></div>
    </div>
    <div class="sezione"><h2>Mutui e prestiti</h2><button class="link" id="db-nuovo">＋ Aggiungi</button></div>
    <div class="lista">${p.debiti.map((d) => `<button class="card riga-semplice" data-deb="${d.id}" style="width:100%;text-align:left;border:0;font:inherit;color:inherit"><div><b>${esc(d.nome)}</b><div class="nota" style="margin:0">${d.rata ? `rata ${euro(d.rata)}` : ''}${d.fine ? ` · fino al ${dataIt(d.fine)}` : ''} · aggiornato al ${dataIt(d.aggiornato)}</div></div><b>${euro(d.residuo, 0)}</b></button>`).join('') || '<p class="nota">Nessun debito inserito. Aggiorna il residuo ogni tanto, per esempio quando arriva il piano di ammortamento.</p>'}</div>
    <div class="sezione"><h2>⏱️ Straordinari ${new Date().getFullYear()}</h2></div>
    <div class="card"><div class="totale-grande" style="font-size:26px">${euro(p.straordinari.anno)}</div>
      ${Object.entries(p.straordinari.per_persona).map(([chi, v]) => `<div class="riga-prev sotto"><span>${esc(chi)}</span><span></span><span>${euro(v, 0)}</span></div>`).join('')}
      ${Object.keys(p.straordinari.per_mese).length ? `<div class="chips" style="margin-top:8px">${Object.entries(p.straordinari.per_mese).map(([m, v]) => `<span class="chip">${new Date(m + '-15').toLocaleDateString('it-IT', { month: 'short' })} ${euro(v, 0)}</span>`).join('')}</div>` : '<p class="nota">Gli straordinari si riconoscono dagli estratti conto (categoria Straordinari): puoi anche segnarli a mano come entrata.</p>'}
    </div>`;
  const form = (d) => {
    foglio.apri(`<h2>${d ? esc(d.nome) : 'Nuovo mutuo o prestito'}</h2>
      <label>Nome</label><input id="db-n" value="${esc(d?.nome || '')}" placeholder="es. Mutuo casa">
      <div class="riga"><div><label>Debito residuo (€)</label><input id="db-r" type="number" inputmode="decimal" step="0.01" value="${d?.residuo ?? ''}"></div><div><label>Rata mensile (€)</label><input id="db-ra" type="number" inputmode="decimal" step="0.01" value="${d?.rata ?? ''}"></div></div>
      <label>Ultima rata</label><input id="db-f" type="date" value="${esc(d?.fine || '')}">
      <div class="azioni">${d ? '<button class="btn rosso" id="db-del">Elimina</button>' : '<button class="btn" data-chiudi>Annulla</button>'}<button class="btn primario" id="db-ok">Salva</button></div>`);
    $('#db-ok').addEventListener('click', async () => { try { await api(d ? `debiti/${d.id}` : 'debiti', { metodo: d ? 'PUT' : 'POST', dati: { nome: $('#db-n').value, residuo: $('#db-r').value, rata: $('#db-ra').value, fine: $('#db-f').value } }); foglio.chiudi(); contiPatrimonio(); } catch (e) { errore(e); } });
    if (d) $('#db-del').addEventListener('click', async () => { if (!confirm('Eliminare?')) return; try { await api(`debiti/${d.id}`, { metodo: 'DELETE' }); foglio.chiudi(); contiPatrimonio(); } catch (e) { errore(e); } });
  };
  $('#db-nuovo', el).addEventListener('click', () => form(null));
  $$('[data-deb]', el).forEach((b) => b.addEventListener('click', () => form(p.debiti.find((d) => d.id === Number(b.dataset.deb)))));
}

async function contiAltro() {
  const anno = new Date().getFullYear();
  const [d, d0] = await Promise.all([api(`spese/detraibili?anno=${anno}`), api(`spese/detraibili?anno=${anno - 1}`)]);
  const el = $('#conti-corpo');
  const blocco730 = (x) => `<div class="card"><div class="testa-cat"><b>Anno ${x.anno}</b><b>${euro(x.totale)}</b></div>
    <div class="nota">${x.righe.length} spese segnate come detraibili</div>
    ${x.righe.slice(0, 6).map((r) => `<div class="testa-cat nota" style="margin:2px 0"><span>${dataIt(r.data)} · ${esc(descrizioneBreve(r.descrizione))}</span><span>${euro(r.importo)}</span></div>`).join('')}
    <div class="azioni"><a class="btn piccolo" href="api/spese/detraibili?anno=${x.anno}&formato=csv" download>⬇️ Scarica elenco (CSV)</a></div></div>`;
  el.innerHTML = `
    <div class="sezione" style="margin-top:6px"><h2>Spese per il 730</h2></div>
    <div class="lista">${blocco730(d)}${d0.righe.length ? blocco730(d0) : ''}</div>
    <p class="nota">Salute, scuola, assicurazioni e lavori in casa sono detraibili di default; puoi cambiarlo su ogni spesa.</p>
    <div class="sezione"><h2>Categorie e budget</h2></div>
    <div class="card" style="padding:4px 12px">${S.categorie.filter((c) => !c.esclusa && c.tipo !== 'entrata').map((c) => `
      <div class="mov" data-modcat="${c.id}"><span class="ico-cat" style="background:color-mix(in srgb, ${c.colore} 25%, transparent)">${c.icona}</span>
        <div class="info"><div class="nome">${esc(c.nome)}</div><div class="nota" style="margin:0">${c.budget ? `budget ${euro(c.budget, 0)} al mese` : 'nessun budget'}${c.detraibile ? ' · 730' : ''}</div></div><span class="nota">›</span></div>`).join('')}</div>`;
  $$('[data-modcat]', el).forEach((r) => r.addEventListener('click', () => formCategoria(S.categorie.find((c) => c.id === Number(r.dataset.modcat)))));
}

function formCategoria(c) {
  foglio.apri(`<h2>${c.icona} ${esc(c.nome)}</h2>
    <label>Budget mensile €</label><input id="ct-bud" type="number" inputmode="decimal" min="0" step="1" value="${c.budget ?? ''}" placeholder="nessuno">
    <p class="nota">Ti avviso quando arrivi all'80% e al 100%.</p>
    <div class="interruttore"><span>Detraibile nel 730</span><input type="checkbox" id="ct-detr" ${c.detraibile ? 'checked' : ''}></div>
    <div class="azioni"><button class="btn" data-chiudi>Annulla</button><button class="btn primario" id="ct-ok">Salva</button></div>`);
  $('#ct-ok').addEventListener('click', async () => {
    try { S.categorie = await api(`spese/categorie/${c.id}`, { metodo: 'PUT', dati: { budget: $('#ct-bud').value, detraibile: $('#ct-detr').checked } }); toast('Salvato'); foglio.chiudi(); vistaConti(); } catch (e) { errore(e); }
  });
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


/* ===== scontrino → magazzino ===== */
async function caricoScontrino(sid, righe, spesa) {
  if (!S.prodotti) await caricaProdotti();
  const mags = S.stato.magazzini;
  const prodotti = (S.prodotti || []).slice().sort((a, b) => a.nome.localeCompare(b.nome, 'it'));
  const opzProd = (sel) => `<option value="">＋ Nuovo prodotto</option>${prodotti.map((p) => `<option value="${p.id}" ${p.id === sel ? 'selected' : ''}>${esc(p.nome)}</option>`).join('')}`;
  foglio.apri(`<h2>Carica in magazzino</h2>
    <p class="nota" style="margin-top:0">${esc(spesa?.descrizione || '')} · ${euro(spesa?.importo || 0)}. Controlla gli abbinamenti: la prossima volta li ricordo.</p>
    <div id="sc-righe">${righe.map((r, i) => `
      <div class="riga-scontrino ${r.ignora ? 'ignorata' : ''}" data-i="${i}">
        <div class="testa"><label class="spunta"><input type="checkbox" ${r.ignora ? '' : 'checked'} data-usa><span></span></label>
          <div class="desc"><b>${esc(r.descrizione)}</b><span class="nota">${fmt(r.quantita)} × ${r.prezzo_unit != null ? euro(r.prezzo_unit) : '—'}${r.prodotto_id && !r.sicuro ? ' · da controllare' : ''}</span>
            ${r.garanzia ? '<label class="gar"><input type="checkbox" data-gar checked> 🧾 Aggiungi alle garanzie</label>' : ''}</div></div>
        <div class="corpo-riga">
          <select data-prod>${opzProd(r.prodotto_id)}</select>
          <div class="nuovo" ${r.prodotto_id ? 'hidden' : ''}>
            <input data-nome value="${esc(r.nome_nuovo || r.descrizione)}" placeholder="Nome del prodotto">
            <select data-mag>${mags.map((m) => `<option value="${m.id}" ${m.id === r.magazzino_id ? 'selected' : ''}>${m.icona} ${esc(m.nome)}</option>`).join('')}</select>
          </div>
          <div class="riga"><div><input data-q type="number" inputmode="decimal" step="any" min="0" value="${r.quantita}" aria-label="Quantità"></div>
            <div><input data-scad type="number" inputmode="numeric" min="0" placeholder="scade tra… gg" value="${r.scadenza_giorni ?? ''}" aria-label="Giorni alla scadenza"></div></div>
        </div>
      </div>`).join('')}</div>
    <div class="azioni"><button class="btn" data-chiudi>Non ora</button><button class="btn primario" id="sc-ok">Carica</button></div>`);
  const el = foglio.el;
  $$('.riga-scontrino', el).forEach((riga) => {
    $('[data-prod]', riga).addEventListener('change', (e) => { $('.nuovo', riga).hidden = !!e.target.value; });
    $('[data-usa]', riga).addEventListener('change', (e) => riga.classList.toggle('ignorata', !e.target.checked));
  });
  $('#sc-ok', el).addEventListener('click', async () => {
    const dati = $$('.riga-scontrino', el).map((riga) => {
      const r = righe[Number(riga.dataset.i)];
      const usa = $('[data-usa]', riga).checked;
      return { descrizione: r.descrizione, ignora: !usa, prodotto_id: $('[data-prod]', riga).value || null, nome_nuovo: $('[data-nome]', riga).value,
        magazzino_id: $('[data-mag]', riga).value, quantita: $('[data-q]', riga).value, prezzo_unit: r.prezzo_unit, scadenza_giorni: $('[data-scad]', riga).value || null,
        garanzia: !!$('[data-gar]', riga)?.checked, prezzo_totale: r.prezzo_totale };
    });
    try {
      const r = await api(`spese/scontrino/${sid}/carica`, { metodo: 'POST', dati: { righe: dati } });
      foglio.chiudi(); toast(`Caricati ${r.caricati} prodotti${r.creati ? `, ${r.creati} nuovi` : ''}${r.garanzie ? ` · ${r.garanzie} garanzie` : ''}`);
      await caricaProdotti(); if (S.vista === 'home') vistaHome();
    } catch (e) { errore(e); }
  });
}

/* ===== menu della settimana ===== */
async function apriMenuSettimana(rigenera = false) {
  foglio.apri(`<h2>Le cene della settimana</h2><div class="caricamento"><div class="pentola">🍽️</div><div>${rigenera ? 'Preparo le cene…' : 'Carico…'}</div></div>`);
  try {
    let r = await api('menu', rigenera ? { metodo: 'POST' } : undefined);
    if (!r.menu && !rigenera) { r = await api('menu', { metodo: 'POST' }); }
    const m = r.menu;
    const oggi = oggiISO();
    foglio.el.innerHTML = `<h2>Le cene della settimana</h2>
      <p class="nota" style="margin-top:0">Dal ${dataIt(m.dal)} al ${dataIt(m.al)} · pensate su cosa c'è in casa e sul pranzo dell'asilo.</p>
      <div class="lista">${m.cene.map((c) => `<div class="card cena ${c.data === oggi ? 'is-oggi' : ''} ${c.data < oggi ? 'passata' : ''}">
        <div class="giorno">${c.data ? new Date(c.data + 'T12:00').toLocaleDateString('it-IT', { weekday: 'short', day: 'numeric' }) : ''}</div>
        <div class="corpo"><b>${esc(c.piatto)}</b>${c.note ? `<div class="nota" style="margin:2px 0 0">${esc(c.note)}</div>` : ''}
          ${m.asilo?.[c.data] ? `<div class="nota" style="margin:2px 0 0">🏫 a pranzo: ${esc(m.asilo[c.data])}</div>` : ''}
          ${c.da_comprare?.length ? `<div class="chips" style="margin-top:4px">${c.da_comprare.map((x) => `<span class="chip miele">🛒 ${esc(x)}</span>`).join('')}</div>` : ''}</div></div>`).join('')}</div>
      <div class="azioni"><button class="btn" id="mn-rig">↻ Rifai</button>${r.da_comprare.length ? `<button class="btn primario" id="mn-spesa">🛒 ${r.da_comprare.length} in spesa</button>` : ''}</div>`;
    $('#mn-rig', foglio.el).addEventListener('click', () => apriMenuSettimana(true));
    const b = $('#mn-spesa', foglio.el);
    if (b) b.addEventListener('click', async () => { b.disabled = true; try { const x = await api('menu/spesa', { metodo: 'POST' }); toast(`Aggiunte ${x.aggiunte} voci alla spesa`); } catch (e) { errore(e); b.disabled = false; } });
  } catch (e) { foglio.el.innerHTML = `<h2>Le cene della settimana</h2><div class="vuoto">${esc(e.message)}</div>`; }
}

/* ===== previsione di fine mese ===== */
async function cardPrevisione(box) {
  try {
    const p = await api('spese/previsione');
    if (!p.conti.length) { box.innerHTML = `<div class="card"><div class="nota" style="margin:0">Previsione di fine mese</div><p class="nota">Importa un estratto conto Cassa Rurale (PDF): da lì parte la stima del saldo a fine mese.</p></div>`; return; }
    box.innerHTML = `<div class="card previsione">
      <div class="nota" style="margin:0">Saldo previsto al ${dataIt(p.fine_mese)}</div>
      <div class="totale-grande" style="color:${p.totale_previsto < 0 ? 'var(--terracotta)' : 'var(--salvia-scura)'}">${euro(p.totale_previsto)}</div>
      ${p.conti.map((c) => `<div class="riga-prev"><b>${esc(c.chi)}</b><span>${euro(c.saldo, 0)} al ${dataIt(c.saldo_data)} ${c.entrate_attese ? `+ ${euro(c.entrate_attese, 0)} entrate` : ''} − ${euro(c.uscite_attese, 0)} spese</span><b>${euro(c.previsto, 0)}</b></div>
        ${c.vecchio ? `<p class="chip miele">L'ultimo estratto di ${esc(c.chi)} è del ${dataIt(c.saldo_data)}: importane uno più recente per una stima migliore.</p>` : ''}`).join('')}
      ${p.ricorrenti.length ? `<div class="nota" style="margin:10px 0 2px">In arrivo entro fine mese</div><div class="chips">${p.ricorrenti.map((r) => `<span class="chip">${r.icona || '🔁'} ${esc(r.nome)}${r.importo ? ` ${euro(r.importo, 0)}` : ''}</span>`).join('')}</div>` : ''}
      <p class="nota">Stima: spesa media al giorno degli ultimi 3 mesi e stipendi al giorno solito.</p></div>`;
  } catch (e) { box.innerHTML = ''; }
}


/* ===== garanzie e manuali ===== */
async function preparaAllegato(f) {
  if (f.type === 'application/pdf') return leggiFile(f);
  const url = URL.createObjectURL(f);
  const img = await new Promise((ok, ko) => { const i = new Image(); i.onload = () => ok(i); i.onerror = ko; i.src = url; });
  const k = Math.min(1, 2000 / Math.max(img.width, img.height));
  const c = document.createElement('canvas'); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
  c.getContext('2d').drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(url);
  return c.toDataURL('image/jpeg', 0.85);
}
async function vistaGaranzie() {
  intestazione({ titolo: 'Garanzie e manuali', sopra: 'Oggetti di casa', indietro: true });
  let xs;
  try { xs = await api('garanzie'); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  const attive = xs.filter((g) => !g.archiviata), arch = xs.filter((g) => g.archiviata);
  const riga = (g) => `<button class="card riga-farmaco" data-g="${g.id}">
      <div class="ico">${g.manuale ? '📘' : '🧾'}</div>
      <div class="corpo"><b>${esc(g.oggetto)}</b>${g.marca || g.modello ? `<div class="nota" style="margin:0">${esc([g.marca, g.modello].filter(Boolean).join(' '))}</div>` : ''}
        <div class="chips">${g.giorni < 0 ? '<span class="chip">garanzia scaduta</span>' : `<span class="chip ${g.giorni <= 60 ? 'miele' : 'salvia'}">garanzia fino al ${dataIt(g.scade, true)}</span>`}
          ${g.scontrino ? '<span class="chip">scontrino</span>' : '<span class="chip miele">manca lo scontrino</span>'}${g.manuale ? '<span class="chip">manuale</span>' : ''}</div></div></button>`;
  $('#main').innerHTML = `<div class="dentro">
    <div class="lista">${attive.length ? attive.map(riga).join('') : '<div class="vuoto"><div class="grande">🧾</div><p>Fotografa lo scontrino quando compri un elettrodomestico o un oggetto importante: ti avviso 60 giorni prima che scada la garanzia.</p></div>'}</div>
    ${arch.length ? `<details class="storico"><summary>Archiviate (${arch.length})</summary><div class="lista">${arch.map(riga).join('')}</div></details>` : ''}
    <p class="nota" style="text-align:center">Per i consumatori la garanzia legale in Italia è di 2 anni: se il venditore ne offre di più, cambia la durata.</p>
    <button class="fab" id="gar-nuova">＋ Oggetto</button></div>`;
  $('#gar-nuova').addEventListener('click', () => formGaranzia(null));
  $$('[data-g]').forEach((b) => b.addEventListener('click', () => formGaranzia(xs.find((g) => g.id === Number(b.dataset.g)))));
}
function formGaranzia(g) {
  const nuova = !g;
  const v = g || { oggetto: '', marca: '', modello: '', negozio: '', acquisto: oggiISO(), mesi: 24, prezzo: '', nota: '', archiviata: 0 };
  const allegato = (campo, etichetta) => `<div class="allegato"><span>${etichetta}</span>${v[campo] ? `<a href="garanzie/${v[campo]}" target="_blank" rel="noopener">Apri</a>` : '<span class="nota" style="margin:0">nessuno</span>'}
      <label class="btn piccolo">${v[campo] ? 'Sostituisci' : 'Aggiungi'}<input type="file" accept="image/*,application/pdf" data-file="${campo}" hidden></label><span class="nota" data-stato="${campo}" style="margin:0"></span></div>`;
  foglio.apri(`<h2>${nuova ? 'Nuovo oggetto' : esc(v.oggetto)}</h2>
    <label>Cos'è</label><input id="g-o" value="${esc(v.oggetto)}" placeholder="es. Lavatrice">
    <div class="riga"><div><label>Marca</label><input id="g-ma" value="${esc(v.marca || '')}"></div><div><label>Modello</label><input id="g-mo" value="${esc(v.modello || '')}"></div></div>
    <div class="riga"><div><label>Acquistato il</label><input id="g-a" type="date" value="${esc(v.acquisto)}"></div><div><label>Garanzia (mesi)</label><input id="g-m" type="number" inputmode="numeric" min="1" value="${v.mesi}"></div></div>
    <div class="riga"><div><label>Negozio</label><input id="g-n" value="${esc(v.negozio || '')}"></div><div><label>Prezzo (€)</label><input id="g-p" type="number" inputmode="decimal" step="0.01" value="${v.prezzo ?? ''}"></div></div>
    <label>Nota</label><input id="g-no" value="${esc(v.nota || '')}" placeholder="es. estensione di garanzia, codice assistenza">
    ${allegato('scontrino', '🧾 Scontrino')}${allegato('manuale', '📘 Manuale')}
    ${!nuova ? `<label class="interruttore"><span>Archivia (non ce l'ho più)</span><input type="checkbox" id="g-arch" ${v.archiviata ? 'checked' : ''}></label>` : ''}
    <div class="azioni">${nuova ? '<button class="btn" data-chiudi>Annulla</button>' : '<button class="btn rosso" id="g-del">Elimina</button>'}<button class="btn primario" id="g-ok">Salva</button></div>`);
  const file = {};
  $$('[data-file]', foglio.el).forEach((i) => i.addEventListener('change', async () => {
    const f = i.files[0]; if (!f) return;
    $(`[data-stato="${i.dataset.file}"]`, foglio.el).textContent = 'preparo…';
    try { file[i.dataset.file] = await preparaAllegato(f); $(`[data-stato="${i.dataset.file}"]`, foglio.el).textContent = `✓ ${f.name}`; } catch (e) { errore(e); }
  }));
  $('#g-ok', foglio.el).addEventListener('click', async () => {
    const dati = { oggetto: $('#g-o').value, marca: $('#g-ma').value, modello: $('#g-mo').value, acquisto: $('#g-a').value, mesi: $('#g-m').value,
      negozio: $('#g-n').value, prezzo: $('#g-p').value, nota: $('#g-no').value, archiviata: $('#g-arch')?.checked || false,
      scontrino_dati: file.scontrino, manuale_dati: file.manuale };
    try { await api(nuova ? 'garanzie' : `garanzie/${g.id}`, { metodo: nuova ? 'POST' : 'PUT', dati }); toast('Salvato'); foglio.chiudi(); vistaGaranzie(); } catch (e) { errore(e); }
  });
  if (!nuova) $('#g-del', foglio.el).addEventListener('click', async () => { if (!confirm(`Eliminare «${v.oggetto}» con i suoi allegati?`)) return; try { await api(`garanzie/${g.id}`, { metodo: 'DELETE' }); foglio.chiudi(); vistaGaranzie(); } catch (e) { errore(e); } });
}
