'use strict';
/* ================= SALUTE: sintomi, farmaci, bambini, farmacie di turno ================= */

const oraIt = (s) => new Date(s).toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit' });
const fraQuanto = (s) => {
  const min = Math.round((Date.now() - new Date(s)) / 60000);
  if (min < 60) return `${min} min fa`;
  const h = Math.floor(min / 60), m = min % 60;
  return h < 24 ? `${h} h${m ? ` ${m} min` : ''} fa` : `${dataIt(s.slice(0, 10))} alle ${oraIt(s)}`;
};
const adessoLocale = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };
const linkFoglietto = (f) => (f?.foglietto ? `salute/foglietto/${encodeURIComponent(f.foglietto)}${f.pagina ? `#page=${f.pagina}` : ''}` : null);

const EMERGENZA = `<div class="emergenza">
  <a href="tel:112"><b>112</b><span>Emergenza</span></a>
  <a href="tel:116117"><b>116117</b><span>Guardia medica</span></a>
  <a href="tel:0266101029"><b>Antiveleni</b><span>Niguarda 24h</span></a>
</div>`;

async function vistaSalute() {
  S.saluteTab = S.saluteTab || 'sintomi';
  intestazione({ titolo: 'Salute 🩺', sopra: 'Farmaci di casa, bambini e farmacie', indietro: true });
  $('#main').innerHTML = `<div class="dentro">
    ${EMERGENZA}
    <div class="filtri" id="sal-tab">
      ${[['sintomi', 'Sintomo'], ['terapie', 'Terapie'], ['farmaci', 'Farmaci'], ['bambini', 'Bambini'], ['farmacie', 'Farmacie']].map(([k, t]) =>
        `<button data-t="${k}" class="${S.saluteTab === k ? 'attivo' : ''}">${t}</button>`).join('')}
    </div>
    <div id="sal-corpo"><div class="vuoto">Carico…</div></div></div>`;
  $('#sal-tab').addEventListener('click', (e) => { const b = e.target.closest('[data-t]'); if (!b) return; S.saluteTab = b.dataset.t; vistaSalute(); });
  try {
    S.salute = await api('salute');
    await ({ sintomi: saluteSintomi, terapie: saluteTerapie, farmaci: saluteFarmaci, bambini: saluteBambini, farmacie: saluteFarmacie })[S.saluteTab]();
  } catch (e) { $('#sal-corpo').innerHTML = `<div class="vuoto">${esc(e.message)}</div>`; }
}

function sceltaPersona(sel, nome = 'persona') {
  const persone = ['Adulto', ...S.salute.bambini.map((b) => b.nome)];
  return `<div class="scelta-persona">${persone.map((p, i) => `<label><input type="radio" name="${nome}" value="${i ? esc(p) : ''}" ${(sel || '') === (i ? p : '') ? 'checked' : ''}><span>${i ? '🧒 ' : '🧑 '}${esc(p)}</span></label>`).join('')}</div>`;
}

/* ---------- sintomi ---------- */
async function saluteSintomi() {
  const el = $('#sal-corpo');
  const validi = S.salute.farmaci.filter((f) => f.giacenza > 0 && !f.scaduto);
  el.innerHTML = `
    <div class="card sal-domanda">
      <form id="f-sint" autocomplete="off">
        <label>Per chi?</label>${sceltaPersona(S.salPersona)}
        <label>Cosa c'è?</label>
        <textarea name="sintomo" rows="2" required placeholder="es. febbre e mal di gola da ieri sera">${esc(S.salSintomo || '')}</textarea>
        <div class="riga"><div><label>Febbre (°C, se c'è)</label><input name="temperatura" type="number" inputmode="decimal" step="0.1" min="34" max="43" placeholder="—"></div><div></div></div>
        <div class="azioni"><button class="btn primario" type="submit">Cerca nei farmaci di casa</button></div>
      </form>
      <p class="nota">Confronto il sintomo con le indicazioni dei fogli illustrativi ufficiali AIFA dei ${validi.length} farmaci validi che avete in casa. Non è un parere medico e non calcolo dosi: quelle le legge chi lo somministra, sul foglietto.</p>
    </div>
    <div id="sal-esito"></div>`;
  const form = $('#f-sint', el);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const dati = Object.fromEntries(new FormData(form));
    S.salPersona = dati.persona; S.salSintomo = dati.sintomo;
    const b = $('button[type=submit]', form); b.disabled = true; b.textContent = 'Leggo i foglietti…';
    try { mostraEsito(await api('salute/sintomo', { metodo: 'POST', dati }), dati.persona); } catch (err) { errore(err); }
    b.disabled = false; b.textContent = 'Cerca nei farmaci di casa';
  });
}

