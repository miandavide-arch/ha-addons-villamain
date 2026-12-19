'use strict';

/* ================= utilità ================= */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const euro = (n, dec = 2) => (n == null ? '' : '€ ' + Number(n).toLocaleString('it-IT', { minimumFractionDigits: dec, maximumFractionDigits: dec }));
const oggiISO = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
const isoDi = (d) => { const x = new Date(d); x.setMinutes(x.getMinutes() - x.getTimezoneOffset()); return x.toISOString().slice(0, 10); };
const dataIt = (s, op = { day: 'numeric', month: 'short' }) => new Date(s + 'T00:00:00').toLocaleDateString('it-IT', op);
const durata = (m) => { const h = Math.floor(m / 60), mm = m % 60; return h ? `${h} h${mm ? ` ${String(mm).padStart(2, '0')}` : ''}` : `${mm} min`; };
const GIORNI = ['Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab', 'Dom'];
const MESI = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre'];
const ICONA = { indietro: '<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg>' };
const EMOJI_PIATTI = ['🍝', '🍗', '🥕', '🍎', '🥖', '🥛'];

async function api(percorso, { metodo = 'GET', dati } = {}) {
  const r = await fetch('api/' + percorso, { method: metodo, headers: dati ? { 'Content-Type': 'application/json' } : {}, body: dati ? JSON.stringify(dati) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.errore || `Errore ${r.status}`);
  return j;
}
let toastTimer;
function toast(msg, err = false) {
  const t = $('#toast'); t.textContent = msg; t.className = 'toast' + (err ? ' errore' : ''); t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.hidden = true), err ? 4500 : 2400);
}
const errore = (e) => toast(e.message || String(e), true);
const vibra = () => navigator.vibrate && navigator.vibrate(20);

const foglio = {
  apri(html, onChiudi) { $('#foglio-contenuto').innerHTML = html; $('#foglio').hidden = false; $('.foglio-corpo').scrollTop = 0; document.body.style.overflow = 'hidden'; this.onChiudi = onChiudi; },
  chiudi() { if ($('#foglio').hidden) return; $('#foglio').hidden = true; document.body.style.overflow = ''; const cb = this.onChiudi; this.onChiudi = null; if (cb) cb(); },
  get el() { return $('#foglio-contenuto'); },
};
document.addEventListener('click', (e) => { if (e.target.matches('[data-chiudi]')) foglio.chiudi(); });

function intestazione({ titolo, sopra = '', azione = '' }) {
  $('#top').innerHTML = `<div class="titoli">${sopra ? `<div class="sopra">${esc(sopra)}</div>` : ''}<h1>${titolo}</h1></div>${azione}`;
}

const S = { vista: 'oggi', stato: null, settimana: oggiISO(), mese: oggiISO().slice(0, 7) };
function vai(v) {
  S.vista = v;
  $$('.tabbar button').forEach((b) => b.classList.toggle('attivo', b.dataset.vista === v));
  window.scrollTo(0, 0);
  ({ oggi: vistaOggi, asilo: vistaAsilo, babysitter: vistaBabysitter, pediatra: vistaPediatra, scadenze: vistaScadenze })[v]();
}
$$('.tabbar button').forEach((b) => b.addEventListener('click', () => vai(b.dataset.vista)));
function badge(id, n) { const b = $(id); b.textContent = n; b.hidden = !n; }

/* ================= menu ================= */
function htmlMenu(m, quando) {
  if (m.stato === 'weekend') return `<div class="chiuso"><div class="grande">🛝</div>${quando} è weekend: asilo chiuso</div>`;
  if (m.stato === 'chiuso') return `<div class="chiuso"><div class="grande">🏫</div>Asilo chiuso: <b>${esc(m.motivo)}</b></div>`;
  if (m.stato === 'manca') return `<div class="chiuso"><div class="grande">📄</div>Menu non ancora caricato.<br><button class="btn piccolo primario" style="margin-top:10px" data-vai-asilo>Carica il menu</button></div>`;
  return `<ul class="piatti">${m.piatti.map((p, i) => `<li data-e="${EMOJI_PIATTI[Math.min(i, EMOJI_PIATTI.length - 1)]}">${esc(p)}</li>`).join('')}</ul>
    ${m.merenda ? `<div class="merenda">🧃 Merenda: ${esc(m.merenda)}</div>` : ''}`;
}
function bimbi() { return `<div class="bimbi">${(S.stato.bambini || []).map((b) => `<span title="${esc(b)}">${esc(b[0])}</span>`).join('')}</div>`; }

/* ================= OGGI ================= */
function saluto() { const h = new Date().getHours(); return h < 6 ? 'Buonanotte' : h < 13 ? 'Buongiorno' : h < 18 ? 'Buon pomeriggio' : 'Buonasera'; }

