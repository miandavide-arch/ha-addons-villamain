'use strict';

/* ================= utilità ================= */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = (n) => (Math.round((Number(n) || 0) * 1000) / 1000).toLocaleString('it-IT');
const euro = (n) => (n == null ? '' : '€ ' + Number(n).toLocaleString('it-IT', { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const oggi = () => new Date().toISOString().slice(0, 10);
const dataIt = (s) => (s ? new Date(s.length <= 10 ? s + 'T00:00:00' : s).toLocaleDateString('it-IT', { day: '2-digit', month: '2-digit', year: '2-digit' }) : '');
const giorniA = (s) => Math.round((new Date(s + 'T00:00:00') - new Date(oggi() + 'T00:00:00')) / 86400000);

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
  toastTimer = setTimeout(() => (t.hidden = true), errore ? 4500 : 2500);
}
const errore = (e) => toast(e.message || String(e), true);

function caricaScript(src) {
  return new Promise((ok, ko) => {
    const s = document.createElement('script');
    s.src = src;
    s.onload = ok;
    s.onerror = () => ko(new Error('Impossibile caricare ' + src));
    document.head.appendChild(s);
  });
}

function fotoUrl(p) {
  return p && p.foto ? p.foto : null;
}
function thumb(p, cls = 'thumb') {
  const u = fotoUrl(p);
  const icona = { Alimentari: '🥫', Casa: '🧴', Persona: '🧼' }[p?.categoria] || '📦';
  return u ? `<img class="${cls}" src="${esc(u)}" alt="" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'${cls}',textContent:'${icona}'}))">`
    : `<div class="${cls}">${icona}</div>`;
}

/* ================= stato ================= */
const S = {
  vista: 'scorte',
  stato: null,
  prodotti: [],
  filtro: { testo: '', categoria: '', posizione: '', daComprare: false },
  modoScan: 'carico',
};

/* ================= foglio (bottom sheet) ================= */
const foglio = {
  apri(html, onChiudi) {
    $('#foglio-contenuto').innerHTML = html;
    $('#foglio').hidden = false;
    document.body.style.overflow = 'hidden';
    this.onChiudi = onChiudi;
  },
  chiudi() {
    if ($('#foglio').hidden) return;
    $('#foglio').hidden = true;
    document.body.style.overflow = '';
    const cb = this.onChiudi;
    this.onChiudi = null;
    if (cb) cb();
  },
  get el() { return $('#foglio-contenuto'); },
};
document.addEventListener('click', (e) => { if (e.target.matches('[data-chiudi]')) foglio.chiudi(); });

/* ================= dati ================= */
async function caricaStato() {
  S.stato = await api('stato');
}
async function caricaProdotti() {
  S.prodotti = await api('prodotti');
  aggiornaBadge();
}
async function aggiornaBadge() {
  const avvisi = S.prodotti.filter((p) => p.sotto_scorta || (p.prossima_scadenza && giorniA(p.prossima_scadenza) <= (S.stato?.giorni_preavviso ?? 3))).length;
  const b = $('#badge-avvisi');
  b.textContent = avvisi;
  b.hidden = !avvisi;
}

/* ================= navigazione ================= */
const TITOLI = { scorte: 'Scorte', scansiona: 'Scansiona', spesa: 'Lista della spesa', avvisi: 'Avvisi', impostazioni: 'Impostazioni' };
function vai(vista) {
  if (S.vista === 'scansiona' && vista !== 'scansiona') Scanner.ferma();
  S.vista = vista;
  $('#titolo').textContent = TITOLI[vista];
  $$('.tabbar button').forEach((b) => b.classList.toggle('attivo', b.dataset.vista === vista));
  window.scrollTo(0, 0);
  ({ scorte: vistaScorte, scansiona: vistaScansiona, spesa: vistaSpesa, avvisi: vistaAvvisi, impostazioni: vistaImpostazioni })[vista]();
}
$$('.tabbar button').forEach((b) => b.addEventListener('click', () => vai(b.dataset.vista)));
$('#btn-impostazioni').addEventListener('click', () => vai('impostazioni'));

/* ================= vista scorte ================= */
function prodottiFiltrati() {
  const f = S.filtro;
  const t = f.testo.trim().toLowerCase();
  return S.prodotti.filter((p) =>
    (!t || [p.nome, p.marca, p.barcode, p.nome_lista].some((v) => (v || '').toLowerCase().includes(t))) &&
    (!f.categoria || p.categoria === f.categoria) &&
    (!f.posizione || String(p.posizione_id) === f.posizione) &&
    (!f.daComprare || p.sotto_scorta));
}

function etichetteProdotto(p) {
  const out = [];
  if (p.sotto_scorta) out.push('<span class="tag rosso">Da comprare</span>');
  if (p.prossima_scadenza) {
    const g = giorniA(p.prossima_scadenza);
    if (g < 0) out.push(`<span class="tag rosso">Scaduto ${dataIt(p.prossima_scadenza)}</span>`);
    else if (g <= (S.stato?.giorni_preavviso ?? 3)) out.push(`<span class="tag arancio">Scade ${g === 0 ? 'oggi' : g === 1 ? 'domani' : dataIt(p.prossima_scadenza)}</span>`);
  }
  return out.join('');
}

function rigaProdotto(p) {
  return `<div class="card prodotto" data-id="${p.id}">
    ${thumb(p)}
    <div class="info">
      <div class="nome">${esc(p.nome)}</div>
      <div class="sotto">${esc([p.posizione, p.marca].filter(Boolean).join(' · ') || p.categoria)}</div>
      <div class="etichette">${etichetteProdotto(p)}</div>
    </div>
    <div class="contatore">
      <button class="tondo" data-meno="${p.id}" aria-label="Scarica uno">−</button>
      <div class="q">${fmt(p.giacenza)}<small>${esc(p.unita)}</small></div>
      <button class="tondo" data-piu="${p.id}" aria-label="Carica uno">+</button>
    </div>
  </div>`;
}

function vistaScorte() {
  const st = S.stato;
  const f = S.filtro;
  $('#main').innerHTML = `
    <div class="cerca"><input id="f-testo" type="search" placeholder="Cerca prodotto, marca o codice" value="${esc(f.testo)}"></div>
    <div class="chips" id="f-cat">
      <button class="chip ${!f.categoria ? 'attivo' : ''}" data-cat="">Tutti</button>
      ${st.categorie.map((c) => `<button class="chip ${f.categoria === c ? 'attivo' : ''}" data-cat="${esc(c)}">${esc(c)}</button>`).join('')}
      <button class="chip ${f.daComprare ? 'attivo' : ''}" data-dacomprare>Da comprare</button>
    </div>
    <div class="chips" id="f-pos">
      <button class="chip ${!f.posizione ? 'attivo' : ''}" data-pos="">Ovunque</button>
      ${st.posizioni.map((p) => `<button class="chip ${f.posizione === String(p.id) ? 'attivo' : ''}" data-pos="${p.id}">${esc(p.nome)}</button>`).join('')}
    </div>
    <div class="lista" id="lista-prodotti"></div>
    <button class="fab" id="btn-nuovo" aria-label="Nuovo prodotto">+</button>`;
  disegnaListaProdotti();
  $('#f-testo').addEventListener('input', (e) => { f.testo = e.target.value; disegnaListaProdotti(); });
  $('#f-cat').addEventListener('click', (e) => {
    const b = e.target.closest('.chip');
    if (!b) return;
    if (b.hasAttribute('data-dacomprare')) f.daComprare = !f.daComprare;
    else f.categoria = b.dataset.cat;
    vistaScorte();
  });
  $('#f-pos').addEventListener('click', (e) => {
    const b = e.target.closest('.chip');
    if (!b) return;
    f.posizione = b.dataset.pos;
    vistaScorte();
  });
  $('#btn-nuovo').addEventListener('click', () => apriFormProdotto(null));
}

function disegnaListaProdotti() {
  const el = $('#lista-prodotti');
  if (!el) return;
  const lista = prodottiFiltrati();
  if (!S.prodotti.length) {
    el.innerHTML = `<div class="vuoto"><div class="grande">📦</div><p>Il magazzino è vuoto.</p>
      <p>Vai su <b>Scansiona</b> e passa i codici a barre dei prodotti di casa, oppure tocca <b>+</b> per aggiungerli a mano.</p></div>`;
    return;
  }
  el.innerHTML = lista.length ? lista.map(rigaProdotto).join('') : '<div class="vuoto">Nessun prodotto con questi filtri.</div>';
}

document.addEventListener('click', async (e) => {
  const piu = e.target.closest('[data-piu]');
  const meno = e.target.closest('[data-meno]');
  if (piu || meno) {
    e.stopPropagation();
    const id = (piu || meno).dataset[piu ? 'piu' : 'meno'];
    try {
      await api(`prodotti/${id}/movimento`, { metodo: 'POST', dati: { tipo: piu ? 'carico' : 'scarico', quantita: 1 } });
      await caricaProdotti();
      if (S.vista === 'scorte') disegnaListaProdotti();
    } catch (err) { errore(err); }
    return;
  }
  const card = e.target.closest('.prodotto[data-id]');
  if (card && !$('#foglio').contains(card)) apriDettaglio(card.dataset.id);
});

/* ================= dettaglio prodotto ================= */
async function apriDettaglio(id) {
  let p;
  try { p = await api(`prodotti/${id}`); } catch (e) { return errore(e); }
  mostraDettaglio(p);
}

function mostraDettaglio(p) {
  const st = S.stato;
  const lotti = p.lotti.length ? `<table class="tabella">${p.lotti.map((l) => `<tr>
      <td>${fmt(l.quantita)} ${esc(p.unita)}</td>
      <td>${l.scadenza ? `scade ${dataIt(l.scadenza)} ${giorniA(l.scadenza) < 0 ? '<span class="tag rosso">scaduto</span>' : giorniA(l.scadenza) <= st.giorni_preavviso ? '<span class="tag arancio">presto</span>' : ''}` : '<span class="sotto">senza scadenza</span>'}</td>
      <td><button class="btn piccolo rosso" data-butta="${l.id}">Butta</button></td></tr>`).join('')}</table>` : '<p class="nota">Nessuna confezione in magazzino.</p>';
  const prezzi = p.prezzi.length ? `<table class="tabella">${p.prezzi.slice(0, 8).map((x) => `<tr>
      <td>${dataIt(x.data)}</td><td>${x.fonte === 'keepa' ? '<span class="tag blu">Keepa</span>' : esc(x.nota || 'manuale')}</td><td><b>${euro(x.prezzo)}</b></td></tr>`).join('')}</table>` : '<p class="nota">Nessun prezzo registrato.</p>';
  const linkAmazon = p.link_amazon || (p.asin ? `https://www.${st.dominio_amazon}/dp/${p.asin}` : null);
  const linkKeepa = p.asin ? `https://keepa.com/#!product/${st.keepa_dominio}-${p.asin}` : null;

  foglio.apri(`
    <div class="testa">${thumb(p)}<div style="min-width:0">
      <h2>${esc(p.nome)}</h2>
      <div class="sotto">${esc([p.marca, p.categoria, p.posizione].filter(Boolean).join(' · '))}</div>
      <div class="etichette">${etichetteProdotto(p)}</div>
    </div></div>
    <div class="giacenza">
      <button class="tondo" data-mov="scarico" aria-label="Scarica uno">−</button>
      <div class="q">${fmt(p.giacenza)}<small>${esc(p.unita)}${p.scorta_min ? ` · avviso a ${fmt(p.scorta_min)}` : ''}</small></div>
      <button class="tondo" data-mov="carico" aria-label="Carica uno">+</button>
    </div>
    <div class="azioni">
      <button class="btn primario" id="d-carica">Carica…</button>
      <button class="btn" id="d-scarica">Scarica…</button>
      <button class="btn" id="d-imposta">Conta</button>
    </div>
    <div class="azioni"><button class="btn largo" id="d-spesa">🛒 Aggiungi alla spesa</button></div>

    <div class="sezione">Confezioni e scadenze</div>${lotti}
    <div class="sezione">Prezzi <button class="btn piccolo" id="d-prezzo">+ Prezzo</button></div>${prezzi}
    ${p.prezzo_target ? `<p class="nota">Prezzo target: <b>${euro(p.prezzo_target)}</b> (impostalo anche su Keepa).</p>` : ''}
    <div class="collegamenti">
      ${linkAmazon ? `<a href="${esc(linkAmazon)}" target="_blank" rel="noopener">Amazon ↗</a>` : ''}
      ${linkKeepa ? `<a href="${esc(linkKeepa)}" target="_blank" rel="noopener">Keepa ↗</a>` : ''}
    </div>
    ${p.note ? `<p class="nota">${esc(p.note)}</p>` : ''}
    <div class="sezione">Ultimi movimenti</div>
    ${p.movimenti.length ? `<table class="tabella">${p.movimenti.slice(0, 8).map((m) => `<tr><td>${dataIt(m.data)}</td><td>${esc(m.origine || '')}</td><td>${m.tipo === 'carico' ? '+' : '−'}${fmt(m.quantita)}</td></tr>`).join('')}</table>` : '<p class="nota">Nessun movimento.</p>'}
    <div class="azioni">
      <button class="btn" id="d-modifica">✏️ Modifica</button>
      <button class="btn" id="d-foto">📷 Foto</button>
    </div>
    <input type="file" id="d-file" accept="image/*" capture="environment" hidden>
  `, () => { caricaProdotti().then(() => S.vista === 'scorte' && disegnaListaProdotti()); });

  const el = foglio.el;
  const ricarica = (nuovo) => mostraDettaglio(nuovo);
  $$('[data-mov]', el).forEach((b) => b.addEventListener('click', async () => {
    try { ricarica(await api(`prodotti/${p.id}/movimento`, { metodo: 'POST', dati: { tipo: b.dataset.mov, quantita: 1 } })); } catch (e) { errore(e); }
  }));
  $('#d-carica', el).addEventListener('click', () => chiediMovimento(p, 'carico'));
  $('#d-scarica', el).addEventListener('click', () => chiediMovimento(p, 'scarico'));
  $('#d-imposta', el).addEventListener('click', () => chiediMovimento(p, 'imposta'));
  $('#d-spesa', el).addEventListener('click', async () => {
    try {
      const r = await api(`prodotti/${p.id}/spesa`, { metodo: 'POST' });
      toast(r.aggiunto ? 'Aggiunto alla lista della spesa' : 'È già nella lista della spesa');
    } catch (e) { errore(e); }
  });
  $$('[data-butta]', el).forEach((b) => b.addEventListener('click', async () => {
    if (!confirm('Togliere questa confezione dal magazzino (buttata/scaduta)?')) return;
    try { ricarica(await api(`lotti/${b.dataset.butta}/elimina`, { metodo: 'POST' })); } catch (e) { errore(e); }
  }));
  $('#d-prezzo', el).addEventListener('click', async () => {
    const v = prompt(`Prezzo pagato per ${p.nome} (€):`, p.ultimo_prezzo ?? '');
    if (!v) return;
    const nota = prompt('Dove? (es. Lidl, Amazon) – facoltativo', '') || '';
    try { ricarica(await api(`prodotti/${p.id}/prezzo`, { metodo: 'POST', dati: { prezzo: v, nota } })); } catch (e) { errore(e); }
  });
  $('#d-modifica', el).addEventListener('click', () => apriFormProdotto(p));
  $('#d-foto', el).addEventListener('click', () => $('#d-file', el).click());
  $('#d-file', el).addEventListener('change', async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try {
      const dati = await riduciFoto(f);
      ricarica(await api(`prodotti/${p.id}/foto`, { metodo: 'POST', dati: { dati } }));
      toast('Foto salvata');
    } catch (err) { errore(err); }
  });
}

function chiediMovimento(p, tipo, { origine = 'manuale', dopo } = {}) {
  const titoli = { carico: 'Carica', scarico: 'Scarica', imposta: 'Quante ne hai adesso?' };
  const conScadenza = tipo !== 'scarico';
  const iniziale = tipo === 'imposta' ? p.giacenza : 1;
  foglio.apri(`
    <div class="testa">${thumb(p)}<div><h2>${titoli[tipo]}</h2><div class="sotto">${esc(p.nome)} · ora ${fmt(p.giacenza)} ${esc(p.unita)}</div></div></div>
    <div class="giacenza">
      <button class="tondo" data-delta="-1">−</button>
      <input id="m-q" type="number" inputmode="decimal" min="0" step="any" value="${iniziale}" style="width:110px;text-align:center;font-size:28px;font-weight:700">
      <button class="tondo" data-delta="1">+</button>
    </div>
    <p class="nota" style="text-align:center">${esc(p.unita)}</p>
    ${conScadenza ? `<label for="m-scad">Scadenza (facoltativa)</label><input id="m-scad" type="date" min="${oggi()}">` : ''}
    <div class="azioni"><button class="btn" data-chiudi>Annulla</button><button class="btn primario" id="m-ok">Conferma</button></div>
  `);
  const el = foglio.el;
  const inp = $('#m-q', el);
  $$('[data-delta]', el).forEach((b) => b.addEventListener('click', () => {
    inp.value = Math.max(0, (parseFloat(inp.value.replace(',', '.')) || 0) + Number(b.dataset.delta));
  }));
  $('#m-ok', el).addEventListener('click', async () => {
    const dati = { tipo, quantita: inp.value.replace(',', '.'), origine };
    if (conScadenza) dati.scadenza = $('#m-scad', el).value || null;
    try {
      const nuovo = await api(`prodotti/${p.id}/movimento`, { metodo: 'POST', dati });
      toast(`${nuovo.nome}: ora ${fmt(nuovo.giacenza)} ${nuovo.unita}`);
      if (dopo) { foglio.onChiudi = null; foglio.chiudi(); await caricaProdotti(); dopo(nuovo); }
      else mostraDettaglio(nuovo);
    } catch (e) { errore(e); }
  });
}

/* ================= form prodotto ================= */
function apriFormProdotto(p, { barcode = '', suggerimento = null, dopo } = {}) {
  const st = S.stato;
  const nuovo = !p;
  const v = p || { nome: suggerimento?.nome || '', marca: suggerimento?.marca || '', categoria: suggerimento?.categoria || 'Alimentari', unita: 'pz', scorta_min: 1, barcode, foto: suggerimento?.foto || '' };
  const unita = ['pz', 'conf', 'bottiglie', 'rotoli', 'kg', 'g', 'l', 'ml'];
  foglio.apri(`
    <h2>${nuovo ? 'Nuovo prodotto' : 'Modifica prodotto'}</h2>
    ${suggerimento ? `<p class="nota">Dati trovati su ${esc(suggerimento.fonte)}: controllali.</p>` : ''}
    ${barcode && !suggerimento && nuovo ? `<p class="nota">Codice ${esc(barcode)} non trovato online: scrivi tu il nome.</p>` : ''}
    <form id="fp" autocomplete="off">
      <label>Nome *</label><input name="nome" required value="${esc(v.nome)}" placeholder="es. Latte intero 1 l">
      <div class="riga">
        <div><label>Marca</label><input name="marca" value="${esc(v.marca || '')}"></div>
        <div><label>Categoria</label><select name="categoria">${st.categorie.map((c) => `<option ${v.categoria === c ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select></div>
      </div>
      <div class="riga">
        <div><label>Dove si trova</label><select name="posizione_id"><option value="">—</option>${st.posizioni.map((x) => `<option value="${x.id}" ${v.posizione_id === x.id ? 'selected' : ''}>${esc(x.nome)}</option>`).join('')}</select></div>
        <div><label>Unità</label><input name="unita" list="unita" value="${esc(v.unita)}"><datalist id="unita">${unita.map((u) => `<option value="${u}">`).join('')}</datalist></div>
      </div>
      <label>Avvisami quando ne restano (o meno)</label><input name="scorta_min" type="number" inputmode="decimal" min="0" step="any" value="${v.scorta_min ?? 0}">
      ${nuovo ? `<div class="riga">
        <div><label>Quantità che hai ora</label><input name="quantita_iniziale" type="number" inputmode="decimal" min="0" step="any" value="1"></div>
        <div><label>Scadenza</label><input name="scadenza" type="date"></div>
      </div>` : ''}
      <label>Nome nella lista spesa (come lo dite ad Alexa)</label><input name="nome_lista" value="${esc(v.nome_lista || '')}" placeholder="es. latte">
      <label>Codice a barre</label><input name="barcode" inputmode="numeric" value="${esc(v.barcode || '')}">
      <label>Link Amazon (per Keepa e acquisto)</label><input name="link_amazon" type="url" value="${esc(v.link_amazon || '')}" placeholder="https://www.amazon.it/dp/…">
      <div class="riga">
        <div><label>ASIN</label><input name="asin" value="${esc(v.asin || '')}" placeholder="dal link"></div>
        <div><label>Prezzo target €</label><input name="prezzo_target" type="number" inputmode="decimal" min="0" step="0.01" value="${v.prezzo_target ?? ''}"></div>
      </div>
      <label>Note</label><textarea name="note" rows="2">${esc(v.note || '')}</textarea>
      <input type="hidden" name="foto" value="${esc(v.foto || '')}">
      <div class="azioni">
        ${nuovo ? '<button type="button" class="btn" data-chiudi>Annulla</button>' : '<button type="button" class="btn rosso" id="fp-elimina">Elimina</button>'}
        <button class="btn primario" type="submit">Salva</button>
      </div>
    </form>
  `);
  const form = $('#fp', foglio.el);
  if (nuovo) setTimeout(() => form.nome.focus(), 150);
  form.link_amazon.addEventListener('change', () => {
    const m = form.link_amazon.value.match(/(?:\/dp\/|\/gp\/product\/|\/gp\/aw\/d\/)([A-Z0-9]{10})/i);
    if (m) form.asin.value = m[1].toUpperCase();
  });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const dati = Object.fromEntries(new FormData(form));
    try {
      const salvato = nuovo
        ? await api('prodotti', { metodo: 'POST', dati })
        : await api(`prodotti/${p.id}`, { metodo: 'PUT', dati });
      toast('Salvato');
      await caricaProdotti();
      if (dopo) { foglio.onChiudi = null; foglio.chiudi(); dopo(salvato); }
      else mostraDettaglio(salvato);
    } catch (err) { errore(err); }
  });
  const del = $('#fp-elimina', foglio.el);
  if (del) del.addEventListener('click', async () => {
    if (!confirm(`Eliminare «${p.nome}» dal magazzino?`)) return;
    try {
      await api(`prodotti/${p.id}`, { metodo: 'DELETE' });
      toast('Eliminato');
      foglio.chiudi();
    } catch (err) { errore(err); }
  });
}

function riduciFoto(file, lato = 640) {
  return new Promise((ok, ko) => {
    const img = new Image();
    img.onload = () => {
      const s = Math.min(1, lato / Math.max(img.width, img.height));
      const c = document.createElement('canvas');
      c.width = Math.round(img.width * s);
      c.height = Math.round(img.height * s);
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(img.src);
      ok(c.toDataURL('image/jpeg', 0.8));
    };
    img.onerror = () => ko(new Error('Immagine non leggibile'));
    img.src = URL.createObjectURL(file);
  });
}

/* ================= scanner ================= */
const FORMATI = ['ean_13', 'ean_8', 'upc_a', 'upc_e', 'code_128', 'code_39', 'itf'];
const Scanner = {
  stream: null, timer: null, controlli: null, pausa: false, ultimo: '', ultimoT: 0,
  async nativo() {
    if (!('BarcodeDetector' in window)) return null;
    try {
      const supportati = await BarcodeDetector.getSupportedFormats();
      const f = FORMATI.filter((x) => supportati.includes(x));
      return f.length ? new BarcodeDetector({ formats: f }) : null;
    } catch { return null; }
  },
  async zxing() {
    if (!window.ZXingBrowser) await caricaScript('https://cdn.jsdelivr.net/npm/@zxing/browser@0.1.5/umd/zxing-browser.min.js');
    return new window.ZXingBrowser.BrowserMultiFormatReader();
  },
  trovato(codice, cb) {
    const ora = Date.now();
    if (this.pausa || (codice === this.ultimo && ora - this.ultimoT < 3000)) return;
    this.ultimo = codice;
    this.ultimoT = ora;
    if (navigator.vibrate) navigator.vibrate(80);
    cb(codice);
  },
  async avvia(video, cb) {
    this.ferma();
    this.pausa = false;
    const det = await this.nativo();
    if (det) {
      this.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 1280 } }, audio: false });
      video.srcObject = this.stream;
      await video.play();
      const giro = async () => {
        if (!this.stream) return;
        try {
          const r = await det.detect(video);
          if (r.length) this.trovato(r[0].rawValue, cb);
        } catch { /* fotogramma non pronto */ }
        this.timer = setTimeout(giro, 250);
      };
      giro();
      return;
    }
    const lettore = await this.zxing();
    this.controlli = await lettore.decodeFromConstraints({ video: { facingMode: 'environment' } }, video, (res) => {
      if (res) this.trovato(res.getText(), cb);
    });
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
      if (det) {
        const bmp = await createImageBitmap(file);
        const r = await det.detect(bmp);
        if (r.length) return r[0].rawValue;
      }
      const lettore = await this.zxing();
      const res = await lettore.decodeFromImageUrl(url);
      return res.getText();
    } catch {
      return null;
    } finally {
      URL.revokeObjectURL(url);
    }
  },
};

function vistaScansiona() {
  $('#main').innerHTML = `
    <div class="modi" id="modi">
      <button data-modo="carico" class="${S.modoScan === 'carico' ? 'attivo' : ''}">➕ Carica</button>
      <button data-modo="scarico" class="${S.modoScan === 'scarico' ? 'attivo' : ''}">➖ Scarica</button>
      <button data-modo="conta" class="${S.modoScan === 'conta' ? 'attivo' : ''}">🔢 Conta</button>
    </div>
    <div class="scanner"><video id="video" playsinline muted></video><div class="mirino"></div><div class="msg" id="scan-msg">Avvio fotocamera…</div></div>
    <p class="nota" id="scan-nota">${{ carico: 'Inquadra il codice a barre: ti chiedo quante confezioni e la scadenza.', scarico: 'Inquadra il codice: tolgo una confezione dal magazzino (quella che scade prima).', conta: 'Giro di inventario: inquadra un prodotto e scrivi quante confezioni hai.' }[S.modoScan]}</p>
    <div class="azioni">
      <button class="btn" id="scan-foto">📸 Fotografa il codice</button>
      <button class="btn" id="scan-manuale">⌨️ Scrivi codice</button>
    </div>
    <div class="azioni"><button class="btn largo" id="scan-senza">Prodotto senza codice a barre</button></div>
    <input type="file" id="scan-file" accept="image/*" capture="environment" hidden>`;
  $('#modi').addEventListener('click', (e) => {
    const b = e.target.closest('[data-modo]');
    if (!b) return;
    S.modoScan = b.dataset.modo;
    vistaScansiona();
  });
  $('#scan-foto').addEventListener('click', () => $('#scan-file').click());
  $('#scan-file').addEventListener('change', async (e) => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    toast('Leggo il codice…');
    const c = await Scanner.daFoto(f);
    if (c) gestisciCodice(c);
    else toast('Codice non leggibile: riprova più vicino e con più luce', true);
  });
  $('#scan-manuale').addEventListener('click', () => {
    const c = prompt('Codice a barre (le cifre sotto le barre):');
    if (c && c.trim()) gestisciCodice(c.trim());
  });
  $('#scan-senza').addEventListener('click', () => {
    Scanner.pausa = true;
    apriFormProdotto(null, { dopo: riprendiScanner });
    foglio.onChiudi = riprendiScanner;
  });
  avviaVideo();
}

async function avviaVideo() {
  const msg = $('#scan-msg');
  if (!navigator.mediaDevices?.getUserMedia) {
    msg.textContent = 'Fotocamera non disponibile qui: usa «Fotografa il codice».';
    $('.mirino').hidden = true;
    return;
  }
  try {
    await Scanner.avvia($('#video'), gestisciCodice);
    msg.hidden = true;
  } catch (e) {
    msg.innerHTML = '<div>Fotocamera dal vivo non disponibile in questa schermata.<br>Usa <b>«Fotografa il codice»</b>: funziona uguale.</div>';
    $('.mirino').hidden = true;
  }
}

function riprendiScanner() {
  Scanner.pausa = false;
  if (S.vista === 'scansiona') caricaProdotti();
}

async function gestisciCodice(codice) {
  Scanner.pausa = true;
  let r;
  try { r = await api(`barcode/${encodeURIComponent(codice)}`); } catch (e) { errore(e); Scanner.pausa = false; return; }
  if (r.prodotto) {
    const p = r.prodotto;
    if (S.modoScan === 'scarico') {
      try {
        const n = await api(`prodotti/${p.id}/movimento`, { metodo: 'POST', dati: { tipo: 'scarico', quantita: 1, origine: 'scanner' } });
        toast(`−1 ${n.nome}: ora ${fmt(n.giacenza)} ${n.unita}`);
        await caricaProdotti();
      } catch (e) { errore(e); }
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
  $('#main').innerHTML = `
    <form class="cerca" id="spesa-form"><input id="spesa-testo" placeholder="Aggiungi alla spesa…" autocomplete="off"><button class="btn primario">+</button></form>
    <div id="spesa-lista"><div class="vuoto">Carico la lista…</div></div>`;
  $('#spesa-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const t = $('#spesa-testo').value.trim();
    if (!t) return;
    try {
      const r = await api('spesa', { metodo: 'POST', dati: { testo: t } });
      $('#spesa-testo').value = '';
      toast(r.aggiunto ? 'Aggiunto' : 'Già in lista');
      setTimeout(disegnaSpesa, 700);
    } catch (err) { errore(err); }
  });
  disegnaSpesa();
}

async function disegnaSpesa() {
  const el = $('#spesa-lista');
  if (!el) return;
  let r;
  try { r = await api('spesa'); } catch (e) { el.innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; return; }
  const daFare = r.voci.filter((v) => v.stato === 'needs_action');
  const fatte = r.voci.filter((v) => v.stato === 'completed');
  const b = $('#badge-spesa');
  b.textContent = daFare.length;
  b.hidden = !daFare.length;
  const inLista = new Set(daFare.map((v) => v.prodotto_id).filter(Boolean));
  const suggeriti = S.prodotti.filter((p) => p.sotto_scorta && !inLista.has(p.id));
  const voce = (v) => `<div class="card voce ${v.stato === 'completed' ? 'fatta' : ''}">
      <button class="spunta" data-uid="${esc(v.uid)}" data-stato="${v.stato}">${v.stato === 'completed' ? '✓' : ''}</button>
      <div class="testo">${esc(v.testo)}${v.prodotto_id ? ' <span class="tag blu">magazzino</span>' : ''}</div>
      <button class="x" data-rimuovi="${esc(v.uid)}" aria-label="Rimuovi">✕</button></div>`;
  el.innerHTML = `
    ${!r.connesso ? '<p class="nota"><span class="stato"></span>Collegamento a Home Assistant in corso…</p>' : ''}
    <div class="lista">${daFare.length ? daFare.map(voce).join('') : '<div class="vuoto"><div class="grande">🛒</div>Lista vuota. Aggiungi da qui o dite «Alexa, aggiungi … alla lista della spesa».</div>'}</div>
    ${suggeriti.length ? `<div class="sezione">Sotto scorta, non in lista</div><div class="lista">${suggeriti.map((p) => `<div class="card voce"><div class="testo">${esc(p.nome)} <span class="sotto">(${fmt(p.giacenza)} ${esc(p.unita)})</span></div><button class="btn piccolo primario" data-suggerisci="${p.id}">+ Spesa</button></div>`).join('')}</div>` : ''}
    ${fatte.length ? `<div class="sezione">Comprati <button class="btn piccolo" id="spesa-pulisci">Svuota</button></div><div class="lista">${fatte.map(voce).join('')}</div>` : ''}
    <p class="nota">Lista: ${esc(r.lista)}</p>`;
  $$('[data-uid]', el).forEach((btn) => btn.addEventListener('click', async () => {
    const completa = btn.dataset.stato === 'needs_action';
    try {
      const res = await api(`spesa/${encodeURIComponent(btn.dataset.uid)}/${completa ? 'completa' : 'riapri'}`, { metodo: 'POST' });
      if (completa && res.prodotto) chiediMovimento(res.prodotto, 'carico', { origine: 'spesa', dopo: () => setTimeout(disegnaSpesa, 500) });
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
  if (pul) pul.addEventListener('click', async () => {
    try { await api('spesa/pulisci', { metodo: 'POST' }); setTimeout(disegnaSpesa, 600); } catch (e) { errore(e); }
  });
}

/* ================= avvisi ================= */
async function vistaAvvisi() {
  $('#main').innerHTML = '<div class="vuoto">Carico…</div>';
  let r;
  try { r = await api('avvisi'); } catch (e) { return errore(e); }
  const scaduti = r.scadenze.filter((l) => giorniA(l.scadenza) < 0);
  const presto = r.scadenze.filter((l) => giorniA(l.scadenza) >= 0);
  const rigaLotto = (l) => `<div class="card prodotto" data-id="${l.prodotto_id}"><div class="info"><div class="nome">${esc(l.nome)}</div>
      <div class="sotto">${fmt(l.quantita)} ${esc(l.unita)}${l.posizione ? ' · ' + esc(l.posizione) : ''}</div></div>
      <span class="tag ${giorniA(l.scadenza) < 0 ? 'rosso' : 'arancio'}">${esc(l.testo)}</span></div>`;
  $('#main').innerHTML = `
    <div class="sezione">Da comprare (${r.sotto_scorta.length}) ${r.sotto_scorta.length ? '<button class="btn piccolo primario" id="tutti-spesa">Tutti in spesa</button>' : ''}</div>
    <div class="lista">${r.sotto_scorta.length ? r.sotto_scorta.map(rigaProdotto).join('') : '<p class="nota">Nessun prodotto sotto scorta. 👍</p>'}</div>
    ${scaduti.length ? `<div class="sezione">Scaduti (${scaduti.length})</div><div class="lista">${scaduti.map(rigaLotto).join('')}</div>` : ''}
    <div class="sezione">In scadenza nei prossimi giorni (${presto.length})</div>
    <div class="lista">${presto.length ? presto.map(rigaLotto).join('') : '<p class="nota">Niente in scadenza.</p>'}</div>
    <div class="sezione">Offerte Keepa (ultimi 30 giorni)</div>
    <div class="lista">${r.offerte.length ? r.offerte.map((o) => `<div class="card voce"><div class="testo"><b>${esc(o.prodotto || o.titolo || o.asin)}</b><div class="sotto">${dataIt(o.data)}${o.prezzo ? ' · ' + euro(o.prezzo) : ''}</div></div>${o.link ? `<a class="btn piccolo primario" href="${esc(o.link)}" target="_blank" rel="noopener">Amazon</a>` : ''}</div>`).join('') : '<p class="nota">Nessuna offerta ricevuta. Le offerte arrivano dagli alert Keepa via mail.</p>'}</div>`;
  const tutti = $('#tutti-spesa');
  if (tutti) tutti.addEventListener('click', async () => {
    let n = 0;
    for (const p of r.sotto_scorta) {
      try { if ((await api(`prodotti/${p.id}/spesa`, { metodo: 'POST' })).aggiunto) n++; } catch (e) { errore(e); }
    }
    toast(n ? `${n} prodotti aggiunti alla spesa` : 'Erano già tutti in lista');
  });
}

/* ================= impostazioni ================= */
async function vistaImpostazioni() {
  await caricaStato();
  const st = S.stato;
  $('#main').innerHTML = `
    <div class="card">
      <p><span class="stato ${st.connesso ? 'ok' : ''}"></span>${st.connesso ? 'Collegato a Home Assistant' : st.ha ? 'Collegamento a Home Assistant in corso…' : 'Modalità prova (senza Home Assistant)'}</p>
      <p class="nota">Lista spesa: <b>${esc(st.lista_spesa)}</b><br>Notifiche: <b>${esc(st.notifiche)}</b><br>Avviso scadenze: <b>${st.giorni_preavviso} giorni prima</b><br>Versione ${esc(st.versione)}</p>
      <p class="nota">Queste voci si cambiano in Impostazioni → Componenti aggiuntivi → Magazzino Casa → Configurazione.</p>
      <button class="btn largo" id="imp-test">Invia notifica di prova</button>
    </div>
    <div class="sezione">Posizioni in casa</div>
    <div class="lista">${st.posizioni.map((p) => `<div class="card voce"><div class="testo">${esc(p.nome)}</div><button class="x" data-elimina-pos="${p.id}" aria-label="Elimina">✕</button></div>`).join('')}</div>
    <form class="cerca" id="imp-pos" style="margin-top:8px"><input name="nome" placeholder="Nuova posizione (es. Cantina)"><button class="btn primario">+</button></form>`;
  $('#imp-test').addEventListener('click', async () => {
    try { await api('test-notifica', { metodo: 'POST' }); toast('Notifica inviata'); } catch (e) { errore(e); }
  });
  $$('[data-elimina-pos]').forEach((b) => b.addEventListener('click', async () => {
    if (!confirm('Eliminare questa posizione? I prodotti restano, senza posizione.')) return;
    try { await api(`posizioni/${b.dataset.eliminaPos}`, { metodo: 'DELETE' }); await caricaProdotti(); vistaImpostazioni(); } catch (e) { errore(e); }
  }));
  $('#imp-pos').addEventListener('submit', async (e) => {
    e.preventDefault();
    try { await api('posizioni', { metodo: 'POST', dati: { nome: e.target.nome.value } }); vistaImpostazioni(); } catch (err) { errore(err); }
  });
}

/* ================= avvio ================= */
(async function avvio() {
  try {
    await caricaStato();
    await caricaProdotti();
    vai('scorte');
    api('spesa').then((r) => {
      const n = r.voci.filter((v) => v.stato === 'needs_action').length;
      $('#badge-spesa').textContent = n;
      $('#badge-spesa').hidden = !n;
    }).catch(() => {});
  } catch (e) {
    $('#main').innerHTML = `<div class="vuoto">Errore di avvio: ${esc(e.message)}</div>`;
  }
})();
document.addEventListener('visibilitychange', () => {
  if (document.hidden) Scanner.ferma();
  else if (S.vista === 'scansiona') avviaVideo();
  else if (S.vista === 'scorte') caricaProdotti().then(disegnaListaProdotti);
});