function mostraEsito(r, persona) {
  const el = $('#sal-esito');
  const bimbo = persona ? S.salute.bambini.find((b) => b.nome === persona) : null;
  const rigaTabella = bimbo ? `<p class="nota">Nella tabella del foglietto cerca la riga di ${esc(bimbo.nome)}: ${bimbo.peso ? `peso <b>${fmt(bimbo.peso)} kg</b>` : '<b>peso non indicato</b> (pesalo prima)'}${bimbo.eta ? `, età ${esc(bimbo.eta)}` : ''}.</p>` : '';
  const allarme = r.allarmi.length ? `<div class="card allarme">
      <div class="tipo">Meglio sentire subito un medico</div>
      <h3>${r.allarmi.map(esc).join(' · ')}</h3>
      <p>Con questi segni non affidarti ai farmaci di casa: chiama ${persona ? 'il pediatra o ' : 'il medico o '}la guardia medica (116117). Se è grave o peggiora in fretta, chiama il 112.</p>
      <div class="azioni"><a class="btn rosso" href="tel:112">Chiama 112</a><a class="btn" href="tel:116117">Guardia medica</a></div>
    </div>` : '';
  const farmaci = r.farmaci.length ? r.farmaci.map((f, i) => `
    <div class="card sal-farmaco">
      <div class="testa-f"><div><h3>${esc(f.nome)}</h3><div class="nota" style="margin:2px 0">${esc([f.principio_attivo, f.forma].filter(Boolean).join(' · '))}</div></div>
        ${f.pediatrico ? '<span class="chip cielo">pediatrico</span>' : ''}</div>
      <p>${esc(f.perche || '')}</p>
      ${f.ultima_dose ? `<p class="chip miele">⏱ ${esc(persona)} ha preso ${esc(f.principio_attivo || 'questo principio attivo')} ${fraQuanto(f.ultima_dose)}</p>` : ''}
      ${rigaTabella}
      ${f.posologia ? `<details><summary>Come si usa, dal foglietto</summary><pre class="foglietto">${esc(f.posologia)}</pre>
        <p class="nota">Testo estratto in automatico: le tabelle possono uscire disallineate. Fa fede il foglietto ufficiale.</p></details>` : ''}
      <div class="azioni">
        ${linkFoglietto(f) ? `<a class="btn" href="${linkFoglietto(f)}" target="_blank" rel="noopener">📄 Foglietto ufficiale</a>` : '<span class="nota">Foglietto non ancora scaricato</span>'}
        <button class="btn" data-dose="${i}">✍️ Segna nel diario</button>
      </div>
    </div>`).join('')
    : `<div class="vuoto"><div class="grande">🔍</div><p>Nessun farmaco in casa riporta questo disturbo tra le indicazioni del foglietto.</p><p>Chiedi al farmacista o al medico.</p></div>`;
  el.innerHTML = `${allarme}
    <div class="sezione"><h2>In casa potrebbe servire</h2></div>${farmaci}
    ${r.esclusi ? `<p class="nota">${r.esclusi} ${r.esclusi === 1 ? 'farmaco escluso perché' : 'farmaci esclusi perché'} il foglietto ${r.per_bambino ? 'non è per bambini (o non è ancora scaricato)' : 'è solo per bambini'}.</p>` : ''}
    ${r.consigli?.length ? `<div class="sezione"><h2>Intanto</h2></div><div class="card"><ul class="elenco">${r.consigli.map((c) => `<li>${esc(c)}</li>`).join('')}</ul></div>` : ''}
    ${r.medico ? `<div class="card avviso-medico"><b>Quando sentire il medico</b><p>${esc(r.medico)}</p></div>` : ''}
    <p class="nota">Leggi sempre il foglio illustrativo prima di usare un farmaco: controlla età, peso, dose massima e controindicazioni. ${r.fonte === 'parole' ? 'Assistente AI non configurato: ricerca fatta per parole nei foglietti.' : ''}</p>`;
  $$('[data-dose]', el).forEach((b) => b.addEventListener('click', () => {
    const f = r.farmaci[Number(b.dataset.dose)];
    formDiario({ tipo: 'farmaco', persona: persona || 'Adulto', prodotto_id: f.id });
  }));
  el.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

/* ---------- farmaci ---------- */
async function saluteFarmaci() {
  const el = $('#sal-corpo');
  const fs = S.salute.farmaci;
  const scaduti = fs.filter((f) => f.scaduto);
  const senza = fs.filter((f) => !f.aic);
  const riga = (f) => `<button class="card riga-farmaco" data-id="${f.id}">
      <div class="ico">💊</div>
      <div class="corpo"><b>${esc(f.nome)}</b>
        <div class="chips">
          ${f.scaduto ? '<span class="chip rosso">scaduto</span>' : f.scadenza ? `<span class="chip ${giorniA(f.scadenza) < 60 ? 'miele' : 'salvia'}">scade ${dataIt(f.scadenza, true)}</span>` : ''}
          ${f.giacenza <= 0 ? '<span class="chip">finito</span>' : `<span class="chip">${fmt(f.giacenza)} ${esc(f.unita)}</span>`}
          ${f.pediatrico ? '<span class="chip cielo">bambini</span>' : ''}
          ${f.ricetta ? '<span class="chip">con ricetta</span>' : ''}
          ${!f.aic ? '<span class="chip miele">da collegare ad AIFA</span>' : !f.foglietto ? '<span class="chip miele">foglietto mancante</span>' : ''}
        </div>
        ${f.principio_attivo ? `<div class="nota" style="margin:3px 0 0">${esc(f.principio_attivo)}</div>` : ''}
      </div></button>`;
  el.innerHTML = `
    ${scaduti.length ? `<div class="card allarme leggero"><div class="tipo">Da portare in farmacia</div><h3>${scaduti.length} farmaci scaduti</h3><p>Vanno nei contenitori per farmaci scaduti delle farmacie, non nel secco.</p></div>` : ''}
    ${senza.length ? `<p class="nota">${senza.length} farmaci non sono collegati alla banca dati AIFA: aprili e tocca «Collega ad AIFA» per avere il foglietto.</p>` : ''}
    <div class="lista">${fs.length ? fs.map(riga).join('') : `<div class="vuoto"><div class="grande">💊</div><p>Nessun farmaco ancora.</p><p>Scansiona il codice a barre del bollino (quello che inizia con <b>A</b>) oppure aggiungilo a mano.</p></div>`}</div>
    <button class="fab" id="btn-nuovo-farmaco">＋ Farmaco</button>`;
  $$('[data-id]', el).forEach((b) => b.addEventListener('click', () => apriDettaglio(Number(b.dataset.id))));
  $('#btn-nuovo-farmaco').addEventListener('click', () => {
    const m = S.stato.magazzini.find((x) => x.nome === 'Farmaci');
    apriFormProdotto(null, { magazzino_id: m?.id, dopo: () => vistaSalute() });
  });
}

/* scheda farmaco dentro il dettaglio prodotto */
async function sezioneFarmaco(p, box) {
  let r;
  try { r = await api(`salute/farmaci/${p.id}`); } catch (e) { box.innerHTML = ''; return; }
  const f = r.farmaco;
  if (!f || !f.aic) {
    box.innerHTML = `<div class="card sal-farmaco"><b>Foglio illustrativo</b><p class="nota">Collega il prodotto alla banca dati AIFA per avere foglietto, principio attivo e indicazioni.</p>
      <button class="btn largo" id="d-aifa">🔎 Collega ad AIFA</button></div>`;
    $('#d-aifa', box).addEventListener('click', () => cercaAifa(p.nome.split(/\s+/)[0], async (info) => {
      try { await api(`salute/farmaci/${p.id}`, { metodo: 'POST', dati: info }); toast('Collegato, foglietto scaricato'); apriDettaglio(p.id); } catch (e) { errore(e); }
    }));
    return;
  }
  box.innerHTML = `<div class="card sal-farmaco">
      <div class="testa-f"><div><b>${esc(f.principio_attivo || '')}</b><div class="nota" style="margin:2px 0">${esc([f.forma, (f.confezione || "").toLowerCase()].filter(Boolean).join(' · '))} · AIC ${esc(f.aic)}</div></div>
      ${f.ricetta ? '<span class="chip">con ricetta</span>' : ''}</div>
      ${f.indicazioni ? `<details><summary>A cosa serve</summary><pre class="foglietto">${esc(f.indicazioni)}</pre></details>` : ''}
      ${f.posologia ? `<details><summary>Come si usa</summary><pre class="foglietto">${esc(f.posologia)}</pre><p class="nota">Estratto automatico: fa fede il foglietto ufficiale.</p></details>` : ''}
      ${f.avvertenze ? `<details><summary>Prima di usarlo</summary><pre class="foglietto">${esc(f.avvertenze)}</pre></details>` : ''}
      <div class="azioni">
        ${linkFoglietto(f) ? `<a class="btn" href="${linkFoglietto(f)}" target="_blank" rel="noopener">📄 Foglietto ufficiale</a>` : ''}
        <button class="btn" id="d-rifoglio">${f.foglietto ? '↻ Aggiorna' : '⬇ Scarica foglietto'}</button>
      </div></div>`;
  $('#d-rifoglio', box).addEventListener('click', async (e) => {
    e.target.disabled = true;
    try { await api(`salute/farmaci/${p.id}/foglietto`, { metodo: 'POST' }); toast('Foglietto aggiornato'); sezioneFarmaco(p, box); } catch (err) { errore(err); e.target.disabled = false; }
  });
}

function cercaAifa(iniziale, scegli) {
  foglio.apri(`<h2>Banca dati AIFA</h2>
    <div class="cerca">${ICONA.cerca}<input id="aifa-q" type="search" placeholder="Nome del farmaco o codice AIC" value="${esc(iniziale || '')}"></div>
    <div id="aifa-ris" class="lista" style="margin-top:12px"></div>`);
  let timer;
  const cerca = async () => {
    const q = $('#aifa-q').value.trim();
    const out = $('#aifa-ris');
    if (q.length < 3) { out.innerHTML = '<p class="nota">Scrivi almeno 3 lettere.</p>'; return; }
    out.innerHTML = '<p class="nota">Cerco…</p>';
    try {
      const ris = await api(`salute/aifa?q=${encodeURIComponent(q)}`);
      out.innerHTML = ris.length ? ris.map((x, i) => `<button class="card riga-farmaco" data-i="${i}"><div class="corpo"><b>${esc(x.nome)}</b>
          <div>${esc(x.confezione)}</div><div class="nota" style="margin:2px 0 0">${esc(x.principio_attivo)} · AIC ${esc(x.aic)}${x.ricetta ? ' · con ricetta' : ''}</div></div></button>`).join('')
        : '<p class="nota">Nessuna confezione trovata.</p>';
      $$('[data-i]', out).forEach((b) => b.addEventListener('click', () => scegli(ris[Number(b.dataset.i)])));
    } catch (e) { out.innerHTML = `<p class="nota">${esc(e.message)}</p>`; }
  };
  $('#aifa-q').addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(cerca, 450); });
  if ((iniziale || '').length >= 3) cerca();
}