async function vistaOggi() {
  intestazione({ titolo: `${saluto()} 🧸`, sopra: new Date().toLocaleDateString('it-IT', { weekday: 'long', day: 'numeric', month: 'long' }).replace(/^./, (c) => c.toUpperCase()) });
  let d;
  try { d = await api('oggi'); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  const daPagare = d.babysitter.reduce((a, b) => a + b.da_pagare, 0);
  badge('#badge-bs', d.babysitter.filter((b) => b.da_pagare).length);
  badge('#badge-scad', d.scadenze.filter((s) => s.giorni <= 7).length);
  badge('#badge-asilo', d.domani.avvisi.length);
  const avvisi = (xs) => xs.length ? `<div class="chips" style="margin-top:10px">${xs.map((a) => `<span class="chip miele">🎒 ${esc(a.testo)}${a.bambino ? ` · ${esc(a.bambino)}` : ''}</span>`).join('')}</div>` : '';
  $('#main').innerHTML = `<div class="dentro">
    <div class="card menu-card">
      <div style="display:flex;align-items:center"><div><div class="quando">Oggi all'asilo</div><h3>A tavola</h3></div>${bimbi()}</div>
      ${htmlMenu(d.oggi, 'Oggi')}${avvisi(d.oggi.avvisi)}
    </div>
    <div class="card domani"><div class="quando">Domani</div><p>${esc(d.domani.stato === 'aperto' ? d.domani.piatti.join(' · ') : d.domani.frase)}</p>${avvisi(d.domani.avvisi)}</div>
    ${d.attivita_oggi.length || d.attivita_domani.length ? `<div class="sezione"><h2>Attività</h2><button class="link" data-vai-att>Tutte ›</button></div>
      <div class="card" style="padding:6px 14px"><table class="tabella">
        ${d.attivita_oggi.map((a) => `<tr><td>Oggi ${a.ora_inizio || ''}</td><td>${esc(a.titolo)}${a.bambini ? ` · ${esc(a.bambini)}` : ''}${a.porta || a.ritira ? `<div class="nota" style="margin:0">${a.porta ? `porta ${esc(a.porta)}` : ''}${a.porta && a.ritira ? ' · ' : ''}${a.ritira ? `ritira ${esc(a.ritira)}` : ''}</div>` : ''}</td></tr>`).join('')}
        ${d.attivita_domani.map((a) => `<tr><td>Domani ${a.ora_inizio || ''}</td><td>${esc(a.titolo)}${a.bambini ? ` · ${esc(a.bambini)}` : ''}</td></tr>`).join('')}
      </table></div>` : ''}
    ${d.compleanni.length ? `<div class="sezione"><h2>Compleanni</h2><button class="link" data-vai-comp>Tutti ›</button></div>
      <div class="chips">${d.compleanni.map((c) => `<span class="chip ${c.giorni === 0 ? 'salvia' : 'miele'}">🎂 ${esc(c.nome)} ${c.giorni === 0 ? 'oggi' : c.giorni === 1 ? 'domani' : `tra ${c.giorni} gg`}${c.anni ? ` · ${c.anni} anni` : ''}</span>`).join('')}</div>` : ''}
    <div class="alexa-nota"><span>🗣️</span><span>Chiedi ad Alexa: <b>«cosa mangiano oggi all'asilo?»</b> oppure <b>«… domani?»</b></span></div>

    <div class="sezione"><h2>Babysitter</h2><button class="link" data-vai="babysitter">Calendario ›</button></div>
    ${formVeloce()}
    <div class="lista" style="margin-top:10px">${d.babysitter.length ? d.babysitter.map(cardBabysitter).join('') : ''}</div>
    ${daPagare ? `<p class="nota" style="text-align:right">Totale da pagare: <b>${euro(daPagare)}</b></p>` : ''}

    ${d.scadenze.length ? `<div class="sezione"><h2>In scadenza</h2><button class="link" data-vai="scadenze">Tutte ›</button></div>
      <div class="lista">${d.scadenze.slice(0, 4).map(rigaScadenza).join('')}</div>` : ''}
    ${d.prossimi_avvisi.length || d.chiusure.length ? `<div class="sezione"><h2>Prossimi giorni all'asilo</h2></div>
      <div class="card" style="padding:6px 14px"><table class="tabella">
        ${d.chiusure.map((c) => `<tr><td>${dataIt(c.dal)}${c.al !== c.dal ? ` – ${dataIt(c.al)}` : ''}</td><td>🏫 ${esc(c.motivo || 'Chiuso')}</td></tr>`).join('')}
        ${d.prossimi_avvisi.map((a) => `<tr><td>${dataIt(a.data, { weekday: 'short', day: 'numeric', month: 'short' })}</td><td>🎒 ${esc(a.testo)}</td></tr>`).join('')}
      </table></div>` : ''}
  </div>`;
  legaVeloce();
  legaBabysitterCard(d.babysitter);
  $$('[data-vai]').forEach((b) => b.addEventListener('click', () => vai(b.dataset.vai)));
  $$('[data-vai-asilo]').forEach((b) => b.addEventListener('click', () => vai('asilo')));
  $$('[data-vai-att]').forEach((b) => b.addEventListener('click', () => { S.bimbiTab = 'attivita'; vai('pediatra'); }));
  $$('[data-vai-comp]').forEach((b) => b.addEventListener('click', () => { S.scadTab = 'compleanni'; vai('scadenze'); }));
  $$('[data-scad]').forEach((c) => c.addEventListener('click', () => formScadenza(d.scadenze.find((s) => s.id === Number(c.dataset.scad)))));
}

/* ================= inserimento veloce babysitter ================= */
function formVeloce() {
  return `<form class="veloce" id="veloce"><input id="veloce-testo" placeholder="es. oggi Anna 3h30" autocomplete="off"><button class="btn primario">＋</button></form>
    <div class="esempi"><button type="button">oggi Anna 3h30</button><button type="button">ieri 15-18:30</button><button type="button">2 ore e mezza</button></div>`;
}
function legaVeloce() {
  const f = $('#veloce'); if (!f) return;
  $$('.esempi button').forEach((b) => b.addEventListener('click', () => { $('#veloce-testo').value = b.textContent; $('#veloce-testo').focus(); }));
  f.addEventListener('submit', async (e) => {
    e.preventDefault();
    const testo = $('#veloce-testo').value.trim(); if (!testo) return;
    try {
      const r = await api('turni/interpreta', { metodo: 'POST', dati: { testo } });
      formTurno({ data: r.data, minuti: r.minuti, inizio: r.inizio, fine: r.fine, babysitter_id: r.babysitter?.id, nome_letto: r.nome });
    } catch (err) { errore(err); }
  });
}

async function formTurno(v = {}) {
  const bs = (await api('babysitter')).filter((b) => b.attiva);
  if (!bs.length) { toast('Prima aggiungi una babysitter'); formBabysitter(null); return; }
  const scelta = v.babysitter_id || (bs.length === 1 ? bs[0].id : null);
  const ore = v.minuti ? Math.floor(v.minuti / 60) : '';
  const min = v.minuti ? v.minuti % 60 : '';
  foglio.apri(`
    <h2>Turno babysitter</h2>
    ${v.nome_letto && !v.babysitter_id ? `<p class="nota">Non ho riconosciuto «${esc(v.nome_letto)}»: scegli tu.</p>` : ''}
    <label>Chi</label>
    <div class="scelta-mag">${bs.map((b) => `<label><input type="radio" name="bs" value="${b.id}" ${b.id === scelta ? 'checked' : ''}><span><i class="avatar" style="width:22px;height:22px;font-size:11px;background:${b.colore}">${esc(b.nome[0])}</i>${esc(b.nome)} · ${euro(b.tariffa)}/h</span></label>`).join('')}</div>
    <label>Giorno</label><input id="t-data" type="date" value="${v.data || oggiISO()}">
    <div class="modi" id="t-modo" style="margin:14px 0 0"><button type="button" data-m="durata" class="${v.inizio ? '' : 'attivo'}">Durata</button><button type="button" data-m="orario" class="${v.inizio ? 'attivo' : ''}">Dalle – alle</button></div>
    <div id="t-durata" class="riga" ${v.inizio ? 'hidden' : ''}><div><label>Ore</label><input id="t-ore" type="number" inputmode="numeric" min="0" max="24" value="${ore}"></div>
      <div><label>Minuti</label><select id="t-min">${[0, 15, 30, 45].map((m) => `<option ${Number(min) === m ? 'selected' : ''}>${m}</option>`).join('')}</select></div></div>
    <div id="t-orario" class="riga" ${v.inizio ? '' : 'hidden'}><div><label>Dalle</label><input id="t-ini" type="time" value="${v.inizio || ''}"></div><div><label>Alle</label><input id="t-fin" type="time" value="${v.fine || ''}"></div></div>
    <p class="nota" id="t-calc" style="text-align:center;font-size:15px"></p>
    <label>Nota</label><input id="t-nota" placeholder="facoltativa">
    <div class="azioni"><button class="btn" data-chiudi>Annulla</button><button class="btn primario" id="t-ok">Salva</button></div>`);
  const el = foglio.el;
  let modo = v.inizio ? 'orario' : 'durata';
  const minuti = () => {
    if (modo === 'durata') return (Number($('#t-ore', el).value) || 0) * 60 + Number($('#t-min', el).value);
    const a = $('#t-ini', el).value, z = $('#t-fin', el).value; if (!a || !z) return 0;
    let m = (Number(z.slice(0, 2)) * 60 + Number(z.slice(3))) - (Number(a.slice(0, 2)) * 60 + Number(a.slice(3)));
    return m <= 0 ? m + 1440 : m;
  };
  const calc = () => {
    const b = bs.find((x) => x.id === Number($('input[name=bs]:checked', el)?.value)); const m = minuti();
    $('#t-calc', el).innerHTML = m && b ? `${durata(m)} × ${euro(b.tariffa)} = <b>${euro((b.tariffa * m) / 60)}</b>` : '';
  };
  $('#t-modo', el).addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; modo = b.dataset.m; $$('#t-modo button', el).forEach((x) => x.classList.toggle('attivo', x === b)); $('#t-durata', el).hidden = modo !== 'durata'; $('#t-orario', el).hidden = modo !== 'orario'; calc(); });
  el.addEventListener('input', calc); el.addEventListener('change', calc); calc();
  $('#t-ok', el).addEventListener('click', async () => {
    const dati = { babysitter_id: $('input[name=bs]:checked', el)?.value, data: $('#t-data', el).value, nota: $('#t-nota', el).value };
    if (modo === 'durata') dati.minuti = minuti(); else { dati.inizio = $('#t-ini', el).value; dati.fine = $('#t-fin', el).value; }
    try {
      const t = await api('turni', { metodo: 'POST', dati });
      vibra(); toast(`${t.nome}: ${durata(t.minuti)} · ${euro(t.importo)}`);
      foglio.chiudi(); vai(S.vista);
    } catch (err) { errore(err); }
  });
}

function cardBabysitter(b) {
  return `<div class="card bs-card">
    <div class="avatar" style="background:${b.colore}">${esc(b.nome[0])}</div>
    <div class="info"><div class="nome">${esc(b.nome)}</div>
      <div class="nota" style="margin:0">${b.mese_turni != null ? `questo mese ${durata(b.mese_minuti)} · ${euro(b.mese_importo)}` : `${euro(b.tariffa)}/ora`}</div></div>
    <div class="importo">${b.da_pagare ? `<b>${euro(b.da_pagare)}</b><button class="btn piccolo primario" data-paga="${b.id}">Paga</button>` : '<span class="chip salvia">pari ✓</span>'}</div>
  </div>`;
}
function legaBabysitterCard(lista) {
  $$('[data-paga]').forEach((btn) => btn.addEventListener('click', () => formPaga(lista.find((b) => b.id === Number(btn.dataset.paga)))));
}

function formPaga(b) {
  const persone = S.stato.persone;
  foglio.apri(`<h2>Paga ${esc(b.nome)}</h2>
    <div class="card" style="text-align:center"><div class="totale-grande">${euro(b.da_pagare)}</div><div class="nota">${durata(b.minuti_da_pagare)} in ${b.turni_da_pagare} turni</div></div>
    <label>Chi paga</label><div class="modi" id="pg-chi" style="margin:0">${persone.map((p, i) => `<button type="button" class="${i === 0 ? 'attivo' : ''}">${esc(p)}</button>`).join('')}</div>
    <p class="nota">Il pagamento finisce anche nei Conti di casa, categoria Babysitter.</p>
    <div class="azioni"><button class="btn" id="pg-riep">📄 Riepilogo</button><button class="btn primario" id="pg-ok">✓ Pagato</button></div>`);
  let chi = persone[0];
  $('#pg-chi').addEventListener('click', (e) => { const x = e.target.closest('button'); if (!x) return; chi = x.textContent; $$('#pg-chi button').forEach((y) => y.classList.toggle('attivo', y === x)); });
  $('#pg-riep').addEventListener('click', () => window.open(`riepilogo?babysitter=${b.id}&mese=${S.mese}`, '_blank'));
  $('#pg-ok').addEventListener('click', async () => {
    try { const r = await api(`babysitter/${b.id}/paga`, { metodo: 'POST', dati: { chi } }); toast(`Pagati ${euro(r.importo)} a ${b.nome}`); foglio.chiudi(); vai(S.vista); } catch (e) { errore(e); }
  });
}

