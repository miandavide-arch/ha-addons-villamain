"""Salute: farmaci di casa (banca dati AIFA e foglietti), sintomi, bambini, diario e farmacie di turno."""
import asyncio
import json
import logging
import math
import re
import subprocess
import time
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path

from errori import ApiError, estrai_json

log = logging.getLogger("magazzino.salute")
AIFA = "https://api.aifa.gov.it/aifa-bdf-eif-be/1.0.0/"
TORRINO = "https://www.torrinomedica.it/farmacie/"

SCHEMA = """
CREATE TABLE IF NOT EXISTS farmaci(
  prodotto_id INTEGER PRIMARY KEY REFERENCES prodotti(id) ON DELETE CASCADE,
  aic TEXT, confezione TEXT, codice_sis TEXT, aic6 TEXT, principio_attivo TEXT, forma TEXT, atc TEXT, ricetta INTEGER,
  pediatrico INTEGER, foglietto TEXT, pagina INTEGER, titolo_foglio TEXT, indicazioni TEXT, posologia TEXT, avvertenze TEXT, aggiornato TEXT
);
CREATE TABLE IF NOT EXISTS bambini(
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, nascita TEXT, peso REAL, peso_data TEXT
);
CREATE TABLE IF NOT EXISTS diario_salute(
  id INTEGER PRIMARY KEY, persona TEXT NOT NULL, quando TEXT NOT NULL, tipo TEXT NOT NULL,
  temperatura REAL, prodotto_id INTEGER REFERENCES prodotti(id) ON DELETE SET NULL, farmaco TEXT,
  principio_attivo TEXT, quantita TEXT, nota TEXT
);
CREATE INDEX IF NOT EXISTS ix_diario ON diario_salute(persona, quando);
CREATE TABLE IF NOT EXISTS terapie(
  id INTEGER PRIMARY KEY, persona TEXT NOT NULL, prodotto_id INTEGER REFERENCES prodotti(id) ON DELETE SET NULL,
  farmaco TEXT NOT NULL, quantita TEXT, ogni_ore REAL NOT NULL, inizio TEXT NOT NULL, giorni INTEGER NOT NULL,
  nota TEXT, attiva INTEGER NOT NULL DEFAULT 1, creata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dosi_terapia(
  id INTEGER PRIMARY KEY, terapia_id INTEGER NOT NULL REFERENCES terapie(id) ON DELETE CASCADE,
  numero INTEGER NOT NULL, previsto TEXT NOT NULL, stato TEXT NOT NULL DEFAULT 'attesa',
  avvisi INTEGER NOT NULL DEFAULT 0, prossimo_avviso TEXT, confermata TEXT, diario_id INTEGER
);
CREATE INDEX IF NOT EXISTS ix_dosi ON dosi_terapia(stato, previsto);
"""

MAX_AVVISI = 3
RIAVVISO_MIN = 15

# segnali che richiedono un medico, non un farmaco di casa (controllo locale, prima dell'AI)
ALLARMI = [
    (r"respir|fiato|affanno|soffoc", "Difficoltà a respirare"),
    (r"convuls|crisi epilett|scoss", "Convulsioni"),
    (r"svenut|perde (i )?sensi|incosc|non risponde|sonnolen\w* (forte|strana)|letarg", "Perdita di coscienza o sonnolenza anomala"),
    (r"dolore (al )?petto|dolore toracico|oppressione", "Dolore al petto"),
    (r"rigid\w* (del )?collo|nuca rigida", "Rigidità del collo"),
    (r"macchi\w* (che non|viola|rosse) ", "Macchie sulla pelle che non scompaiono"),
    (r"sangue|sanguin|vomito (con|di) sangue|feci nere", "Sangue"),
    (r"bocca storta|parlare male|paralis|formicol\w* (braccio|viso)", "Segni neurologici improvvisi"),
    (r"ingerit|ha mangiato (un|delle|le) (pastigli|compress|farmac|detersiv)|avvelen", "Possibile intossicazione"),
    (r"disidrat|non fa pipì|non urina|non beve", "Possibile disidratazione"),
    (r"gonfior\w* (della )?(gola|lingua|labbra)|orticaria (diffusa|forte)", "Possibile reazione allergica grave"),
]


def eta_mesi(nascita: str):
    if not nascita:
        return None
    n = date.fromisoformat(nascita)
    o = date.today()
    return (o.year - n.year) * 12 + o.month - n.month - (1 if o.day < n.day else 0)