/* ---------- bambini e diario ---------- */
function graficoFebbre(punti) {
  if (punti.length < 2) return '';
  const W = 340, H = 120, t0 = new Date(punti[0].quando).getTime(), t1 = new Date(punti[punti.length - 1].quando).getTime() || t0 + 1;
  const min = 36, max = Math.max(40, ...punti.map((p) => p.temperatura));
  const x = (q) => 8 + ((new Date(q).getTime() - t0) / Math.max(1, t1 - t0)) * (W - 16);
  const y = (t) => H - 14 - ((t - min) / (max - min)) * (H - 28);
  const linea = punti.map((p, i) => `${i ? 'L' : 'M'}${x(p.quando).toFixed(1)},${y(p.temperatura).toFixed(1)}`).join(' ');
  return `<svg class="grafico-febbre" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <rect x="0" y="${y(max)}" width="${W}" height="${y(38) - y(max)}" fill="var(--terracotta)" opacity=".08"/>
    <line x1="0" x2="${W}" y1="${y(37.5)}" y2="${y(37.5)}" stroke="var(--linea)" stroke-dasharray="4 4"/>
    <path d="${linea}" fill="none" stroke="var(--terracotta)" stroke-width="2.2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>
    ${punti.map((p) => `<circle cx="${x(p.quando)}" cy="${y(p.temperatura)}" r="3.2" fill="var(--terracotta)"/>`).join('')}
  </svg>`;
}