/* ================= BABYSITTER ================= */
async function vistaBabysitter() {
  intestazione({ titolo: 'Babysitter', sopra: 'Ore e pagamenti' });
  let bs, turni;
  try { [bs, turni] = await Promise.all([api('babysitter'), api(`turni?mese=${S.mese}`)]); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  badge('#badge-bs', bs.filter((b) => b.da_pagare).length);
  const [a, m] = S.mese.split('-').map(Number);
  const primo = new Date(a, m - 1, 1), giorni = new Date(a, m, 0).getDate(), vuoti = (primo.getDay() + 6) % 7;
  const perGiorno = {};
  turni.forEach((t) => (perGiorno[t.data] = perGiorno[t.data] || []).push(t));
  const celle = [];
  for (let i = 0; i < vuoti; i++) celle.push('<div class="g vuoto"></div>');
  for (let g = 1; g <= giorni; g++) {
    const iso = `${S.mese}-${String(g).padStart(2, '0')}`; const ts = perGiorno[iso] || [];
    const wd = (new Date(a, m - 1, g).getDay() + 6) % 7;
    celle.push(`<button class="g ${iso === oggiISO() ? 'is-oggi' : ''} ${wd >= 5 ? 'weekend' : ''}" data-giorno="${iso}">${g}
      ${ts.length ? `<div class="pallini">${ts.map((t) => `<i style="background:${t.colore}"></i>`).join('')}</div><div class="ore">${durata(ts.reduce((x, t) => x + t.minuti, 0)).replace(' ', '')}</div>` : ''}</button>`);
  }
  const totMese = turni.reduce((x, t) => x + t.importo, 0), minMese = turni.reduce((x, t) => x + t.minuti, 0);
  const riep = bs.map((b) => { const ts = turni.filter((t) => t.babysitter_id === b.id); return { ...b, mese_turni: ts.length, mese_minuti: ts.reduce((x, t) => x + t.minuti, 0), mese_importo: ts.reduce((x, t) => x + t.importo, 0) }; });
  $('#main').innerHTML = `<div class="dentro">
    ${formVeloce()}
    <div class="nav-mese" style="margin-top:16px"><button class="icon-btn" data-m="-1">‹</button><b>${MESI[m - 1]} ${a}</b><button class="icon-btn" data-m="1">›</button></div>
    <div class="card"><div class="calendario">${GIORNI.map((g) => `<div class="intest">${g}</div>`).join('')}${celle.join('')}</div>
      <div class="testa-cat" style="margin-top:12px"><span class="nota" style="margin:0">Questo mese</span><b>${durata(minMese)} · ${euro(totMese)}</b></div></div>
    <div class="sezione"><h2>Le babysitter</h2><button class="link" id="bs-nuova">＋ Nuova</button></div>
    <div class="lista">${riep.length ? riep.map((b) => `<div data-bs="${b.id}">${cardBabysitter(b)}</div>`).join('') : '<div class="vuoto"><div class="grande">👩‍🍼</div>Aggiungi la prima babysitter con la sua tariffa oraria.</div>'}</div>
    ${turni.length ? `<div class="sezione"><h2>Turni del mese</h2></div><div class="card" style="padding:4px 12px">${turni.map((t) => `
      <div class="mov" data-turno="${t.id}"><div class="avatar" style="width:34px;height:34px;font-size:14px;background:${t.colore}">${esc(t.nome[0])}</div>
        <div class="info"><div class="nome">${esc(t.nome)} · ${durata(t.minuti)}</div><div class="nota" style="margin:0">${dataIt(t.data, { weekday: 'short', day: 'numeric', month: 'short' })}${t.inizio ? ` · ${t.inizio}–${t.fine}` : ''}${t.nota ? ` · ${esc(t.nota)}` : ''}</div></div>
        <b>${euro(t.importo)}</b>${t.pagamento_id ? '<span class="chip salvia" style="margin-left:6px">✓</span>' : ''}</div>`).join('')}</div>` : ''}
  </div>`;
  legaVeloce();
  $$('[data-m]').forEach((b) => b.addEventListener('click', () => { const x = new Date(a, m - 1 + Number(b.dataset.m), 1); S.mese = `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}`; vistaBabysitter(); }));
  $$('[data-giorno]').forEach((b) => b.addEventListener('click', () => formTurno({ data: b.dataset.giorno })));
  legaBabysitterCard(riep);
  $$('[data-bs] .info').forEach((el) => el.addEventListener('click', () => formBabysitter(bs.find((b) => b.id === Number(el.closest('[data-bs]').dataset.bs)))));
  $('#bs-nuova').addEventListener('click', () => formBabysitter(null));
  $$('[data-turno]').forEach((r) => r.addEventListener('click', async () => {
    const t = turni.find((x) => x.id === Number(r.dataset.turno));
    if (t.pagamento_id) return toast('Turno già pagato');
    if (!confirm(`Eliminare il turno di ${t.nome} del ${dataIt(t.data)}?`)) return;
    try { await api(`turni/${t.id}`, { metodo: 'DELETE' }); vistaBabysitter(); } catch (e) { errore(e); }
  }));
}

function formBabysitter(b) {
  const nuova = !b;
  const v = b || { nome: '', tariffa: '', telefono: '' };
  foglio.apri(`<h2>${nuova ? 'Nuova babysitter' : esc(v.nome)}</h2>
    <label>Nome</label><input id="b-nome" value="${esc(v.nome)}" placeholder="es. Anna">
    <div class="riga"><div><label>Tariffa €/ora</label><input id="b-tar" type="number" inputmode="decimal" step="0.5" min="0" value="${v.tariffa}"></div>
      <div><label>Telefono</label><input id="b-tel" type="tel" value="${esc(v.telefono || '')}"></div></div>
    <p class="nota">Se la tariffa cambia, i turni già inseriti restano con quella vecchia.</p>
    ${!nuova ? `<div class="azioni"><button class="btn" id="b-riep">📄 Riepilogo di ${MESI[Number(S.mese.slice(5)) - 1]}</button></div>
      <div class="interruttore"><span>Attiva</span><input type="checkbox" id="b-att" ${v.attiva ? 'checked' : ''}></div>` : ''}
    <div class="azioni"><button class="btn" data-chiudi>Annulla</button><button class="btn primario" id="b-ok">Salva</button></div>`);
  if (!nuova) $('#b-riep').addEventListener('click', () => window.open(`riepilogo?babysitter=${b.id}&mese=${S.mese}`, '_blank'));
  $('#b-ok').addEventListener('click', async () => {
    const dati = { nome: $('#b-nome').value, tariffa: $('#b-tar').value, telefono: $('#b-tel').value };
    if (!nuova) dati.attiva = $('#b-att').checked;
    try { await api(nuova ? 'babysitter' : `babysitter/${b.id}`, { metodo: nuova ? 'POST' : 'PUT', dati }); toast('Salvato'); foglio.chiudi(); vai(S.vista); } catch (e) { errore(e); }
  });
}

/* ================= ASILO ================= */
async function vistaAsilo() {
  intestazione({ titolo: 'Asilo', sopra: `Menu, avvisi e chiusure · ${(S.stato.bambini || []).join(' e ')}` });
  let set, avv, chi, cicli;
  try { [set, avv, chi, cicli] = await Promise.all([api(`menu/settimana?dal=${S.settimana}`), api('avvisi'), api('chiusure'), api('menu/cicli')]); }
  catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  const lun = new Date(set.dal + 'T00:00:00'), ven = new Date(lun); ven.setDate(ven.getDate() + 4);
  $('#main').innerHTML = `<div class="dentro">
    <div class="nav-mese"><button class="icon-btn" data-w="-7">‹</button><b style="font-size:17px">${dataIt(set.dal)} – ${dataIt(isoDi(ven))}</b><button class="icon-btn" data-w="7">›</button></div>
    <div class="settimana">${set.giorni.map((g) => {
      const d = new Date(g.data + 'T00:00:00');
      return ` <div class="card giorno-menu ${g.data === oggiISO() ? 'is-oggi' : ''}" data-gm="${g.data}">
        <div class="gg"><span>${GIORNI[(d.getDay() + 6) % 7]}</span><b>${d.getDate()}</b></div>
        <div style="flex:1;min-width:0">${g.stato === 'aperto' ? `<ul class="piatti">${g.piatti.map((p, i) => `<li data-e="${EMOJI_PIATTI[Math.min(i, 5)]}">${esc(p)}</li>`).join('')}</ul>${g.merenda ? `<div class="merenda">🧃 ${esc(g.merenda)}</div>` : ''}`
          : `<span class="nota">${g.stato === 'chiuso' ? `🏫 Chiuso: ${esc(g.motivo)}` : 'Menu non caricato'}</span>`}
          ${g.avvisi.length ? `<div class="chips" style="margin-top:6px">${g.avvisi.map((a) => `<span class="chip miele">🎒 ${esc(a.testo)}</span>`).join('')}</div>` : ''}
          ${g.settimana ? `<div class="nota" style="margin:6px 0 0;font-size:11.5px">${esc(g.ciclo || '')} · settimana ${g.settimana}${g.eccezione ? ' · modificato' : ''}</div>` : ''}</div></div>`;
    }).join('')}</div>

    <div class="sezione"><h2>Avvisi</h2><button class="link" id="av-nuovo">＋ Avviso</button></div>
    <div class="card" style="padding:4px 12px">${avv.length ? avv.map((a) => `<div class="mov"><span class="ico-cat">🎒</span><div class="info"><div class="nome">${esc(a.testo)}</div><div class="nota" style="margin:0">${dataIt(a.data, { weekday: 'long', day: 'numeric', month: 'long' })}${a.bambino ? ` · ${esc(a.bambino)}` : ''}</div></div><button class="x" data-del-av="${a.id}">✕</button></div>`).join('')
      : `<p class="nota">Gite, «portare il cambio», feste: te lo ricordo alle ${esc(S.stato.ora_sera)} della sera prima.</p>`}</div>

    <div class="sezione"><h2>Chiusure</h2><button class="link" id="ch-nuova">＋ Chiusura</button></div>
    <div class="card" style="padding:4px 12px">${chi.length ? chi.map((c) => `<div class="mov"><span class="ico-cat">🏫</span><div class="info"><div class="nome">${esc(c.motivo || 'Chiuso')}</div><div class="nota" style="margin:0">${dataIt(c.dal)}${c.al !== c.dal ? ` – ${dataIt(c.al)}` : ''}</div></div><button class="x" data-del-ch="${c.id}">✕</button></div>`).join('')
      : '<p class="nota">Vacanze e festività: Alexa saprà che l\'asilo è chiuso.</p>'}</div>

    <div class="sezione"><h2>Menu a rotazione</h2></div>
    <div class="lista">${cicli.map((c) => `<div class="card voce" data-ciclo="${c.id}" style="cursor:pointer"><span class="ico-cat">📋</span><div class="testo">${esc(c.nome)}<div class="nota" style="margin:0">${c.settimane} settimane · dal ${dataIt(c.inizio)}${c.dal || c.al ? ` · valido ${c.dal ? dataIt(c.dal) : ''}–${c.al ? dataIt(c.al) : ''}` : ''}</div></div><span class="nota">›</span></div>`).join('')}</div>
    <div class="azioni"><button class="btn primario" id="mn-pdf">📄 Carica PDF</button><button class="btn" id="mn-mano">✍️ Scrivi a mano</button></div>
  </div>`;
  $$('[data-w]').forEach((b) => b.addEventListener('click', () => { const x = new Date(set.dal + 'T00:00:00'); x.setDate(x.getDate() + Number(b.dataset.w)); S.settimana = isoDi(x); vistaAsilo(); }));
  $$('[data-gm]').forEach((c) => c.addEventListener('click', () => formEccezione(set.giorni.find((g) => g.data === c.dataset.gm))));
  $('#av-nuovo').addEventListener('click', formAvviso);
  $('#ch-nuova').addEventListener('click', formChiusura);
  $$('[data-del-av]').forEach((b) => b.addEventListener('click', async () => { try { await api(`avvisi/${b.dataset.delAv}`, { metodo: 'DELETE' }); vistaAsilo(); } catch (e) { errore(e); } }));
  $$('[data-del-ch]').forEach((b) => b.addEventListener('click', async () => { if (!confirm('Eliminare questa chiusura?')) return; try { await api(`chiusure/${b.dataset.delCh}`, { metodo: 'DELETE' }); vistaAsilo(); } catch (e) { errore(e); } }));
  $$('[data-ciclo]').forEach((c) => c.addEventListener('click', () => editorMenu(cicli.find((x) => x.id === Number(c.dataset.ciclo)))));
  $('#mn-mano').addEventListener('click', () => editorMenu(null));
  $('#mn-pdf').addEventListener('click', importaMenuPdf);
}

function formEccezione(g) {
  foglio.apri(`<h2>${dataIt(g.data, { weekday: 'long', day: 'numeric', month: 'long' })}</h2>
    <p class="nota">Cambia il menu solo per questo giorno (es. festa, piatto sostituito). Lascia vuoto per tornare al menu a rotazione.</p>
    <label>Piatti (uno per riga)</label><textarea id="ec-p" rows="5">${esc(g.stato === 'aperto' ? g.piatti.join('\n') : '')}</textarea>
    <label>Merenda</label><input id="ec-m" value="${esc(g.merenda || '')}">
    <div class="azioni"><button class="btn" data-chiudi>Annulla</button><button class="btn primario" id="ec-ok">Salva</button></div>`);
  $('#ec-ok').addEventListener('click', async () => { try { await api('menu/eccezione', { metodo: 'POST', dati: { data: g.data, piatti: $('#ec-p').value, merenda: $('#ec-m').value } }); foglio.chiudi(); vistaAsilo(); } catch (e) { errore(e); } });
}

function formAvviso() {
  foglio.apri(`<h2>Nuovo avviso</h2>
    <label>Cosa</label><input id="av-t" placeholder="es. Gita: portare il pranzo al sacco">
    <div class="preset" style="margin-top:8px">${['Portare il cambio', 'Gita', 'Festa', 'Pigiama party', 'Foto di classe', 'Colloqui'].map((p) => `<button type="button">${p}</button>`).join('')}</div>
    <label>Giorno</label><input id="av-d" type="date" value="${oggiISO()}">
    <label>Per</label><div class="modi" id="av-b" style="margin:0"><button type="button" class="attivo" data-b="">Tutti e due</button>${S.stato.bambini.map((b) => `<button type="button" data-b="${esc(b)}">${esc(b)}</button>`).join('')}</div>
    <div class="azioni"><button class="btn" data-chiudi>Annulla</button><button class="btn primario" id="av-ok">Salva</button></div>`);
  let bimbo = '';
  $$('.preset button', foglio.el).forEach((b) => b.addEventListener('click', () => { $('#av-t').value = b.textContent; }));
  $('#av-b').addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; bimbo = b.dataset.b; $$('#av-b button').forEach((x) => x.classList.toggle('attivo', x === b)); });
  $('#av-ok').addEventListener('click', async () => { try { await api('avvisi', { metodo: 'POST', dati: { testo: $('#av-t').value, data: $('#av-d').value, bambino: bimbo } }); toast('Ti avviso la sera prima'); foglio.chiudi(); vai(S.vista); } catch (e) { errore(e); } });
}