def eta_testo(mesi):
    if mesi is None:
        return ""
    if mesi < 24:
        return f"{mesi} mesi"
    anni = mesi // 12
    return f"{anni} anni" + (f" e {mesi % 12} mesi" if mesi % 12 and anni < 6 else "")


def _norm(t):
    t = (t or "").lower().replace("’", "'")
    t = re.sub(r"(\d)\s*,\s*(\d)", r"\1,\2", t)
    return re.sub(r"[^a-z0-9à-ù,/]+", " ", t)


def _parole(t):
    out = set()
    for w in _norm(t).split():
        out.add(w if re.match(r"[\d,./]+$", w) else w[:6])
    return out - {"mg", "ml", "da", "di", "in", "con", "e", "per"}


FILIGRANA = "Agenzia Italiana del Farmaco"


def pulisci(testo):
    righe = []
    for r in testo.split("\n"):
        x = r.strip()
        if x and len(x) <= 5 and x in FILIGRANA:
            continue
        if re.match(r"(Documento reso disponibile da AIFA|Esula dalla competenza|brevettuale|\d{1,3}$)", x):
            continue
        righe.append(r)
    return "\n".join(righe)


TITOLI = {1: r"(che )?cos", 2: r"(che )?cosa deve sapere", 3: r"come ", 4: r"possibili effetti"}


def sezione(testo, n):
    """Blocco della sezione n del foglietto (salta l'indice iniziale, che ha i titoli uno sotto l'altro)."""
    inizio = re.compile(rf"^\s*{n}\.\s+{TITOLI[n]}.*$", re.I | re.M)
    fine = re.compile(rf"^\s*{n + 1}\.\s+{TITOLI[n + 1]}", re.I | re.M)
    for m in inizio.finditer(testo):
        resto = testo[m.end():]
        f = fine.search(resto)
        blocco = resto[:f.start()] if f else resto[:6000]
        righe = [r.rstrip() for r in blocco.split("\n") if r.strip()]
        rientro = min((len(r) - len(r.lstrip()) for r in righe), default=0)
        blocco = "\n".join(r[rientro:] for r in righe)
        if len(blocco) > 80:
            return blocco[:8000]
    return None


def scegli_foglietto(testo, confezione="", forma=""):
    """Un PDF AIFA può contenere più foglietti (uno per formulazione): sceglie quello della confezione.
    Ritorna (testo del foglietto, pagina del PDF da cui parte)."""
    pezzi = [m.start() for m in re.finditer(r"Foglio illustrativo:\s*informazioni per", testo)]
    if len(pezzi) <= 1:
        return testo, 1
    cerca = _parole(confezione) | _parole(forma)
    numeri = {w for w in cerca if re.match(r"[\d,./]+$", w)}
    migliore, punti_max = 0, -1
    for i, inizio in enumerate(pezzi):
        righe = [r for r in testo[inizio:inizio + 1500].split("\n")[1:] if r.strip()]
        titolo = []
        for r in righe[:8]:
            if re.search(r"legga attentamente|principio attivo|^\s*\w+\s*$", r, re.I) and titolo:
                break
            titolo.append(r)
        parole = _parole(" ".join(titolo))
        punti = len(cerca & parole) + 3 * len(numeri & parole)
        if punti > punti_max:
            migliore, punti_max = i, punti
    inizio = pezzi[migliore]
    fine = pezzi[migliore + 1] if migliore + 1 < len(pezzi) else len(testo)
    return testo[inizio:fine], testo[:inizio].count("\f") + 1


def leggi_foglietto(testo, confezione="", forma=""):
    """Estrae dal foglio illustrativo le parti utili: a cosa serve, avvertenze, come si usa."""
    foglio, pagina = scegli_foglietto(testo, confezione, forma)
    foglio = pulisci(foglio)
    titolo = " ".join(r.strip() for r in foglio.split("\n")[1:12] if r.strip() and len(r.strip()) > 3)[:160]
    return {
        "titolo_foglio": titolo,
        "pagina": pagina,
        "indicazioni": sezione(foglio, 1),
        "avvertenze": sezione(foglio, 2),
        "posologia": sezione(foglio, 3),
    }