async function saluteBambini() {
  const el = $('#sal-corpo');
  const { bambini, diario } = S.salute;
  const giorno = (q) => q.slice(0, 10);
  const blocco = (nome) => {
    const voci = diario.filter((d) => d.persona === nome);
    const febbre = voci.filter((d) => d.tipo === 'febbre').reverse();
    const perGiorno = {};
    voci.forEach((d) => { (perGiorno[giorno(d.quando)] ||= []).push(d); });
    const ultimaDose = voci.find((d) => d.tipo === 'farmaco');
    return `${febbre.length ? `<div class="card">${graficoFebbre(febbre)}<div class="nota" style="margin:4px 0 0">Ultima: <b>${fmt(febbre[febbre.length - 1].temperatura)} °C</b> ${fraQuanto(febbre[febbre.length - 1].quando)}</div></div>` : ''}
      ${ultimaDose ? `<p class="chip miele">⏱ Ultimo farmaco: ${esc(ultimaDose.farmaco)} ${fraQuanto(ultimaDose.quando)}</p>` : ''}
      ${Object.keys(perGiorno).length ? Object.entries(perGiorno).map(([g, vv]) => `<div class="diario-giorno"><div class="nota"><b>${g === oggiISO() ? 'Oggi' : dataIt(g)}</b></div>
        ${vv.map((d) => `<div class="voce-diario" data-voce="${d.id}"><span class="ora">${oraIt(d.quando)}</span>
          <span>${d.tipo === 'febbre' ? `🌡️ <b>${fmt(d.temperatura)} °C</b>` : d.tipo === 'farmaco' ? `💊 <b>${esc(d.farmaco)}</b>${d.quantita ? ` · ${esc(d.quantita)}` : ''}` : '📝'}${d.nota ? ` <span class="nota">${esc(d.nota)}</span>` : ''}</span>
          <button class="x" aria-label="Elimina" data-del="${d.id}">×</button></div>`).join('')}</div>`).join('')
        : '<p class="nota">Niente nel diario negli ultimi 7 giorni.</p>'}`;
  };
  el.innerHTML = `${bambini.length ? bambini.map((b) => `
    <div class="card bimbo">
      <div class="testa-f"><div><h3>🧒 ${esc(b.nome)}</h3><div class="nota" style="margin:2px 0">${esc(b.eta || 'età non indicata')}${b.peso ? ` · ${fmt(b.peso)} kg${b.peso_data ? ` (al ${dataIt(b.peso_data)})` : ''}` : ' · peso non indicato'}</div></div>
        <button class="icon-btn" data-mod="${b.id}" aria-label="Modifica">${ICONA.modifica}</button></div>
      ${b.peso_data && giorniA(b.peso_data) < -60 ? '<p class="chip miele">Peso vecchio di più di 2 mesi: aggiornalo, le dosi pediatriche dipendono dal peso.</p>' : ''}
      <div class="azioni"><button class="btn piccolo" data-feb="${esc(b.nome)}">🌡️ Febbre</button><button class="btn piccolo" data-far="${esc(b.nome)}">💊 Farmaco</button><button class="btn piccolo" data-not="${esc(b.nome)}">📝 Nota</button></div>
      ${blocco(b.nome)}
    </div>`).join('') : '<div class="vuoto"><div class="grande">🧒</div><p>Aggiungi i bambini con data di nascita e peso: servono per leggere la tabella giusta sul foglietto.</p></div>'}
    <div class="azioni"><button class="btn largo" id="btn-bimbo">＋ Bambino</button></div>
    <div class="sezione"><h2>Adulti</h2></div>
    <div class="card"><div class="azioni" style="margin-top:0"><button class="btn piccolo" data-feb="Adulto">🌡️ Febbre</button><button class="btn piccolo" data-far="Adulto">💊 Farmaco</button></div>${blocco('Adulto')}</div>`;
  $('#btn-bimbo').addEventListener('click', () => formBambino(null));
  $$('[data-mod]', el).forEach((b) => b.addEventListener('click', () => formBambino(bambini.find((x) => x.id === Number(b.dataset.mod)))));
  $$('[data-feb]', el).forEach((b) => b.addEventListener('click', () => formDiario({ tipo: 'febbre', persona: b.dataset.feb })));
  $$('[data-far]', el).forEach((b) => b.addEventListener('click', () => formDiario({ tipo: 'farmaco', persona: b.dataset.far })));
  $$('[data-not]', el).forEach((b) => b.addEventListener('click', () => formDiario({ tipo: 'nota', persona: b.dataset.not })));
  $$('[data-del]', el).forEach((b) => b.addEventListener('click', async () => {
    if (!confirm('Togliere questa voce dal diario?')) return;
    try { await api(`salute/diario/${b.dataset.del}`, { metodo: 'DELETE' }); vistaSalute(); } catch (e) { errore(e); }
  }));
}