function formChiusura() {
  foglio.apri(`<h2>Asilo chiuso</h2>
    <label>Motivo</label><input id="ch-m" placeholder="es. Vacanze di Natale">
    <div class="riga"><div><label>Dal</label><input id="ch-d" type="date" value="${oggiISO()}"></div><div><label>Al</label><input id="ch-a" type="date"></div></div>
    <div class="azioni"><button class="btn" data-chiudi>Annulla</button><button class="btn primario" id="ch-ok">Salva</button></div>`);
  $('#ch-ok').addEventListener('click', async () => { try { await api('chiusure', { metodo: 'POST', dati: { motivo: $('#ch-m').value, dal: $('#ch-d').value, al: $('#ch-a').value || $('#ch-d').value } }); foglio.chiudi(); vistaAsilo(); } catch (e) { errore(e); } });
}

function lunediDi(iso) { const d = new Date(iso + 'T00:00:00'); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return isoDi(d); }

function editorMenu(c, importato = null) {
  const v = c || importato || { nome: 'Menu invernale', settimane: 4, giorni: [] };
  const mappa = {};
  (v.giorni || []).forEach((g) => (mappa[`${g.settimana}-${g.giorno}`] = g));
  let sett = 1;
  foglio.apri(`<h2>${c ? esc(v.nome) : 'Nuovo menu'}</h2>
    ${importato ? `<p class="nota">✨ Letto dal PDF${importato.validita ? ` (${esc(importato.validita)})` : ''}: controlla e indica il lunedì di inizio della settimana 1.</p>` : ''}
    <label>Nome</label><input id="mc-nome" value="${esc(v.nome)}">
    <div class="riga"><div><label>Settimana 1 inizia il</label><input id="mc-ini" type="date" value="${esc(v.inizio || lunediDi(oggiISO()))}"></div>
      <div><label>Settimane</label><input id="mc-sett" type="number" min="1" max="12" value="${v.settimane}"></div></div>
    <div class="riga"><div><label>Valido dal (facolt.)</label><input id="mc-dal" type="date" value="${esc(v.dal || '')}"></div><div><label>al</label><input id="mc-al" type="date" value="${esc(v.al || '')}"></div></div>
    <div class="filtri" id="mc-tab"></div>
    <div id="mc-giorni"></div>
    <div class="azioni">${c ? '<button class="btn rosso" id="mc-del">Elimina</button>' : '<button class="btn" data-chiudi>Annulla</button>'}<button class="btn primario" id="mc-ok">Salva</button></div>`);
  const el = foglio.el;
  const salvaCorrenti = () => $$('[data-g]', el).forEach((box) => {
    const g = Number(box.dataset.g);
    mappa[`${sett}-${g}`] = { settimana: sett, giorno: g, piatti: $('textarea', box).value, merenda: $('input', box).value };
  });
  const disegna = () => {
    const n = Math.max(1, Math.min(12, Number($('#mc-sett', el).value) || 1));
    $('#mc-tab', el).innerHTML = Array.from({ length: n }, (_, i) => `<button data-s="${i + 1}" class="${sett === i + 1 ? 'attivo' : ''}">Settimana ${i + 1}</button>`).join('');
    $('#mc-giorni', el).innerHTML = ['Lunedì', 'Martedì', 'Mercoledì', 'Giovedì', 'Venerdì'].map((nome, i) => {
      const g = mappa[`${sett}-${i + 1}`] || {};
      return `<div class="editor-giorno" data-g="${i + 1}"><label>${nome}</label><textarea placeholder="Un piatto per riga">${esc(g.piatti || '')}</textarea><input placeholder="Merenda" value="${esc(g.merenda || '')}" style="margin-top:6px"></div>`;
    }).join('');
    $$('[data-s]', el).forEach((b) => b.addEventListener('click', () => { salvaCorrenti(); sett = Number(b.dataset.s); disegna(); }));
  };
  disegna();
  $('#mc-sett', el).addEventListener('change', () => { salvaCorrenti(); disegna(); });
  $('#mc-ok', el).addEventListener('click', async () => {
    salvaCorrenti();
    const dati = { nome: $('#mc-nome', el).value, inizio: lunediDi($('#mc-ini', el).value || oggiISO()), settimane: $('#mc-sett', el).value,
      dal: $('#mc-dal', el).value, al: $('#mc-al', el).value, giorni: Object.values(mappa) };
    try { await api(c ? `menu/cicli/${c.id}` : 'menu/cicli', { metodo: c ? 'PUT' : 'POST', dati }); toast('Menu salvato'); foglio.chiudi(); vistaAsilo(); } catch (e) { errore(e); }
  });
  const del = $('#mc-del', el);
  if (del) del.addEventListener('click', async () => { if (!confirm(`Eliminare «${v.nome}»?`)) return; try { await api(`menu/cicli/${c.id}`, { metodo: 'DELETE' }); foglio.chiudi(); vistaAsilo(); } catch (e) { errore(e); } });
}

async function importaMenuPdf() {
  const f = await new Promise((ok) => { const i = document.createElement('input'); i.type = 'file'; i.accept = 'application/pdf'; i.onchange = () => ok(i.files[0]); i.click(); });
  if (!f) return;
  foglio.apri(`<h2>Leggo il menu…</h2><div class="caricamento"><div class="pentola">📋</div><div>${esc(f.name)}</div></div>`);
  try {
    const dati = await new Promise((ok, ko) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = ko; r.readAsDataURL(f); });
    editorMenu(null, await api('menu/importa', { metodo: 'POST', dati: { dati } }));
  } catch (e) { foglio.el.innerHTML = `<h2>Non ci sono riuscito</h2><div class="vuoto">${esc(e.message)}</div><div class="azioni"><button class="btn largo" id="mn-mano2">✍️ Scrivilo a mano</button></div>`; $('#mn-mano2').addEventListener('click', () => editorMenu(null)); }
}