class _Farmacie(HTMLParser):
    """Legge le schede 'li.tmf-card' (nome, indirizzo, telefono, coordinate, turni)."""

    def __init__(self):
        super().__init__()
        self.farmacie, self.cur, self.campo, self.prof = [], None, None, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        if tag == "li" and "tmf-card" in cls.split():
            self.cur = {"cod": a.get("data-cod"), "lat": a.get("data-lat"), "lon": a.get("data-lon"),
                        "turni": a.get("data-turni"), "nome": "", "indirizzo": "", "telefono": ""}
            self.prof = 0
        if self.cur is not None:
            if tag == "li":
                self.prof += 1
            if "tmf-card-nome" in cls:
                self.campo = "nome"
            elif "tmf-card-ind" in cls:
                self.campo = "indirizzo"
            elif "tmf-btn-chiama" in cls:
                self.campo = "telefono"

    def handle_endtag(self, tag):
        if self.cur is None:
            return
        if tag in ("a", "div", "span"):
            self.campo = None
        if tag == "li":
            self.prof -= 1
            if self.prof == 0:
                self.farmacie.append(self.cur)
                self.cur = None

    def handle_data(self, data):
        if self.cur is not None and self.campo:
            self.cur[self.campo] += data


def nome_breve(nome, confezione):
    """«NUROFEN FEBBRE E DOLORE» + «BAMBINI 100 MG/5 ML SOSPENSIONE ORALE ... FLACONE DA 150 ML» → «Nurofen febbre e dolore bambini 100 mg/5 ml sospensione orale»."""
    conf = re.sub(r"[\"“”«»]", " ", (confezione or "").lower())
    conf = re.split(r"\b(flacone|flaconcino|blister|astuccio|tubo|bustin[ae]\b.*|contenitore|in pet|in vetro|con siringa|con bicchier|con cucchiai|gusto)\b", conf)[0]
    conf = re.sub(r"\s+\d+\s*(compresse|supposte|capsule|bustine|cerotti|fiale|ovuli|pastiglie|caramelle|confetti)\s*$", "", conf.strip())
    conf = re.sub(r"(\d)\s*,\s*(\d)", r"\1,\2", re.sub(r"\s+\d+\s*$", "", conf.strip()))
    base = (nome or "").strip().lower().capitalize()
    return " ".join(f"{base} {conf}".split())[:80]