function formBambino(b) {
  foglio.apri(`<h2>${b ? esc(b.nome) : 'Nuovo bambino'}</h2>
    <form id="fb" autocomplete="off">
      <label>Nome *</label><input name="nome" required value="${esc(b?.nome || '')}">
      <div class="riga"><div><label>Data di nascita</label><input name="nascita" type="date" value="${esc(b?.nascita || '')}"></div>
      <div><label>Peso (kg)</label><input name="peso" type="number" inputmode="decimal" step="0.1" min="0.5" value="${b?.peso ?? ''}"></div></div>
      <p class="nota">Aggiorna il peso ogni tanto: i foglietti pediatrici danno la dose in base al peso.</p>
      <div class="azioni">${b ? '<button type="button" class="btn rosso" id="fb-del">Elimina</button>' : '<button type="button" class="btn" data-chiudi>Annulla</button>'}<button class="btn primario">Salva</button></div>
    </form>`);
  const form = $('#fb', foglio.el);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    try { await api(b ? `salute/bambini/${b.id}` : 'salute/bambini', { metodo: b ? 'PUT' : 'POST', dati: Object.fromEntries(new FormData(form)) }); foglio.chiudi(); vistaSalute(); } catch (err) { errore(err); }
  });
  const del = $('#fb-del', foglio.el);
  if (del) del.addEventListener('click', async () => {
    if (!confirm(`Togliere ${b.nome}? Il diario resta.`)) return;
    try { await api(`salute/bambini/${b.id}`, { metodo: 'DELETE' }); foglio.chiudi(); vistaSalute(); } catch (err) { errore(err); }
  });
}