/* ================= SCADENZE ================= */
const PRESET = [['🪪', "Carta d'identità", 120], ['🛂', 'Passaporto', 120], ['🚘', 'Patente', 120], ['💳', 'Tessera sanitaria', 72],
  ['💉', 'Vaccino', 0], ['🩺', 'Visita pediatra', 6], ['🦷', 'Dentista', 6], ['🔧', 'Tagliando auto', 24], ['🛠️', 'Revisione auto', 24],
  ['🧾', 'Bollo auto', 12], ['🛡️', 'Assicurazione auto', 12], ['❄️', 'Gomme invernali (15 nov)', 12], ['☀️', 'Gomme estive (15 apr)', 12], ['🔥', 'Manutenzione caldaia', 12], ['🧯', 'Estintore', 6]];
function rigaScadenza(s) {
  const cls = s.giorni <= 7 ? 'urgente' : s.giorni <= 30 ? 'vicina' : '';
  return `<div class="card scad ${cls}" data-scad="${s.id}"><div class="ico">${s.icona}</div>
    <div class="info"><div style="font-weight:700">${esc(s.titolo)}</div><div class="nota" style="margin:0">${s.persona ? `${esc(s.persona)} · ` : ''}${dataIt(s.data, { day: 'numeric', month: 'long', year: 'numeric' })}${s.ripeti_mesi ? ` · ogni ${s.ripeti_mesi} mesi` : ''}${s.km ? ` · o a ${Number(s.km).toLocaleString('it-IT')} km` : ''}</div></div>
    <div class="giorni">${s.giorni < 0 ? '!' : s.giorni}<small>${s.giorni < 0 ? 'scaduta' : s.giorni === 1 ? 'giorno' : 'giorni'}</small></div></div>`;
}
async function vistaTutto() {
  intestazione({ titolo: 'Scadenzario', sopra: 'Tutto in un posto: casa, bimbi, bollette' });
  let xs;
  try { xs = await api('scadenzario?giorni=90'); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  const mesi = {};
  xs.forEach((v) => { const k = v.giorni < 0 ? 'Già scadute' : new Date(v.data + 'T00:00:00').toLocaleDateString('it-IT', { month: 'long', year: 'numeric' }); (mesi[k] = mesi[k] || []).push(v); });
  const riga = (v) => `<div class="card scad ${v.giorni < 0 ? 'urgente' : v.giorni <= 7 ? 'urgente' : v.giorni <= 30 ? 'vicina' : ''}"><div class="ico">${v.icona}</div>
    <div class="info"><div style="font-weight:700">${esc(v.titolo)}</div><div class="nota" style="margin:0">${dataIt(v.data, { weekday: 'short', day: 'numeric', month: 'long' })}${v.importo ? ` · € ${Number(v.importo).toLocaleString('it-IT', { minimumFractionDigits: 2 })}` : ''}${v.nota ? ` · ${esc(v.nota)}` : ''}</div></div>
    <div class="giorni">${v.giorni < 0 ? '!' : v.giorni}<small>${v.giorni < 0 ? 'scaduta' : v.giorni === 1 ? 'giorno' : 'giorni'}</small></div></div>`;
  $('#main').innerHTML = `<div class="dentro">${schedeScad()}
    ${Object.entries(mesi).map(([m, l]) => `<div class="sezione"><h2 style="text-transform:capitalize">${esc(m)}</h2></div><div class="lista">${l.map(riga).join('')}</div>`).join('')}
    ${xs.length ? '' : '<div class="vuoto"><div class="grande">🧭</div>Nessuna scadenza nei prossimi 3 mesi.</div>'}
    <p class="nota" style="text-align:center;margin-top:16px">Qui trovi insieme scadenze, compleanni, visite dal pediatra, bollette, rate e garanzie dei prossimi 90 giorni.</p></div>`;
  legaSchedeScad();
}
async function vistaScadenze() {
  if (S.scadTab === 'compleanni') return vistaCompleanni();
  if ((S.scadTab || 'tutto') === 'tutto') return vistaTutto();
  intestazione({ titolo: 'Scadenze', sopra: 'Documenti, salute, auto e casa' });
  let xs;
  try { xs = await api('scadenze'); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  badge('#badge-scad', xs.filter((s) => s.giorni <= 7).length);
  const blocco = (t, l) => l.length ? `<div class="sezione"><h2>${t}</h2></div><div class="lista">${l.map(rigaScadenza).join('')}</div>` : '';
  $('#main').innerHTML = `<div class="dentro">${schedeScad()}
    <div class="preset">${PRESET.map(([i, t], k) => `<button data-p="${k}">${i} ${t}</button>`).join('')}</div>
    ${blocco('Entro un mese', xs.filter((s) => s.giorni <= 30))}
    ${blocco('Più avanti', xs.filter((s) => s.giorni > 30))}
    ${xs.length ? '' : '<div class="vuoto"><div class="grande">🗓️</div>Nessuna scadenza.<br>Tocca un suggerimento qui sopra per iniziare.</div>'}
    <p class="nota" style="text-align:center;margin-top:16px">Ti avviso alle ${esc(S.stato.ora_avvisi)}, di default 30, 7 e 1 giorno prima.</p>
    <button class="fab" id="sc-nuova">＋ Scadenza</button></div>`;
  legaSchedeScad();
  $$('[data-p]').forEach((b) => b.addEventListener('click', () => { const [icona, titolo, mesi] = PRESET[Number(b.dataset.p)]; formScadenza(null, { icona, titolo, ripeti_mesi: mesi || '' }); }));
  $$('[data-scad]').forEach((c) => c.addEventListener('click', () => formScadenza(xs.find((s) => s.id === Number(c.dataset.scad)))));
  $('#sc-nuova').addEventListener('click', () => formScadenza(null));
}

function formScadenza(s, preset = {}) {
  const nuova = !s;
  const v = s || { titolo: '', icona: '📌', persona: '', data: '', avvisi: '30,7,1', ripeti_mesi: '', nota: '', ...preset };
  const persone = [...S.stato.persone, ...S.stato.bambini, 'Casa', 'Auto'];
  foglio.apri(`<h2>${v.icona} ${nuova ? (v.titolo ? esc(v.titolo) : 'Nuova scadenza') : esc(v.titolo)}</h2>
    <label>Cosa</label><input id="sc-t" value="${esc(v.titolo)}" placeholder="es. Carta d'identità">
    <label>Di chi</label><div class="preset" id="sc-p">${persone.map((p) => `<button type="button" class="${p === v.persona ? 'scelta' : ''}" style="${p === v.persona ? 'border-color:var(--salvia-scura);background:var(--salvia-chiara)' : ''}">${esc(p)}</button>`).join('')}</div>
    <div class="riga"><div><label>Scade il</label><input id="sc-d" type="date" value="${esc(v.data)}"></div>
      <div><label>Si ripete ogni (mesi)</label><input id="sc-r" type="number" inputmode="numeric" min="0" value="${v.ripeti_mesi ?? ''}" placeholder="no"></div></div>
    <label>Avvisami giorni prima</label><input id="sc-a" value="${esc(v.avvisi)}">
    ${/auto|tagliando|gomme/i.test(v.titolo) || v.km ? `<label>Oppure a quanti km${S.stato.km_auto ? ` (ora ${Number(S.stato.km_auto).toLocaleString('it-IT')})` : ''}</label><input id="sc-km" type="number" inputmode="numeric" min="0" value="${v.km ?? ''}" placeholder="es. ${S.stato.km_auto ? Math.ceil((S.stato.km_auto + 30000) / 1000) * 1000 : 30000}">` : ''}
    <label>Nota</label><input id="sc-n" value="${esc(v.nota || '')}" placeholder="es. prenotare in Comune">
    <div class="azioni">${nuova ? '<button class="btn" data-chiudi>Annulla</button>' : '<button class="btn rosso" id="sc-del">Elimina</button>'}<button class="btn primario" id="sc-ok">Salva</button></div>
    ${!nuova ? `<div class="azioni"><button class="btn largo" id="sc-rinn">✓ Fatto / rinnovato${v.ripeti_mesi ? ` (+${v.ripeti_mesi} mesi)` : ''}</button></div>` : ''}`);
  let persona = v.persona || '';
  $('#sc-p').addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; persona = persona === b.textContent ? '' : b.textContent;
    $$('#sc-p button').forEach((x) => { const on = x.textContent === persona; x.style.borderColor = on ? 'var(--salvia-scura)' : ''; x.style.background = on ? 'var(--salvia-chiara)' : ''; }); });
  $('#sc-ok').addEventListener('click', async () => {
    const dati = { titolo: $('#sc-t').value, icona: v.icona, persona, data: $('#sc-d').value, ripeti_mesi: $('#sc-r').value, avvisi: $('#sc-a').value, nota: $('#sc-n').value, km: $('#sc-km')?.value || '' };
    try { await api(nuova ? 'scadenze' : `scadenze/${s.id}`, { metodo: nuova ? 'POST' : 'PUT', dati }); toast('Salvato'); foglio.chiudi(); vai(S.vista); } catch (e) { errore(e); }
  });
  if (!nuova) {
    $('#sc-del').addEventListener('click', async () => { if (!confirm(`Eliminare «${v.titolo}»?`)) return; try { await api(`scadenze/${s.id}`, { metodo: 'DELETE' }); foglio.chiudi(); vai(S.vista); } catch (e) { errore(e); } });
    $('#sc-rinn').addEventListener('click', async () => {
      let nuovaData = null;
      if (!v.ripeti_mesi) { nuovaData = prompt('Nuova scadenza (AAAA-MM-GG), vuoto per archiviarla:', ''); if (nuovaData === null) return; }
      try { await api(`scadenze/${s.id}/rinnova`, { metodo: 'POST', dati: { data: nuovaData || null } }); toast('Fatto 👍'); foglio.chiudi(); vai(S.vista); } catch (e) { errore(e); }
    });
  }
}