def distanza_km(lat1, lon1, lat2, lon2):
    r = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class Salute:
    def __init__(self, mag, cartella: Path):
        self.mag = mag
        self.db = mag.db
        self.cartella = cartella
        cartella.mkdir(parents=True, exist_ok=True)
        self.db.cx.executescript(SCHEMA)
        if not self.db.one("SELECT id FROM magazzini WHERE nome = 'Farmaci'"):
            self.db.salva_magazzino(None, {"nome": "Farmaci", "icona": "💊", "colore": "#c4704f", "deperibile": 0})
        if not self.db.one("SELECT id FROM bambini LIMIT 1"):
            for nome in [b.strip() for b in str(mag.opt.get("bambini") or "").split(",") if b.strip()]:
                self.db.x("INSERT INTO bambini(nome) VALUES (?)", (nome,))
        self._cache_turni = (0, None)
        self.fonti = {}
        self.terapie = Terapie(self)
        self.ultima_di_turno = None

    # --- AIFA -----------------------------------------------------------
    async def aifa(self, query):
        async with self.mag.http.get(AIFA + "formadosaggio/ricerca", params={"query": query, "page": 0}) as r:
            if r.status != 200:
                return []
            j = await r.json(content_type=None)
        out = []
        for f in (j.get("data") or {}).get("content") or []:
            med = f.get("medicinale") or {}
            for c in f.get("confezioni") or []:
                out.append({
                    "nome": " ".join((med.get("denominazioneMedicinale") or "").split()).rstrip(" ."), "confezione": " ".join(re.sub(r"[\"“”«»]", "", c.get("denominazionePackage") or "").split()),
                    "aic": c.get("aic"), "aic6": str(med.get("aic6") or "").zfill(6), "codice_sis": str(med.get("codiceSis") or ""),
                    "principio_attivo": ", ".join(f.get("principiAttiviIt") or []).lower(), "forma": f.get("formaFarmaceutica"), "dosaggio": f.get("descrizioneFormaDosaggio"),
                    "atc": ", ".join(f.get("codiceAtc") or []), "ricetta": 1 if c.get("flagPrescrizione") == "1" else 0,
                    "fornitura": ", ".join(c.get("descrizioniRf") or []), "nome_breve": nome_breve(med.get("denominazioneMedicinale"), c.get("denominazionePackage")),
                    "commercio": c.get("flagCommercio") == 1, "revocato": bool(f.get("revocato") or f.get("sospeso")),
                })
        return out

    async def cerca_aic(self, codice):
        aic = re.sub(r"\D", "", codice)[-9:].zfill(9)
        trovati = [x for x in await self.aifa(aic) if x["aic"] == aic]
        return trovati[0] if trovati else None

    async def scarica_foglietto(self, pid):
        f = self.db.one("SELECT * FROM farmaci WHERE prodotto_id = ?", (pid,))
        if not f or not f["codice_sis"] or not f["aic6"]:
            return None
        url = f"{AIFA}organizzazione/{f['codice_sis']}/farmaci/{f['aic6']}/stampati"
        async with self.mag.http.get(url, params={"ts": "FI"}, headers={"Accept": "application/pdf"}) as r:
            if r.status != 200:
                raise ApiError(502, "AIFA non ha restituito il foglietto")
            contenuto = await r.read()
        if not contenuto.startswith(b"%PDF"):
            raise ApiError(502, "Il foglietto AIFA non è un PDF")
        nome = f"fi_{f['codice_sis']}_{f['aic6']}.pdf"
        (self.cartella / nome).write_bytes(contenuto)
        testo = await asyncio.to_thread(lambda: subprocess.run(["pdftotext", "-layout", str(self.cartella / nome), "-"],
                                                                 capture_output=True, text=True, timeout=60).stdout)
        (self.cartella / nome.replace(".pdf", ".txt")).write_text(testo)
        parti = leggi_foglietto(testo, f["confezione"] or "", f["forma"] or "")
        pediatrico = None
        if parti["posologia"] or parti["indicazioni"]:
            t = f"{parti['indicazioni'] or ''} {parti['posologia'] or ''}".lower()
            pediatrico = 1 if re.search(r"bambin|pediatric|lattant|neonat|kg di peso|peso corporeo", t) else 0
        self.db.x("UPDATE farmaci SET foglietto = ?, pagina = ?, titolo_foglio = ?, indicazioni = ?, posologia = ?, avvertenze = ?, "
                  "pediatrico = COALESCE(?, pediatrico), aggiornato = ? WHERE prodotto_id = ?",
                  (nome, parti["pagina"], parti["titolo_foglio"], parti["indicazioni"], parti["posologia"], parti["avvertenze"],
                   pediatrico, datetime.now().isoformat(timespec="seconds"), pid))
        return nome

    def salva_farmaco(self, pid, info):
        self.db.x("INSERT OR REPLACE INTO farmaci(prodotto_id, aic, confezione, codice_sis, aic6, principio_attivo, forma, atc, ricetta, pediatrico, aggiornato) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (pid, info.get("aic"), info.get("confezione"), info.get("codice_sis"), info.get("aic6"), info.get("principio_attivo"),
                   info.get("forma"), info.get("atc"), info.get("ricetta"), info.get("pediatrico"), datetime.now().isoformat(timespec="seconds")))

    def farmaci(self):
        righe = self.db.q("""
          SELECT p.id, p.nome, p.unita, f.aic, f.principio_attivo, f.forma, f.ricetta, f.pediatrico, f.foglietto,
                 f.indicazioni IS NOT NULL AS ha_testo,
                 COALESCE((SELECT SUM(quantita) FROM lotti l WHERE l.prodotto_id = p.id AND l.quantita > 0), 0) AS giacenza,
                 (SELECT MIN(scadenza) FROM lotti l WHERE l.prodotto_id = p.id AND l.quantita > 0 AND l.scadenza IS NOT NULL) AS scadenza
          FROM prodotti p JOIN magazzini m ON m.id = p.magazzino_id LEFT JOIN farmaci f ON f.prodotto_id = p.id
          WHERE p.attivo = 1 AND m.nome = 'Farmaci' ORDER BY p.nome COLLATE NOCASE""")
        oggi = date.today().isoformat()
        for r in righe:
            r["scaduto"] = bool(r["scadenza"] and r["scadenza"] < oggi)
        return righe

    def dettaglio(self, pid):
        return self.db.one("SELECT * FROM farmaci WHERE prodotto_id = ?", (pid,))

    # --- bambini e diario -------------------------------------------------
    def bambini(self):
        out = self.db.q("SELECT * FROM bambini ORDER BY nascita IS NULL, nascita DESC, nome")
        for b in out:
            b["eta_mesi"] = eta_mesi(b["nascita"])
            b["eta"] = eta_testo(b["eta_mesi"])
        return out

    def diario(self, persona=None, giorni=7):
        dal = (datetime.now() - timedelta(days=giorni)).isoformat(timespec="minutes")
        sql, args = "SELECT * FROM diario_salute WHERE quando >= ?", [dal]
        if persona:
            sql += " AND persona = ?"
            args.append(persona)
        return self.db.q(sql + " ORDER BY quando DESC", args)

    def ultima_dose(self, persona, principio):
        if not principio:
            return None
        return self.db.one("SELECT * FROM diario_salute WHERE persona = ? AND tipo = 'farmaco' AND principio_attivo = ? ORDER BY quando DESC LIMIT 1",
                           (persona, principio))

    # --- sintomi ----------------------------------------------------------
    def allarmi(self, testo, persona=None, temperatura=None):
        t = " " + (testo or "").lower() + " "
        trovati = [nome for pat, nome in ALLARMI if re.search(pat, t)]
        b = self.db.one("SELECT * FROM bambini WHERE nome = ?", (persona,)) if persona else None
        mesi = eta_mesi(b["nascita"]) if b and b["nascita"] else None
        temp = temperatura
        m = re.search(r"\b(3[89]|4[0-2])(?:[.,](\d))?\s*(?:°|gradi)?", t)
        if temp is None and m and re.search(r"febbre|temperatura|°|gradi", t):
            temp = float(f"{m.group(1)}.{m.group(2) or 0}")
        if temp is not None:
            if mesi is not None and mesi < 3 and temp >= 38:
                trovati.append("Febbre in un bambino sotto i 3 mesi")
            elif temp >= 40:
                trovati.append("Febbre molto alta (40 °C o più)")
        return trovati

    async def consiglia(self, sintomo, persona=None, temperatura=None):
        sintomo = (sintomo or "").strip()
        if not sintomo:
            raise ApiError(400, "Descrivi il sintomo")
        allarmi = self.allarmi(sintomo, persona, temperatura)
        b = self.db.one("SELECT * FROM bambini WHERE nome = ?", (persona,)) if persona else None
        validi = [f for f in self.farmaci() if f["giacenza"] > 0 and not f["scaduto"]]
        dettagli = {f["id"]: self.dettaglio(f["id"]) or {} for f in validi}

        def adatto(f):
            titolo = (dettagli[f["id"]].get("titolo_foglio") or f["nome"] or "").lower()
            solo_piccoli = re.search(r"neonat|prima infanzia|bambin|pediatric|lattant", titolo) and not re.search(r"adult", titolo)
            if not b:
                return not solo_piccoli
            if not f["pediatrico"]:
                return False
            ind = (dettagli[f["id"]].get("indicazioni") or "").lower().replace(",", ".")
            if b["peso"]:
                m = re.search(r"peso[^.]{0,40}?tra\s*(\d+(?:\.\d+)?)\s*(?:kg)?\s*e\s*(\d+(?:\.\d+)?)\s*kg", ind)
                if m and not float(m.group(1)) <= b["peso"] <= float(m.group(2)):
                    return False
                m = re.search(r"peso[^.]{0,40}?(?:a partire da|superiore a|di almeno|da)\s*(\d+(?:\.\d+)?)\s*kg", ind)
                if m and b["peso"] < float(m.group(1)):
                    return False
            return True

        in_casa = [f for f in validi if adatto(f)]
        elenco = "\n".join(
            f"- id {f['id']}: {f['nome']} ({f['principio_attivo'] or 'principio attivo non noto'}; {f['forma'] or ''}). "
            f"Indicazioni dal foglietto: {(dettagli[f['id']].get('indicazioni') or 'non disponibili')[:700]}"
            for f in in_casa)
        risultato = {"allarmi": allarmi, "farmaci": [], "consigli": [], "medico": None, "fonte": None,
                     "esclusi": len(validi) - len(in_casa), "per_bambino": bool(b)}
        if not in_casa:
            risultato["consigli"] = ["In casa non c'è un farmaco valido adatto: chiedi al farmacista, al medico o al pediatra."]
            return risultato
        chi = f"un bambino di {eta_testo(eta_mesi(b['nascita']))}" + (f", {b['peso']:g} kg" if b and b["peso"] else "") if b and b["nascita"] \
            else ("un bambino" if b else "un adulto")
        istruzioni = (
            "Sei un assistente informativo per una famiglia italiana, NON un medico. Non fare diagnosi e NON indicare dosi.\n"
            f"Persona: {chi}. Sintomo riferito: «{sintomo}».\n"
            "Farmaci presenti in casa, con le indicazioni del foglio illustrativo ufficiale AIFA:\n" + elenco + "\n\n"
            "Compito: indica SOLO i farmaci dell'elenco che riportano esplicitamente questo disturbo tra le indicazioni del foglietto "
            "e che il foglietto non esclude per questa persona (età/peso). Per ognuno cita in breve l'indicazione del foglietto. "
            "Aggiungi 2-3 consigli generali non farmacologici e quando è meglio sentire il medico o il pediatra.\n"
            'Rispondi SOLO con JSON: {"farmaci":[{"id":12,"perche":"..."}],"consigli":["..."],"medico":"quando chiamare il medico"}')
        payload = {"task_name": "Sintomo e farmaci di casa", "instructions": istruzioni}
        if self.mag.opt.get("ai_task_entity"):
            payload["entity_id"] = self.mag.opt["ai_task_entity"]
        try:
            res = await self.mag.ha.call_service("ai_task", "generate_data", payload, return_response=True)
            dati = estrai_json(((res or {}).get("service_response") or {}).get("data"))
            validi = {f["id"] for f in in_casa}
            risultato["farmaci"] = [{"id": int(x["id"]), "perche": x.get("perche")} for x in dati.get("farmaci", []) if int(x.get("id", 0)) in validi]
            risultato["consigli"] = dati.get("consigli") or []
            risultato["medico"] = dati.get("medico")
            risultato["fonte"] = "ai"
        except Exception as e:
            log.info("Assistente AI non disponibile (%s): uso la ricerca per parole", e)
            parole = [p for p in re.findall(r"[a-zà-ù]{4,}", sintomo.lower()) if p not in ("dolore", "molto", "forte", "poco", "anche")]
            radici = {p[:5] for p in parole} | ({"febbr", "dolor"} if "febbre" in sintomo.lower() else set())
            for f in in_casa:
                ind = (dettagli[f["id"]].get("indicazioni") or "").lower()
                colpi = [r for r in radici if r in ind]
                if colpi:
                    risultato["farmaci"].append({"id": f["id"], "perche": "Il foglietto cita: " + ", ".join(sorted(colpi))})
            risultato["fonte"] = "parole"
        for x in risultato["farmaci"]:
            f = next(y for y in in_casa if y["id"] == x["id"])
            d = dettagli[x["id"]]
            x.update({"nome": f["nome"], "principio_attivo": f["principio_attivo"], "forma": f["forma"], "foglietto": f["foglietto"],
                      "posologia": d.get("posologia"), "pediatrico": f["pediatrico"]})
            if persona:
                u = self.ultima_dose(persona, f["principio_attivo"])
                if u:
                    x["ultima_dose"] = u["quando"]
        return risultato

    # --- farmacie di turno --------------------------------------------
    async def farmacie_di_turno(self, casa):
        adesso = time.time()
        if self._cache_turni[1] is not None and adesso - self._cache_turni[0] < 1800:
            elenco = self._cache_turni[1]
        else:
            comuni = [c.strip().lower().replace(" ", "-") for c in str(self.mag.opt.get("comuni_farmacie") or "").split(",") if c.strip()]

            limite = asyncio.Semaphore(3)
            self.fonti = {}

            async def leggi(c):
                async with limite:
                    for tentativo in range(2):
                        try:
                            async with self.mag.http.get(f"{TORRINO}{c}/", headers={"Accept-Language": "it-IT,it;q=0.9"}) as r:
                                self.fonti[c] = r.status
                                if r.status == 200:
                                    return c, await r.text()
                        except Exception as e:
                            self.fonti[c] = str(e)[:60]
                            log.info("Turni %s non letti: %s", c, e)
                        await asyncio.sleep(1.5)
                    return c, ""

            elenco, visti = [], set()
            for c, html in await asyncio.gather(*(leggi(c) for c in comuni[:15])):
                p = _Farmacie()
                p.feed(html)
                for f in p.farmacie:
                    chiave = f["cod"] or f"{' '.join(f['nome'].split()).lower()}|{f['lat']}|{f['lon']}"
                    if chiave in visti:
                        continue
                    visti.add(chiave)
                    try:
                        turni = json.loads(f["turni"] or "[]")
                    except json.JSONDecodeError:
                        turni = []
                    elenco.append({"nome": " ".join(f["nome"].split()), "indirizzo": " ".join(f["indirizzo"].split()), "comune": c.replace("-", " ").title(),
                                   "telefono": re.sub(r"[^\d ]", "", f["telefono"]).strip(), "lat": float(f["lat"] or 0), "lon": float(f["lon"] or 0),
                                   "turni": [{"inizio": t["i"], "fine": t["f"], "tipo": t.get("t")} for t in turni if t.get("i") and t.get("f")]})
            if not elenco:
                return []
            self._cache_turni = (adesso, elenco)
        out = []
        for f in elenco:
            km = round(distanza_km(casa[0], casa[1], f["lat"], f["lon"]), 1) if f["lat"] and casa else None
            attuale = next((t for t in f["turni"] if t["inizio"] <= adesso < t["fine"]), None)
            prossimo = min((t for t in f["turni"] if t["inizio"] > adesso), key=lambda t: t["inizio"], default=None)
            out.append({**{k: v for k, v in f.items() if k != "turni"}, "km": km, "di_turno": bool(attuale),
                        "turno_fine": datetime.fromtimestamp(attuale["fine"]).isoformat(timespec="minutes") if attuale else None,
                        "prossimo_inizio": datetime.fromtimestamp(prossimo["inizio"]).isoformat(timespec="minutes") if prossimo else None,
                        "prossimo_fine": datetime.fromtimestamp(prossimo["fine"]).isoformat(timespec="minutes") if prossimo else None})
        out.sort(key=lambda f: (not f["di_turno"], f["km"] if f["km"] is not None else 999))
        self.ultima_di_turno = next((f for f in out if f["di_turno"]), None)
        for f in out:
            f["mappa"] = f"https://www.google.com/maps/dir/?api=1&destination={f['lat']},{f['lon']}" if f["lat"] else None
        return out