function formDiario({ tipo, persona, prodotto_id = '' }) {
  const validi = S.salute.farmaci.filter((f) => f.giacenza > 0 && !f.scaduto);
  const titolo = { febbre: '🌡️ Febbre', farmaco: '💊 Farmaco dato', nota: '📝 Nota' }[tipo];
  foglio.apri(`<h2>${titolo}</h2><div class="nota" style="margin-top:0">${esc(persona)}</div>
    <form id="fd" autocomplete="off">
      <input type="hidden" name="tipo" value="${tipo}"><input type="hidden" name="persona" value="${esc(persona)}">
      <label>Quando</label><input name="quando" type="datetime-local" value="${adessoLocale()}">
      ${tipo === 'febbre' ? '<label>Temperatura °C *</label><input name="temperatura" type="number" inputmode="decimal" step="0.1" min="34" max="43" required>' : ''}
      ${tipo === 'farmaco' ? `<label>Farmaco</label><select name="prodotto_id"><option value="">Altro (scrivo io)</option>${validi.map((f) => `<option value="${f.id}" ${String(f.id) === String(prodotto_id) ? 'selected' : ''}>${esc(f.nome)}</option>`).join('')}</select>
        <input name="farmaco" placeholder="Nome, se non è in elenco" style="margin-top:8px">
        <label>Quanto (come scritto sul foglietto)</label><input name="quantita" placeholder="es. 1 supposta, 5 ml">` : ''}
      <label>Nota</label><input name="nota" placeholder="${tipo === 'febbre' ? 'es. ascellare, prima del farmaco' : ''}">
      <div class="azioni"><button type="button" class="btn" data-chiudi>Annulla</button><button class="btn primario">Salva</button></div>
    </form>`);
  const form = $('#fd', foglio.el);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await api('salute/diario', { metodo: 'POST', dati: Object.fromEntries(new FormData(form)) });
      toast('Segnato nel diario'); foglio.chiudi();
      if (S.vista === 'salute') { S.saluteTab = 'bambini'; vistaSalute(); }
    } catch (err) { errore(err); }
  });
}

/* ---------- farmacie di turno ---------- */
async function saluteFarmacie() {
  const el = $('#sal-corpo');
  el.innerHTML = '<div class="vuoto">Controllo i turni…</div>';
  const r = await api('salute/farmacie');
  if (!r.configurato) {
    el.innerHTML = '<div class="vuoto"><div class="grande">🏥</div><p>Indica i comuni vicini nelle opzioni dell\'app (<b>comuni_farmacie</b>), es. <i>monza, sesto-san-giovanni</i>.</p></div>';
    return;
  }
  const turno = r.farmacie.filter((f) => f.di_turno);
  const oraBreve = (s) => `${giorniA(s.slice(0, 10)) === 0 ? 'oggi' : giorniA(s.slice(0, 10)) === 1 ? 'domani' : dataIt(s.slice(0, 10))} ${oraIt(s)}`;
  const scheda = (f) => `<div class="card farmacia ${f.di_turno ? 'di-turno' : ''}">
      <div class="testa-f"><div><h3>${esc(f.nome)}</h3><div class="nota" style="margin:2px 0">${esc(f.indirizzo)} · ${esc(f.comune)}${f.km != null ? ` · ${fmt(f.km)} km` : ''}</div></div>
        ${f.di_turno ? '<span class="chip salvia">di turno ora</span>' : ''}</div>
      ${f.di_turno && f.turno_fine ? `<p class="nota">Fino a ${oraBreve(f.turno_fine)}</p>` : f.prossimo_inizio ? `<p class="nota">Prossimo turno: ${oraBreve(f.prossimo_inizio)} → ${oraBreve(f.prossimo_fine)}</p>` : ''}
      <div class="azioni">${f.telefono ? `<a class="btn ${f.di_turno ? 'primario' : ''}" href="tel:${esc(f.telefono.replace(/\s/g, ''))}">📞 ${esc(f.telefono)}</a>` : ''}${f.mappa ? `<a class="btn" href="${esc(f.mappa)}" target="_blank" rel="noopener">🧭 Strada</a>` : ''}</div>
    </div>`;
  el.innerHTML = `${turno.length ? `<div class="sezione"><h2>Di turno adesso</h2></div><div class="lista">${turno.map(scheda).join('')}</div>`
      : '<div class="card allarme leggero"><h3>Nessuna farmacia di turno trovata adesso</h3><p>Nei comuni indicati non risulta un turno in corso: guarda i prossimi turni qui sotto o chiama la guardia medica (116117).</p></div>'}
    <div class="sezione"><h2>Le altre vicine</h2><span class="nota">aggiornato ${oraIt(r.aggiornato)}</span></div>
    <div class="lista">${r.farmacie.filter((f) => !f.di_turno).map(scheda).join('')}</div>
    <p class="nota">Turni da torrinomedica.it (dati Regione FVG). Possono cambiare all'ultimo: prima di partire telefona o controlla il cartello affisso in farmacia.</p>`;
}