/* ================= pediatra e vaccini ================= */
const TIPI = { bilancio: '🩺 Bilancio di salute', vaccino: '💉 Vaccino', visita: '👩‍⚕️ Visita', altro: '📋 Altro' };
async function riduciFoto(f, lato = 1800) {
  const url = URL.createObjectURL(f);
  const img = await new Promise((ok, ko) => { const i = new Image(); i.onload = () => ok(i); i.onerror = ko; i.src = url; });
  const k = Math.min(1, lato / Math.max(img.width, img.height));
  const c = document.createElement('canvas'); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
  c.getContext('2d').drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(url);
  return c.toDataURL('image/jpeg', 0.85);
}
function schedeBimbi() {
  S.bimbiTab = S.bimbiTab || 'pediatra';
  return `<div class="filtri sotto-schede" id="bimbi-tab">${[['pediatra', '🩺 Pediatra'], ['crescita', '📏 Crescita'], ['attivita', '🧸 Attività']]
    .map(([k, t]) => `<button data-bt="${k}" class="${S.bimbiTab === k ? 'attivo' : ''}">${t}</button>`).join('')}</div>`;
}
function legaSchedeBimbi() {
  $('#bimbi-tab').addEventListener('click', (e) => { const b = e.target.closest('[data-bt]'); if (!b) return; S.bimbiTab = b.dataset.bt; vistaPediatra(); });
}
async function vistaPediatra() {
  if (S.bimbiTab === 'crescita') return vistaCrescita();
  if (S.bimbiTab === 'attivita') return vistaAttivita();
  intestazione({ titolo: 'Bimbi', sopra: 'Bilanci di salute, vaccini e visite' });
  let r;
  try { r = await api('pediatra'); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  S.pediatra = r;
  const bimbiNomi = S.stato.bambini.length ? S.stato.bambini : [...new Set(r.appuntamenti.map((a) => a.bambino))];
  const riga = (a) => `<div class="card scad app ${a.fatto ? 'fatto' : a.giorni <= 7 && a.giorni >= 0 ? 'urgente' : ''}" data-app="${a.id}">
      <div class="ico">${a.icona}</div>
      <div class="info"><div style="font-weight:700">${esc(a.titolo)}</div>
        <div class="nota" style="margin:0">${dataIt(a.data, { weekday: 'short', day: 'numeric', month: 'long', year: 'numeric' })}${a.ora ? ` · ${a.ora}` : ''}${a.luogo ? ` · ${esc(a.luogo)}` : ''}</div></div>
      <div class="giorni">${a.fatto ? '✓' : a.giorni < 0 ? '!' : a.giorni === 0 ? '•' : a.giorni}<small>${a.fatto ? 'fatto' : a.giorni < 0 ? 'da segnare' : a.giorni === 0 ? 'oggi' : a.giorni === 1 ? 'giorno' : 'giorni'}</small></div></div>`;
  $('#main').innerHTML = `<div class="dentro">${schedeBimbi()}${bimbiNomi.map((b) => {
    const xs = r.appuntamenti.filter((a) => a.bambino === b);
    const prossimi = xs.filter((a) => !a.fatto), fatti = xs.filter((a) => a.fatto);
    const foto = r.libretto.filter((l) => l.bambino === b);
    return `<div class="sezione"><h2>${esc(b)}</h2><button class="link" data-nuovo="${esc(b)}">＋ Aggiungi</button></div>
      <div class="lista">${prossimi.length ? prossimi.map(riga).join('') : '<p class="nota">Nessun appuntamento in programma.</p>'}</div>
      ${fatti.length ? `<details class="storico"><summary>Storico (${fatti.length})</summary><div class="lista">${fatti.slice(-12).reverse().map(riga).join('')}</div></details>` : ''}
      <div class="libretto">${foto.map((l) => `<button class="foto-lib" data-foto="${l.id}" style="background-image:url('libretto/${l.file}')" aria-label="Foto del libretto"></button>`).join('')}
        <button class="foto-lib aggiungi" data-carica="${esc(b)}">📷<span>Libretto</span></button></div>`;
  }).join('') || '<div class="vuoto">Indica i bambini nelle opzioni dell\'app.</div>'}
  <p class="nota" style="text-align:center;margin-top:16px">Le date le prendi dal libretto o dal pediatra. Ti avviso una settimana prima, la sera prima e la mattina.</p></div>`;
  legaSchedeBimbi();
  $$('[data-nuovo]').forEach((b) => b.addEventListener('click', () => formAppuntamento(null, b.dataset.nuovo)));
  $$('[data-app]').forEach((c) => c.addEventListener('click', () => formAppuntamento(r.appuntamenti.find((a) => a.id === Number(c.dataset.app)))));
  $$('[data-carica]').forEach((b) => b.addEventListener('click', () => {
    const i = document.createElement('input'); i.type = 'file'; i.accept = 'image/*';
    i.onchange = async () => { const f = i.files[0]; if (!f) return; try { toast('Carico…'); await api('libretto', { metodo: 'POST', dati: { bambino: b.dataset.carica, dati: await riduciFoto(f) } }); vistaPediatra(); } catch (e) { errore(e); } };
    i.click();
  }));
  $$('[data-foto]').forEach((b) => b.addEventListener('click', () => {
    const l = r.libretto.find((x) => x.id === Number(b.dataset.foto));
    foglio.apri(`<h2>Libretto di ${esc(l.bambino)}</h2><img src="libretto/${l.file}" alt="" style="width:100%;border-radius:12px">
      <div class="azioni"><button class="btn rosso" id="lb-del">Elimina</button><a class="btn primario" href="libretto/${l.file}" target="_blank" rel="noopener" style="text-align:center;text-decoration:none;color:#fff">Apri</a></div>`);
    $('#lb-del').addEventListener('click', async () => { if (!confirm('Eliminare la foto?')) return; try { await api(`libretto/${l.id}`, { metodo: 'DELETE' }); foglio.chiudi(); vistaPediatra(); } catch (e) { errore(e); } });
  }));
}
function formAppuntamento(a, bambino) {
  const nuovo = !a;
  const v = a || { bambino, tipo: 'bilancio', titolo: '', data: '', ora: '', luogo: '', nota: '', fatto: 0 };
  foglio.apri(`<h2>${nuovo ? `Nuovo per ${esc(v.bambino)}` : esc(v.titolo)}</h2>
    <div class="preset" id="ap-tipo">${Object.entries(TIPI).map(([k, t]) => `<button type="button" data-t="${k}" class="${k === v.tipo ? 'scelta' : ''}">${t}</button>`).join('')}</div>
    <label>Cosa</label><input id="ap-t" value="${esc(v.titolo)}" placeholder="es. Bilancio dei 3 anni, Esavalente 3ª dose">
    <div class="riga"><div><label>Data</label><input id="ap-d" type="date" value="${esc(v.data)}"></div><div><label>Ora</label><input id="ap-o" type="time" value="${esc(v.ora || '')}"></div></div>
    <label>Dove</label><input id="ap-l" value="${esc(v.luogo || '')}" placeholder="es. studio pediatra, distretto">
    <label>Nota</label><input id="ap-n" value="${esc(v.nota || '')}" placeholder="es. portare il libretto, digiuno">
    ${!nuovo ? `<label class="interruttore"><span>Fatto</span><input type="checkbox" id="ap-f" ${v.fatto ? 'checked' : ''}></label>` : ''}
    <div class="azioni">${nuovo ? '<button class="btn" data-chiudi>Annulla</button>' : '<button class="btn rosso" id="ap-del">Elimina</button>'}<button class="btn primario" id="ap-ok">Salva</button></div>`);
  let tipo = v.tipo;
  $('#ap-tipo').addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; tipo = b.dataset.t; $$('#ap-tipo button').forEach((x) => x.classList.toggle('scelta', x === b)); });
  $('#ap-ok').addEventListener('click', async () => {
    const dati = { bambino: v.bambino, tipo, titolo: $('#ap-t').value, data: $('#ap-d').value, ora: $('#ap-o').value, luogo: $('#ap-l').value, nota: $('#ap-n').value, fatto: $('#ap-f')?.checked || false };
    try { await api(nuovo ? 'pediatra' : `pediatra/${a.id}`, { metodo: nuovo ? 'POST' : 'PUT', dati }); toast('Salvato'); foglio.chiudi(); vistaPediatra(); } catch (e) { errore(e); }
  });
  if (!nuovo) $('#ap-del').addEventListener('click', async () => { if (!confirm('Eliminare?')) return; try { await api(`pediatra/${a.id}`, { metodo: 'DELETE' }); foglio.chiudi(); vistaPediatra(); } catch (e) { errore(e); } });
}

/* ================= schede scadenze / compleanni ================= */
function schedeScad() {
  return `<div class="filtri sotto-schede" id="scad-tab">${[['tutto', '🧭 Tutto'], ['scadenze', '🗓️ Scadenze'], ['compleanni', '🎂 Compleanni']]
    .map(([k, t]) => `<button data-st="${k}" class="${(S.scadTab || 'tutto') === k ? 'attivo' : ''}">${t}</button>`).join('')}</div>`;
}
function legaSchedeScad() {
  $('#scad-tab').addEventListener('click', (e) => { const b = e.target.closest('[data-st]'); if (!b) return; S.scadTab = b.dataset.st; vistaScadenze(); });
}