# ===================== TERAPIE =====================
def _min(dt: datetime):
    return dt.isoformat(timespec="minutes")


class Terapie:
    """Promemoria di una terapia: orari e quantità li scrive chi la imposta (da ricetta o foglietto), l'app non calcola dosi."""

    def __init__(self, salute):
        self.s = salute
        self.db = salute.db

    def crea(self, dati):
        persona = (dati.get("persona") or "").strip()[:40]
        farmaco = (dati.get("farmaco") or "").strip()[:80]
        pid = int(dati["prodotto_id"]) if dati.get("prodotto_id") else None
        if pid:
            p = self.db.one("SELECT nome FROM prodotti WHERE id = ?", (pid,))
            if not p:
                raise ApiError(404, "Farmaco non trovato")
            farmaco = farmaco or p["nome"]
        if not persona or not farmaco:
            raise ApiError(400, "Indica per chi e quale farmaco")
        try:
            ogni = float(str(dati.get("ogni_ore")).replace(",", "."))
            giorni = int(dati.get("giorni"))
            inizio = datetime.fromisoformat(str(dati.get("inizio"))[:16])
        except (TypeError, ValueError):
            raise ApiError(400, "Controlla ogni quante ore, per quanti giorni e la prima dose")
        if not 1 <= ogni <= 168 or not 1 <= giorni <= 90:
            raise ApiError(400, "Ogni 1–168 ore, per 1–90 giorni")
        quantita = (dati.get("quantita") or "").strip()[:40] or None
        with self.db.tx():
            tid = self.db.x("INSERT INTO terapie(persona, prodotto_id, farmaco, quantita, ogni_ore, inizio, giorni, nota, creata) "
                            "VALUES (?,?,?,?,?,?,?,?,?)",
                            (persona, pid, farmaco, quantita, ogni, _min(inizio), giorni, (dati.get("nota") or "").strip()[:200] or None,
                             _min(datetime.now()))).lastrowid
            fine = inizio + timedelta(days=giorni)
            t, n = inizio, 1
            while t < fine and n <= 1000:
                self.db.x("INSERT INTO dosi_terapia(terapia_id, numero, previsto) VALUES (?,?,?)", (tid, n, _min(t)))
                t += timedelta(hours=ogni)
                n += 1
        return tid

    def interrompi(self, tid):
        self.db.x("UPDATE terapie SET attiva = 0 WHERE id = ?", (tid,))
        self.db.x("UPDATE dosi_terapia SET stato = 'annullata' WHERE terapia_id = ? AND stato = 'attesa'", (tid,))

    def elimina(self, tid):
        self.db.x("DELETE FROM terapie WHERE id = ?", (tid,))

    def elenco(self, tutte=False):
        righe = self.db.q("SELECT * FROM terapie %s ORDER BY attiva DESC, inizio DESC LIMIT 30" % ("" if tutte else "WHERE attiva = 1"))
        adesso = _min(datetime.now())
        for t in righe:
            dosi = self.db.q("SELECT * FROM dosi_terapia WHERE terapia_id = ? ORDER BY numero", (t["id"],))
            t["totale"] = len(dosi)
            t["date"] = sum(1 for d in dosi if d["stato"] == "data")
            t["non_confermate"] = sum(1 for d in dosi if d["stato"] == "non_confermata")
            t["prossima"] = next((d for d in dosi if d["stato"] == "attesa"), None)
            t["in_corso"] = [d for d in dosi if d["stato"] in ("attesa", "non_confermata") and d["previsto"] <= adesso][-3:]
            t["oggi"] = [d for d in dosi if d["previsto"][:10] == adesso[:10]]
            if t["attiva"] and not t["prossima"] and not t["in_corso"]:
                self.db.x("UPDATE terapie SET attiva = 0 WHERE id = ?", (t["id"],))
                t["attiva"] = 0
        return righe

    def dose(self, did):
        return self.db.one("SELECT d.*, t.persona, t.farmaco, t.quantita, t.prodotto_id, t.ogni_ore "
                           "FROM dosi_terapia d JOIN terapie t ON t.id = d.terapia_id WHERE d.id = ?", (did,))

    def conferma(self, did, quando=None):
        d = self.dose(did)
        if not d:
            raise ApiError(404, "Dose non trovata")
        if d["stato"] == "data":
            return d
        quando = quando or _min(datetime.now())
        principio = (self.s.dettaglio(d["prodotto_id"]) or {}).get("principio_attivo") if d["prodotto_id"] else None
        diario = self.db.x("INSERT INTO diario_salute(persona, quando, tipo, prodotto_id, farmaco, principio_attivo, quantita, nota) "
                           "VALUES (?,?,?,?,?,?,?,?)",
                           (d["persona"], quando, "farmaco", d["prodotto_id"], d["farmaco"], principio, d["quantita"],
                            f"Terapia, dose {d['numero']} delle {d['previsto'][11:16]}")).lastrowid
        self.db.x("UPDATE dosi_terapia SET stato = 'data', confermata = ?, diario_id = ? WHERE id = ?", (quando, diario, did))
        return self.dose(did)

    def salta(self, did):
        self.db.x("UPDATE dosi_terapia SET stato = 'saltata' WHERE id = ? AND stato != 'data'", (did,))

    def rimanda(self, did, minuti=RIAVVISO_MIN):
        self.db.x("UPDATE dosi_terapia SET prossimo_avviso = ? WHERE id = ? AND stato = 'attesa'",
                  (_min(datetime.now() + timedelta(minutes=minuti)), did))

    def da_avvisare(self):
        """Dosi arrivate all'ora: ritorna (dose, tipo) con tipo 'avviso' o 'scaduta'."""
        adesso = datetime.now()
        out = []
        for d in self.db.q("SELECT d.*, t.persona, t.farmaco, t.quantita, (SELECT COUNT(*) FROM dosi_terapia x WHERE x.terapia_id = d.terapia_id) AS totale "
                           "FROM dosi_terapia d JOIN terapie t ON t.id = d.terapia_id "
                           "WHERE d.stato = 'attesa' AND t.attiva = 1 AND d.previsto <= ?", (_min(adesso),)):
            if d["prossimo_avviso"] and d["prossimo_avviso"] > _min(adesso):
                continue
            if datetime.fromisoformat(d["previsto"]) < adesso - timedelta(hours=12):
                self.db.x("UPDATE dosi_terapia SET stato = 'non_confermata' WHERE id = ?", (d["id"],))
                continue
            if d["avvisi"] >= MAX_AVVISI:
                self.db.x("UPDATE dosi_terapia SET stato = 'non_confermata' WHERE id = ?", (d["id"],))
                out.append((d, "scaduta"))
            else:
                self.db.x("UPDATE dosi_terapia SET avvisi = avvisi + 1, prossimo_avviso = ? WHERE id = ?",
                          (_min(adesso + timedelta(minutes=RIAVVISO_MIN)), d["id"]))
                d["avvisi"] += 1
                out.append((d, "avviso"))
        return out

    def oggi(self):
        oggi = date.today().isoformat()
        return self.db.q("SELECT d.*, t.persona, t.farmaco, t.quantita FROM dosi_terapia d JOIN terapie t ON t.id = d.terapia_id "
                         "WHERE t.attiva = 1 AND substr(d.previsto, 1, 10) = ? ORDER BY d.previsto", (oggi,))