/* ---------- terapie ---------- */
const STATO_DOSE = { data: ['salvia', '✓'], attesa: ['', ''], non_confermata: ['rosso', '?'], saltata: ['', '–'], annullata: ['', '×'] };

async function saluteTerapie() {
  const el = $('#sal-corpo');
  const r = await api('salute/terapie?tutte=1');
  const attive = r.terapie.filter((t) => t.attiva);
  const finite = r.terapie.filter((t) => !t.attiva);
  const pillola = (d) => {
    const [cls, seg] = STATO_DOSE[d.stato] || ['', ''];
    return `<button class="dose ${cls} ${d.stato}" data-dose="${d.id}" data-stato="${d.stato}" title="${esc(d.stato)}"><b>${d.previsto.slice(11, 16)}</b>${seg ? `<span>${seg}</span>` : ''}</button>`;
  };
  const scheda = (t) => {
    const daFare = t.in_corso.filter((d) => d.stato !== 'data');
    return `<div class="card terapia">
      <div class="testa-f"><div><h3>${esc(t.farmaco)}</h3>
        <div class="nota" style="margin:2px 0">${esc(t.persona)} · ogni ${fmt(t.ogni_ore)} h${t.quantita ? ` · ${esc(t.quantita)}` : ''} · ${t.date}/${t.totale} date</div></div>
        <button class="icon-btn" data-menu="${t.id}" aria-label="Opzioni">⋯</button></div>
      <div class="barra"><span style="width:${Math.round((t.date / t.totale) * 100)}%"></span></div>
      ${daFare.map((d) => `<div class="dose-ora ${d.stato}"><div><b>Dose delle ${d.previsto.slice(11, 16)}</b>${d.previsto.slice(0, 10) !== oggiISO() ? ` del ${dataIt(d.previsto.slice(0, 10))}` : ''}
          <div class="nota" style="margin:0">${d.stato === 'non_confermata' ? 'Non confermata' : d.avvisi ? `${d.avvisi} avvisi inviati` : 'Adesso'}</div></div>
          <div class="azioni" style="margin:0"><button class="btn piccolo" data-salta="${d.id}">Saltata</button><button class="btn primario piccolo" data-dato="${d.id}">✓ Data</button></div></div>`).join('')}
      ${t.oggi.length ? `<div class="nota" style="margin:10px 0 4px">Oggi</div><div class="dosi">${t.oggi.map(pillola).join('')}</div>` : ''}
      ${t.prossima ? `<p class="nota">Prossima: <b>${t.prossima.previsto.slice(0, 10) === oggiISO() ? 'oggi' : dataIt(t.prossima.previsto.slice(0, 10))} alle ${t.prossima.previsto.slice(11, 16)}</b></p>` : ''}
      ${t.nota ? `<p class="nota">${esc(t.nota)}</p>` : ''}
    </div>`;
  };
  el.innerHTML = `
    ${attive.length ? attive.map(scheda).join('') : `<div class="vuoto"><div class="grande">⏰</div><p>Nessuna terapia in corso.</p><p>Imposta orari e quantità leggendo la ricetta o il foglietto: all'ora giusta arriva la notifica con «Dato».</p></div>`}
    <div class="azioni"><button class="btn primario largo" id="btn-terapia">＋ Nuova terapia</button></div>
    ${finite.length ? `<div class="sezione"><h2>Finite</h2></div><div class="lista">${finite.slice(0, 8).map((t) => `<div class="card riga-semplice"><div><b>${esc(t.farmaco)}</b><div class="nota" style="margin:0">${esc(t.persona)} · dal ${dataIt(t.inizio.slice(0, 10))} · ${t.date}/${t.totale} date${t.non_confermate ? ` · ${t.non_confermate} non confermate` : ''}</div></div><button class="x" data-del="${t.id}" aria-label="Elimina">×</button></div>`).join('')}</div>` : ''}`;
  $('#btn-terapia').addEventListener('click', formTerapia);
  const azioneDose = async (id, azione) => {
    try { await api(`salute/dosi/${id}`, { metodo: 'POST', dati: { azione } }); toast(azione === 'data' ? 'Segnata nel diario' : 'Dose saltata'); saluteTerapie(); } catch (e) { errore(e); }
  };
  $$('[data-dato]', el).forEach((b) => b.addEventListener('click', () => azioneDose(b.dataset.dato, 'data')));
  $$('[data-salta]', el).forEach((b) => b.addEventListener('click', () => azioneDose(b.dataset.salta, 'saltata')));
  $$('.dose', el).forEach((b) => b.addEventListener('click', () => {
    if (b.dataset.stato === 'data' || b.dataset.stato === 'annullata') return;
    if (confirm(`Segnare come data la dose delle ${b.querySelector('b').textContent}?`)) azioneDose(b.dataset.dose, 'data');
  }));
  $$('[data-menu]', el).forEach((b) => b.addEventListener('click', async () => {
    if (!confirm('Interrompere questa terapia? Le dosi future non verranno più ricordate.')) return;
    try { await api(`salute/terapie/${b.dataset.menu}/interrompi`, { metodo: 'POST' }); saluteTerapie(); } catch (e) { errore(e); }
  }));
  $$('[data-del]', el).forEach((b) => b.addEventListener('click', async () => {
    if (!confirm('Eliminare la terapia dallo storico? Il diario resta.')) return;
    try { await api(`salute/terapie/${b.dataset.del}`, { metodo: 'DELETE' }); saluteTerapie(); } catch (e) { errore(e); }
  }));
}

function formTerapia() {
  const validi = S.salute.farmaci.filter((f) => f.giacenza > 0 && !f.scaduto);
  foglio.apri(`<h2>Nuova terapia</h2>
    <form id="ft" autocomplete="off">
      <label>Per chi?</label>${sceltaPersona(S.salPersona)}
      <label>Farmaco</label><select name="prodotto_id"><option value="">Altro (scrivo io)</option>${validi.map((f) => `<option value="${f.id}">${esc(f.nome)}</option>`).join('')}</select>
      <input name="farmaco" placeholder="Nome, se non è in elenco" style="margin-top:8px">
      <label>Quanto per volta</label><input name="quantita" placeholder="come scritto su ricetta o foglietto, es. 5 ml">
      <div class="riga"><div><label>Ogni quante ore *</label><input name="ogni_ore" type="number" inputmode="decimal" step="0.5" min="1" max="168" required placeholder="8"></div>
      <div><label>Per quanti giorni *</label><input name="giorni" type="number" inputmode="numeric" min="1" max="90" required placeholder="6"></div></div>
      <label>Prima dose *</label><input name="inizio" type="datetime-local" required value="${adessoLocale()}">
      <label>Nota</label><input name="nota" placeholder="es. a stomaco pieno, prescritta dal pediatra">
      <div id="ft-anteprima" class="nota"></div>
      <p class="nota">Orari e quantità li decidi tu, da ricetta o foglietto: l'app li ricorda soltanto. Se nessuno conferma, riavvisa ogni 15 minuti per 3 volte.</p>
      <div class="azioni"><button type="button" class="btn" data-chiudi>Annulla</button><button class="btn primario">Avvia</button></div>
    </form>`);
  const form = $('#ft', foglio.el);
  const anteprima = () => {
    const d = Object.fromEntries(new FormData(form));
    const ogni = parseFloat(String(d.ogni_ore).replace(',', '.')), gg = parseInt(d.giorni, 10);
    if (!ogni || !gg || !d.inizio) { $('#ft-anteprima').textContent = ''; return; }
    const t0 = new Date(d.inizio), fine = new Date(t0.getTime() + gg * 86400000), orari = [];
    for (let t = new Date(t0); t < fine && orari.length < 6; t = new Date(t.getTime() + ogni * 3600000)) orari.push(oraIt(t));
    const n = Math.ceil((gg * 24) / ogni);
    $('#ft-anteprima').innerHTML = `<b>${n} dosi</b>: ${orari.join(', ')}${n > 6 ? '…' : ''} · ultima il ${fine.toLocaleDateString('it-IT')}`;
  };
  form.addEventListener('input', anteprima);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const dati = Object.fromEntries(new FormData(form));
    dati.persona = dati.persona || 'Adulto';
    try { await api('salute/terapie', { metodo: 'POST', dati }); foglio.chiudi(); toast('Terapia avviata'); S.saluteTab = 'terapie'; vistaSalute(); } catch (err) { errore(err); }
  });
}