/* ================= compleanni ================= */
async function vistaCompleanni() {
  intestazione({ titolo: 'Compleanni', sopra: 'Auguri e idee regalo' });
  let xs;
  try { xs = await api('compleanni'); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  $('#main').innerHTML = `<div class="dentro">${schedeScad()}
    <div class="lista">${xs.length ? xs.map((c) => `<div class="card scad ${c.giorni <= 7 ? 'urgente' : c.giorni <= 30 ? 'vicina' : ''}" data-comp="${c.id}">
      <div class="ico">${c.giorni === 0 ? '🎉' : '🎂'}</div>
      <div class="info"><div style="font-weight:700">${esc(c.nome)}${c.anni ? ` <span class="nota">· ${c.anni} anni</span>` : ''}</div>
        <div class="nota" style="margin:0">${dataIt(c.prossimo, { weekday: 'short', day: 'numeric', month: 'long' })}${c.relazione ? ` · ${esc(c.relazione)}` : ''}</div>
        ${c.idee ? `<div class="nota" style="margin:2px 0 0">🎁 ${esc(c.idee)}</div>` : ''}</div>
      <div class="giorni">${c.giorni === 0 ? '•' : c.giorni}<small>${c.giorni === 0 ? 'oggi' : c.giorni === 1 ? 'giorno' : 'giorni'}</small></div></div>`).join('')
      : '<div class="vuoto"><div class="grande">🎂</div>Nessun compleanno.<br>Aggiungi parenti e amici: ti avviso una settimana prima e il giorno stesso.</div>'}</div>
    <button class="fab" id="cp-nuovo">＋ Compleanno</button></div>`;
  legaSchedeScad();
  $('#cp-nuovo').addEventListener('click', () => formCompleanno(null));
  $$('[data-comp]').forEach((c) => c.addEventListener('click', () => formCompleanno(xs.find((x) => x.id === Number(c.dataset.comp)))));
}
function formCompleanno(c) {
  const nuovo = !c;
  const data = c ? `${c.anno || 2000}-${String(c.mese).padStart(2, '0')}-${String(c.giorno).padStart(2, '0')}` : '';
  foglio.apri(`<h2>${nuovo ? 'Nuovo compleanno' : esc(c.nome)}</h2>
    <label>Nome</label><input id="cp-n" value="${esc(c?.nome || '')}" placeholder="es. nonna Maria">
    <div class="riga"><div><label>Data di nascita</label><input id="cp-d" type="date" value="${data}"></div>
      <div><label>Chi è</label><input id="cp-r" value="${esc(c?.relazione || '')}" placeholder="es. zia, amico"></div></div>
    <label class="interruttore"><span>Conosco l'anno (per contare gli anni)</span><input type="checkbox" id="cp-a" ${!c || c.anno ? 'checked' : ''}></label>
    <label>Idee regalo</label><textarea id="cp-i" rows="2" placeholder="segnale quando ti vengono in mente">${esc(c?.idee || '')}</textarea>
    <div class="azioni">${nuovo ? '<button class="btn" data-chiudi>Annulla</button>' : '<button class="btn rosso" id="cp-del">Elimina</button>'}<button class="btn primario" id="cp-ok">Salva</button></div>`);
  $('#cp-ok').addEventListener('click', async () => {
    const dati = { nome: $('#cp-n').value, data: $('#cp-d').value, relazione: $('#cp-r').value, idee: $('#cp-i').value, anno_noto: $('#cp-a').checked };
    try { await api(nuovo ? 'compleanni' : `compleanni/${c.id}`, { metodo: nuovo ? 'POST' : 'PUT', dati }); toast('Salvato'); foglio.chiudi(); vistaCompleanni(); } catch (e) { errore(e); }
  });
  if (!nuovo) $('#cp-del').addEventListener('click', async () => { if (!confirm(`Eliminare ${c.nome}?`)) return; try { await api(`compleanni/${c.id}`, { metodo: 'DELETE' }); foglio.chiudi(); vistaCompleanni(); } catch (e) { errore(e); } });
}

/* ================= crescita ================= */
function graficoCrescita(b, campo, unita) {
  const curve = b.curve?.[campo];
  const punti = b.misure.filter((m) => m[campo] != null && m.mesi != null);
  if (!curve) return '<p class="nota">Indica data di nascita e sesso per confrontare con le curve OMS.</p>';
  const ultimoMese = Math.max(12, ...punti.map((p) => p.mesi), b.eta_mesi || 0);
  const fine = Math.min(60, Math.ceil((ultimoMese + 6) / 6) * 6);
  const W = 340, H = 190, pad = 26;
  const vals = [...curve.p3.slice(0, fine + 1), ...curve.p97.slice(0, fine + 1), ...punti.map((p) => p[campo])];
  const min = Math.floor(Math.min(...vals)), max = Math.ceil(Math.max(...vals));
  const x = (m) => pad + (m / fine) * (W - pad - 6), y = (v) => H - 18 - ((v - min) / (max - min || 1)) * (H - 30);
  const linea = (arr) => arr.slice(0, fine + 1).map((v, m) => `${m ? 'L' : 'M'}${x(m).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  const fascia = `${linea(curve.p3)} ${curve.p97.slice(0, fine + 1).map((v, m) => [m, v]).reverse().map(([m, v]) => `L${x(m).toFixed(1)},${y(v).toFixed(1)}`).join(' ')} Z`;
  const tacche = [];
  for (let m = 0; m <= fine; m += fine > 24 ? 12 : 6) tacche.push(`<text x="${x(m)}" y="${H - 4}" text-anchor="middle">${m < 24 ? `${m}m` : `${m / 12}a`}</text>`);
  return `<svg class="crescita" viewBox="0 0 ${W} ${H}">
    <path d="${fascia}" fill="var(--salvia)" opacity=".12"/>
    <path d="${linea(curve.p15)}" fill="none" stroke="var(--salvia)" stroke-opacity=".45" stroke-dasharray="3 3"/>
    <path d="${linea(curve.p85)}" fill="none" stroke="var(--salvia)" stroke-opacity=".45" stroke-dasharray="3 3"/>
    <path d="${linea(curve.p50)}" fill="none" stroke="var(--salvia-scura)" stroke-opacity=".6"/>
    ${punti.length > 1 ? `<path d="${punti.map((p, i) => `${i ? 'L' : 'M'}${x(p.mesi).toFixed(1)},${y(p[campo]).toFixed(1)}`).join(' ')}" fill="none" stroke="var(--terracotta)" stroke-width="2"/>` : ''}
    ${punti.map((p) => `<circle cx="${x(p.mesi)}" cy="${y(p[campo])}" r="3.5" fill="var(--terracotta)"/>`).join('')}
    ${tacche.join('')}<text x="2" y="12">${unita}</text>
  </svg>`;
}
async function vistaCrescita() {
  intestazione({ titolo: 'Bimbi', sopra: 'Peso e altezza sulle curve OMS' });
  let r;
  try { r = await api('crescita'); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  const eta = (m) => (m == null ? '' : m < 24 ? `${Math.floor(m)} mesi` : `${Math.floor(m / 12)} anni${Math.floor(m % 12) ? ` e ${Math.floor(m % 12)} mesi` : ''}`);
  $('#main').innerHTML = `<div class="dentro">${schedeBimbi()}${r.bimbi.map((b) => `
    <div class="card crescita-card">
      <div class="testa-c"><div><h3>${b.sesso === 'f' ? '👧' : b.sesso === 'm' ? '👦' : '🧒'} ${esc(b.nome)}</h3>
        <div class="nota" style="margin:0">${b.nascita ? eta(b.eta_mesi) : 'data di nascita da indicare'}</div></div>
        <button class="link" data-profilo="${esc(b.nome)}">Profilo</button></div>
      <div class="numeri">
        <div><small>Peso</small><b>${b.peso ? `${String(b.peso.peso).replace('.', ',')} kg` : '—'}</b>${b.peso?.perc_peso != null ? `<span>${b.peso.perc_peso}º percentile</span>` : ''}${b.peso ? `<span>al ${dataIt(b.peso.data)}</span>` : ''}</div>
        <div><small>Altezza</small><b>${b.altezza ? `${String(b.altezza.altezza).replace('.', ',')} cm` : '—'}</b>${b.altezza?.perc_altezza != null ? `<span>${b.altezza.perc_altezza}º percentile</span>` : ''}${b.altezza ? `<span>al ${dataIt(b.altezza.data)}</span>` : ''}</div>
      </div>
      <details open><summary>Peso</summary>${graficoCrescita(b, 'peso', 'kg')}</details>
      <details><summary>Altezza</summary>${graficoCrescita(b, 'altezza', 'cm')}</details>
      ${b.misure.length ? `<details><summary>Tutte le misure (${b.misure.length})</summary><table class="tabella">${b.misure.slice().reverse().map((m) => `<tr><td>${dataIt(m.data)}</td><td>${m.peso ? `${String(m.peso).replace('.', ',')} kg` : ''}</td><td>${m.altezza ? `${String(m.altezza).replace('.', ',')} cm` : ''}</td><td><button class="link" data-delm="${m.id}">×</button></td></tr>`).join('')}</table></details>` : ''}
      <div class="azioni"><button class="btn primario largo" data-misura="${esc(b.nome)}">＋ Nuova misura</button></div>
    </div>`).join('') || '<div class="vuoto">Indica i bambini nelle opzioni dell\'app.</div>'}
    <p class="nota" style="text-align:center">Curve OMS 0–5 anni: fascia tra 3º e 97º percentile, linea centrale = 50º. Indicazione orientativa: per dubbi sulla crescita senti il pediatra. Il peso più recente passa anche alla sezione Salute di Magazzino.</p></div>`;
  legaSchedeBimbi();
  $$('[data-misura]').forEach((b) => b.addEventListener('click', () => {
    foglio.apri(`<h2>Misura di ${esc(b.dataset.misura)}</h2>
      <div class="riga"><div><label>Peso (kg)</label><input id="ms-p" type="number" inputmode="decimal" step="0.01"></div><div><label>Altezza (cm)</label><input id="ms-a" type="number" inputmode="decimal" step="0.1"></div></div>
      <label>Data</label><input id="ms-d" type="date" value="${oggiISO()}">
      <div class="azioni"><button class="btn" data-chiudi>Annulla</button><button class="btn primario" id="ms-ok">Salva</button></div>`);
    $('#ms-ok').addEventListener('click', async () => {
      try { await api('misure', { metodo: 'POST', dati: { bambino: b.dataset.misura, peso: $('#ms-p').value, altezza: $('#ms-a').value, data: $('#ms-d').value } }); foglio.chiudi(); toast('Salvato'); vistaCrescita(); } catch (e) { errore(e); }
    });
  }));
  $$('[data-delm]').forEach((b) => b.addEventListener('click', async () => { if (!confirm('Eliminare la misura?')) return; try { await api(`misure/${b.dataset.delm}`, { metodo: 'DELETE' }); vistaCrescita(); } catch (e) { errore(e); } }));
  $$('[data-profilo]').forEach((b) => b.addEventListener('click', () => {
    const x = r.bimbi.find((y) => y.nome === b.dataset.profilo);
    foglio.apri(`<h2>${esc(x.nome)}</h2>
      <label>Data di nascita</label><input id="pf-n" type="date" value="${esc(x.nascita || '')}">
      <label>Curve</label><div class="preset" id="pf-s"><button type="button" data-s="f" class="${x.sesso === 'f' ? 'scelta' : ''}">👧 Femmina</button><button type="button" data-s="m" class="${x.sesso === 'm' ? 'scelta' : ''}">👦 Maschio</button></div>
      <div class="azioni"><button class="btn" data-chiudi>Annulla</button><button class="btn primario" id="pf-ok">Salva</button></div>`);
    let sesso = x.sesso;
    $('#pf-s').addEventListener('click', (e) => { const t = e.target.closest('[data-s]'); if (!t) return; sesso = t.dataset.s; $$('#pf-s button').forEach((y) => y.classList.toggle('scelta', y === t)); });
    $('#pf-ok').addEventListener('click', async () => { try { await api(`crescita/${encodeURIComponent(x.nome)}`, { metodo: 'PUT', dati: { nascita: $('#pf-n').value, sesso } }); foglio.chiudi(); vistaCrescita(); } catch (e) { errore(e); } });
  }));
}

/* ================= attività ================= */
const GG = ['Lun', 'Mar', 'Mer', 'Gio', 'Ven', 'Sab', 'Dom'];
async function vistaAttivita() {
  intestazione({ titolo: 'Bimbi', sopra: 'Corsi, feste, uscite e chi accompagna' });
  let r;
  try { r = await api('attivita'); } catch (e) { $('#main').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  const settimana = Object.entries(r.settimana);
  $('#main').innerHTML = `<div class="dentro">${schedeBimbi()}
    <div class="sezione"><h2>Prossimi 7 giorni</h2></div>
    <div class="card" style="padding:6px 14px"><table class="tabella">${settimana.map(([g, xs]) => `<tr><td style="white-space:nowrap">${g === oggiISO() ? '<b>Oggi</b>' : dataIt(g, { weekday: 'short', day: 'numeric' })}</td><td>${xs.length ? xs.map((a) => `<div>${a.ora_inizio ? `<b>${a.ora_inizio}</b> ` : ''}${esc(a.titolo)}${a.bambini ? ` · ${esc(a.bambini)}` : ''}${a.porta || a.ritira ? `<span class="nota"> · ${a.porta ? `porta ${esc(a.porta)}` : ''}${a.porta && a.ritira ? ', ' : ''}${a.ritira ? `ritira ${esc(a.ritira)}` : ''}</span>` : ''}</div>`).join('') : '<span class="nota">—</span>'}</td></tr>`).join('')}</table></div>
    <div class="sezione"><h2>Tutte</h2></div>
    <div class="lista">${r.attivita.map((a) => `<div class="card scad" data-att="${a.id}"><div class="ico">${a.ricorrente ? '🔁' : '📅'}</div>
      <div class="info"><div style="font-weight:700">${esc(a.titolo)}</div><div class="nota" style="margin:0">${a.ricorrente ? a.giorni_lista.map((g) => GG[g]).join(', ') : dataIt(a.data)}${a.ora_inizio ? ` · ${a.ora_inizio}${a.ora_fine ? `–${a.ora_fine}` : ''}` : ''}${a.luogo ? ` · ${esc(a.luogo)}` : ''}${a.bambini ? ` · ${esc(a.bambini)}` : ''}</div></div></div>`).join('') || '<p class="nota">Nessuna attività. Aggiungi corsi, feste o uscite: ti avviso la sera prima.</p>'}</div>
    <button class="fab" id="at-nuova">＋ Attività</button></div>`;
  legaSchedeBimbi();
  $('#at-nuova').addEventListener('click', () => formAttivita(null));
  $$('[data-att]').forEach((c) => c.addEventListener('click', () => formAttivita(r.attivita.find((a) => a.id === Number(c.dataset.att)))));
}
function formAttivita(a) {
  const nuova = !a;
  const v = a || { titolo: '', ricorrente: 1, giorni_lista: [], data: '', ora_inizio: '', ora_fine: '', luogo: '', porta: '', ritira: '', bambini: '', nota: '' };
  const bimbiSel = (v.bambini || '').split(',').map((x) => x.trim()).filter(Boolean);
  const persone = S.stato.persone;
  foglio.apri(`<h2>${nuova ? 'Nuova attività' : esc(v.titolo)}</h2>
    <label>Cosa</label><input id="at-t" value="${esc(v.titolo)}" placeholder="es. Nuoto, festa di Luca">
    <label>Chi</label><div class="preset" id="at-b">${S.stato.bambini.map((b) => `<button type="button" class="${bimbiSel.includes(b) ? 'scelta' : ''}">${esc(b)}</button>`).join('')}</div>
    <div class="preset" id="at-tipo"><button type="button" data-r="1" class="${v.ricorrente ? 'scelta' : ''}">🔁 Ogni settimana</button><button type="button" data-r="0" class="${!v.ricorrente ? 'scelta' : ''}">📅 Una volta</button></div>
    <div id="at-ric" ${v.ricorrente ? '' : 'hidden'}><label>Giorni</label><div class="preset" id="at-g">${GG.map((g, i) => `<button type="button" data-g="${i}" class="${v.giorni_lista.includes(i) ? 'scelta' : ''}">${g}</button>`).join('')}</div>
      <div class="riga"><div><label>Dal</label><input id="at-dal" type="date" value="${esc(v.dal || '')}"></div><div><label>Al</label><input id="at-al" type="date" value="${esc(v.al || '')}"></div></div></div>
    <div id="at-una" ${v.ricorrente ? 'hidden' : ''}><label>Data</label><input id="at-d" type="date" value="${esc(v.data || '')}"></div>
    <div class="riga"><div><label>Dalle</label><input id="at-oi" type="time" value="${esc(v.ora_inizio || '')}"></div><div><label>Alle</label><input id="at-of" type="time" value="${esc(v.ora_fine || '')}"></div></div>
    <label>Dove</label><input id="at-l" value="${esc(v.luogo || '')}">
    <div class="riga"><div><label>Porta</label><input id="at-p" list="at-pers" value="${esc(v.porta || '')}"></div><div><label>Ritira</label><input id="at-ri" list="at-pers" value="${esc(v.ritira || '')}"></div></div>
    <datalist id="at-pers">${[...persone, 'Nonni', 'Babysitter'].map((p) => `<option value="${esc(p)}">`).join('')}</datalist>
    <label>Nota</label><input id="at-n" value="${esc(v.nota || '')}" placeholder="es. portare costume e cuffia">
    <div class="azioni">${nuova ? '<button class="btn" data-chiudi>Annulla</button>' : '<button class="btn rosso" id="at-del">Elimina</button>'}<button class="btn primario" id="at-ok">Salva</button></div>`);
  let ric = !!v.ricorrente;
  const toggle = (id) => $(id).addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) b.classList.toggle('scelta'); });
  toggle('#at-b'); toggle('#at-g');
  $('#at-tipo').addEventListener('click', (e) => { const b = e.target.closest('[data-r]'); if (!b) return; ric = b.dataset.r === '1'; $$('#at-tipo button').forEach((x) => x.classList.toggle('scelta', x === b)); $('#at-ric').hidden = !ric; $('#at-una').hidden = ric; });
  $('#at-ok').addEventListener('click', async () => {
    const dati = { titolo: $('#at-t').value, ricorrente: ric, giorni: $$('#at-g .scelta').map((b) => b.dataset.g), data: $('#at-d').value, dal: $('#at-dal').value, al: $('#at-al').value,
      ora_inizio: $('#at-oi').value, ora_fine: $('#at-of').value, luogo: $('#at-l').value, porta: $('#at-p').value, ritira: $('#at-ri').value, nota: $('#at-n').value,
      bambini: $$('#at-b .scelta').map((b) => b.textContent) };
    try { await api(nuova ? 'attivita' : `attivita/${a.id}`, { metodo: nuova ? 'POST' : 'PUT', dati }); toast('Salvato'); foglio.chiudi(); vistaAttivita(); } catch (e) { errore(e); }
  });
  if (!nuova) $('#at-del').addEventListener('click', async () => { if (!confirm('Eliminare?')) return; try { await api(`attivita/${a.id}`, { metodo: 'DELETE' }); foglio.chiudi(); vistaAttivita(); } catch (e) { errore(e); } });
}

/* ================= avvio ================= */
(async function avvio() {
  try { S.stato = await api('stato'); vai('oggi'); } catch (e) { $('#main').innerHTML = `<div class="vuoto">Errore di avvio: ${esc(e.message)}</div>`; }
})();
document.addEventListener('visibilitychange', () => { if (!document.hidden && $('#foglio').hidden) vai(S.vista); });
