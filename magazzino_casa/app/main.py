"""Magazzino Casa – app per Home Assistant: magazzini di casa, scorte, scadenze, previsioni,
lista spesa Alexa, offerte Keepa, promemoria, spesa mensile e ricette anti-spreco."""
import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import unicodedata
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

from db import Store, arrotonda
from errori import ApiError, estrai_json
import estratti
from conti import Conti
from salute import Salute
from casa import Casa, Impianto
from beni import Beni
from ha import HAClient

VERSION = "2.5.0"
DATA_DIR = Path(os.environ.get("MAG_DATA", "/data"))
STATIC_DIR = Path(__file__).parent / "static"
FOTO_DIR = DATA_DIR / "foto"
INGRESS_IP = "172.30.32.2"
KEEPA_DOMINI = {"amazon.it": 8, "amazon.de": 3, "amazon.fr": 4, "amazon.es": 9, "amazon.co.uk": 2, "amazon.com": 1}

OPZIONI_DEFAULT = {
    "notify_service": "notify.notify",
    "shopping_list_entity": "todo.shopping_list",
    "giorni_preavviso_scadenza": 3,
    "giorni_anticipo_esaurimento": 5,
    "ora_avvisi": "09:00",
    "ora_ricette": "17:00",
    "ai_task_entity": "",
    "persone": 4,
    "attrezzature": "forno, microonde, sous vide, forno a legna, griglia a gas",
    "keepa_mittente": "keepa.com",
    "dominio_amazon": "amazon.it",
    "chi_paga": "Io",
    "fornitori_bollette": "energyme, enel, hera, acegas, wind, windtre, vodafone, tim, iliad, fastweb, cafc, plenitude",
    "sensore_prelievo_rete": "",
    "sensore_immissione_rete": "",
    "sensore_produzione_fv": "",
    "sensore_ricarica_auto": "",
    "sensore_km_auto": "",
    "sensore_potenza_frigo": "",
    "sensore_potenza_congelatore": "",
    "minuti_allarme_frigo": 150,
    "prezzo_kwh_default": 0.3,
    "bambini": "",
    "comuni_farmacie": "",
    "ora_menu_settimana": "19:00",
    "sensore_potenza_rete": "",
    "sensore_batteria": "",
    "soglia_surplus_w": 1500,
    "soglia_batteria": 90,
    "fv_confronto": "",
    "soglia_rendimento_fv": 70,
    "batteria_minima_giorno": 30,
    "sensore_pozzo_energia": "",
    "sensore_pozzo_accensioni_ora": "",
    "soglia_accensioni_ora": 15,
    "pozzo_notte_kwh": 0.05,
    "ora_riepilogo_mensile": "20:00",
    "parola_bollette_inoltrate": "bolletta",
    "chi_bollette_inoltrate": "",
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("magazzino")

ASIN_RE = re.compile(r"(?:/dp/|/gp/product/|/gp/aw/d/|[?&]asin=|product/\d{1,2}-)([A-Z0-9]{10})(?![A-Z0-9])", re.I)
PREZZO_RE = re.compile(r"€\s*(\d[\d.,]*)|(\d[\d.,]*)\s*€")
COLORE_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


# --- funzioni di supporto -------------------------------------------------
def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def fmt(v):
    return str(arrotonda(v or 0)).replace(".", ",")


def numero(v, campo, default=None, minimo=None):
    if v is None or v == "":
        return default
    try:
        n = float(str(v).replace(",", "."))
    except ValueError:
        raise ApiError(400, f"Il campo '{campo}' deve essere un numero")
    if minimo is not None and n < minimo:
        raise ApiError(400, f"Il campo '{campo}' non può essere minore di {fmt(minimo)}")
    return n


def data_iso(v, campo="scadenza"):
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ApiError(400, f"Data non valida in '{campo}'")


def estrai_asin(testo):
    if not testo:
        return None
    m = ASIN_RE.search(testo)
    if m:
        return m.group(1).upper()
    t = testo.strip().upper()
    return t if re.fullmatch(r"[A-Z0-9]{10}", t) and not t.isdigit() else None


def estrai_prezzo(testo):
    m = PREZZO_RE.search(testo or "")
    if not m:
        return None
    grezzo = (m.group(1) or m.group(2)).strip(".,")
    if "," in grezzo:
        grezzo = grezzo.replace(".", "").replace(",", ".")
    elif re.search(r"\.\d{3}$", grezzo):
        grezzo = grezzo.replace(".", "")
    try:
        return round(float(grezzo), 2)
    except ValueError:
        return None


def giorni_testo(scadenza: str):
    s = date.fromisoformat(scadenza)
    d = (s - date.today()).days
    if d < 0:
        return f"scaduto il {s.strftime('%d/%m')}"
    if d == 0:
        return "scade oggi"
    if d == 1:
        return "scade domani"
    return f"scade tra {d} giorni"


def ora_passata(hhmm: str, adesso: datetime):
    h, _, m = str(hhmm).partition(":")
    return (adesso.hour, adesso.minute) >= (int(h), int(m or 0))


class Magazzino:
    def __init__(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        FOTO_DIR.mkdir(exist_ok=True)
        self.opt = self._leggi_opzioni()
        self.db = Store(str(DATA_DIR / "magazzino.db"))
        self.ha = HAClient()
        self.http: ClientSession | None = None
        self.panel_url = None
        self._todo_stato: dict[str, str] = {}
        self._todo_pronto = False
        self._sopprimi: set[str] = set()
        self._task = None
        self._sensori_sporchi = asyncio.Event()
        self._lock_ricette = asyncio.Lock()
        self.conti = Conti(self)
        self.salute = Salute(self, DATA_DIR / "foglietti")
        self.casa = Casa(self)
        self.impianto = Impianto(self)
        self.beni = Beni(self, DATA_DIR / "garanzie")

    @staticmethod
    def _leggi_opzioni():
        opt = dict(OPZIONI_DEFAULT)
        f = DATA_DIR / "options.json"
        if f.exists():
            try:
                opt.update({k: v for k, v in json.loads(f.read_text()).items() if v is not None})
            except Exception as e:
                log.error("options.json non leggibile: %s", e)
        return opt

    # --- ciclo di vita -------------------------------------------------
    async def avvia(self, app):
        self.ha.todo_entity = self.opt["shopping_list_entity"]
        self.ha.on_event("mobile_app_notification_action", self.on_azione_notifica)
        self.ha.on_event("imap_content", self.on_imap)
        self.ha.on_event("casa_spesa", self.conti.on_spesa_evento)
        self.ha.on_event("famiglia_bambino", self.on_bambino_famiglia)
        self.ha.on_todo = self.on_todo
        await self.ha.start()
        self.http = ClientSession(headers={"User-Agent": f"MagazzinoCasa/{VERSION} (Home Assistant app)"},
                                  timeout=ClientTimeout(total=15))
        info = await self.ha.supervisor_get("/addons/self/info")
        if info and info.get("slug"):
            self.panel_url = f"/hassio/ingress/{info['slug']}"
        self._task = [asyncio.create_task(self.pianificatore()), asyncio.create_task(self.aggiorna_sensori_loop()),
                      asyncio.create_task(self.ciclo_terapie())]
        log.info("Magazzino Casa %s avviato. Opzioni: %s", VERSION, self.opt)

    async def ferma(self, app):
        for t in self._task or []:
            t.cancel()
        await self.ha.stop()
        if self.http:
            await self.http.close()

    def cambiato(self):
        self._sensori_sporchi.set()

    # --- notifiche -----------------------------------------------------
    async def notifica(self, titolo, testo, tag=None, azioni=None, gruppo="magazzino"):
        data = {"group": gruppo, "channel": "Magazzino Casa"}
        if tag:
            data["tag"] = tag
        if azioni:
            data["actions"] = azioni
        if self.panel_url:
            data["clickAction"] = self.panel_url
        await self.ha.notify(self.opt["notify_service"], titolo, testo, data)

    def link_amazon(self, p):
        if p.get("link_amazon"):
            return p["link_amazon"]
        if p.get("asin"):
            return f"https://www.{self.opt['dominio_amazon']}/dp/{p['asin']}"
        return None

    def link_keepa(self, asin):
        return f"https://keepa.com/#!product/{KEEPA_DOMINI.get(self.opt['dominio_amazon'], 8)}-{asin}"

    def azioni_acquisto(self, p):
        azioni = [{"action": f"MAGS_{p['id']}", "title": "Aggiungi alla spesa"}]
        link = self.link_amazon(p)
        if link:
            azioni.append({"action": "URI", "title": "Vedi su Amazon", "uri": link})
        return azioni

    # --- lista della spesa ---------------------------------------------
    async def voci_spesa(self):
        if self.ha.todo_items is not None and self.ha.connesso:
            return self.ha.todo_items
        try:
            return await self.ha.todo_get_items()
        except Exception as e:
            log.warning("Lista spesa non leggibile: %s", e)
            return []

    async def in_lista(self, p):
        chiavi = {norm(p["nome"]), norm(p.get("nome_lista"))} - {""}
        return any(v.get("status") == "needs_action" and norm(v.get("summary")) in chiavi for v in await self.voci_spesa())

    async def aggiungi_spesa(self, testo):
        testo = (testo or "").strip()
        if not testo:
            raise ApiError(400, "Scrivi cosa aggiungere")
        for v in await self.voci_spesa():
            if v.get("status") == "needs_action" and norm(v.get("summary")) == norm(testo):
                return False
        await self.ha.call_service("todo", "add_item", {"entity_id": self.opt["shopping_list_entity"], "item": testo})
        return True

    def trova_prodotto(self, testo):
        """Abbina una voce della lista spesa a un prodotto del magazzino."""
        t = norm(testo)
        if not t:
            return None
        prodotti = self.db.prodotti()
        for p in prodotti:
            if t in {norm(p["nome"]), norm(p.get("nome_lista"))}:
                return p
        candidati = []
        for p in prodotti:
            for nome in filter(None, (norm(p.get("nome_lista")), norm(p["nome"]))):
                if len(nome) >= 4 and len(t) >= 4 and (nome in t or t in nome):
                    candidati.append(p)
                    break
        return candidati[0] if len(candidati) == 1 else None

    async def on_todo(self, items):
        nuovo = {i.get("uid"): i.get("status") for i in items}
        if self._todo_pronto:
            for i in items:
                uid = i.get("uid")
                if i.get("status") == "completed" and self._todo_stato.get(uid) == "needs_action":
                    if uid in self._sopprimi:
                        self._sopprimi.discard(uid)
                        continue
                    await self.chiedi_quantita(i.get("summary"))
        self._todo_stato = nuovo
        self._todo_pronto = True

    async def chiedi_quantita(self, voce):
        p = self.trova_prodotto(voce)
        if not p:
            log.info("Spuntato '%s': nessun prodotto del magazzino corrispondente", voce)
            return
        did = self.db.nuova_domanda(p["id"], voce)
        await self.notifica(
            f"🛒 Comprato: {p['nome']}",
            f"Quanti ne carico ({p['unita']})? Ora ne hai {fmt(p['giacenza'])}. Per scadenza e prezzo caricalo dall'app.",
            tag=f"mag_q_{did}",
            azioni=[{"action": f"MAGQ_{did}_1", "title": "1"}, {"action": f"MAGQ_{did}_2", "title": "2"},
                    {"action": "REPLY", "title": "Altro numero"}],
        )

    async def rispondi_quantita(self, did, quantita):
        d = self.db.domanda(did)
        if not d:
            return
        p = self.db.prodotto(d["prodotto_id"])
        self.db.elimina_domanda(did)
        if not p or quantita <= 0:
            await self.ha.notify(self.opt["notify_service"], "", "clear_notification", {"tag": f"mag_q_{did}"})
            return
        self.db.carica(p["id"], quantita, None, "spesa")
        p = self.db.prodotto(p["id"])
        await self.notifica(f"✓ Caricato: {p['nome']}", f"+{fmt(quantita)} {p['unita']}, ora ne hai {fmt(p['giacenza'])}.",
                            tag=f"mag_q_{did}")
        await self.controlla_scorte([p["id"]])
        self.cambiato()

    async def on_azione_notifica(self, data):
        azione = data.get("action") or ""
        if azione.startswith("MAGQ_"):
            try:
                _, did, q = azione.split("_")
                await self.rispondi_quantita(int(did), float(q))
            except ValueError:
                log.warning("Azione non valida: %s", azione)
        elif azione == "REPLY":
            d = self.db.ultima_domanda()
            testo = (data.get("reply_text") or "").strip()
            if d and testo:
                try:
                    q = float(testo.replace(",", "."))
                except ValueError:
                    await self.notifica("Quantità non valida", f"'{testo}' non è un numero: caricalo dall'app.",
                                        tag=f"mag_q_{d['id']}")
                    return
                await self.rispondi_quantita(d["id"], q)
        elif azione.startswith("MAGS_"):
            try:
                pid = int(azione[5:])
            except ValueError:
                return
            p = self.db.prodotto(pid)
            if p:
                try:
                    await self.aggiungi_spesa(p.get("nome_lista") or p["nome"])
                    await self.notifica(f"✓ {p['nome']}", "Aggiunto alla lista della spesa.", tag=f"mag_s_{pid}")
                except Exception as e:
                    await self.notifica(f"⚠️ {p['nome']}", f"Non sono riuscito ad aggiungerlo alla spesa: {e}", tag=f"mag_s_{pid}")
        elif azione.startswith("MAGBOL_"):
            try:
                _, esito, bid = azione.split("_")
                bid = int(bid)
            except ValueError:
                return
            if esito == "OK":
                if await self.conti.conferma_bolletta(bid):
                    await self.notifica("🧾 Bolletta registrata", "Aggiunta ai Conti.", tag=f"mag_bol_{bid}", gruppo="conti")
            else:
                self.conti.sp.scarta_bolletta(bid)
                self.cambiato()
                await self.notifica("🧾 Bolletta scartata", "Non è stata registrata.", tag=f"mag_bol_{bid}", gruppo="conti")
        elif azione == "MAGMENU_SPESA":
            n = 0
            for v in self.casa.da_comprare():
                try:
                    await self.aggiungi_spesa(v)
                    n += 1
                except Exception as e:
                    log.warning("Voce %s non aggiunta: %s", v, e)
            await self.notifica("🛒 Lista della spesa", f"Aggiunte {n} cose per le cene della settimana.", tag="mag_menu", gruppo="ricette")
        elif azione.startswith("MAGTD_") or azione.startswith("MAGTR_"):
            try:
                did = int(azione[6:])
            except ValueError:
                return
            if azione.startswith("MAGTD_"):
                try:
                    d = self.salute.terapie.conferma(did)
                except ApiError:
                    return
                await self.notifica(f"✓ {d['farmaco']}", f"Segnata alle {datetime.now():%H:%M} nel diario di {d['persona']}.",
                                    tag=f"mag_t_{did}", gruppo="terapie")
            else:
                self.salute.terapie.rimanda(did)
                await self.ha.notify(self.opt["notify_service"], "", "clear_notification", {"tag": f"mag_t_{did}"})
            self.cambiato()
        elif azione.startswith("MAGPF_") or azione.startswith("MAGPR_"):
            try:
                rid = int(azione[6:])
            except ValueError:
                return
            r = self.db.promemoria_uno(rid)
            if not r:
                return
            if azione.startswith("MAGPF_"):
                esito = self.db.promemoria_fatto(rid)
                testo = f"Fatto. Prossima volta tra {r['ogni_giorni']} giorni."
                if esito and esito["scaricato"]:
                    testo += f" Scaricato {fmt(esito['scaricato'])} {r['prodotto_unita'] or ''} di {r['prodotto']}."
                    await self.controlla_scorte([esito["prodotto_id"]])
                await self.notifica(f"✓ {r['nome']}", testo, tag=f"mag_p_{rid}", gruppo="promemoria")
            else:
                self.db.rimanda_promemoria(rid, 1)
                await self.notifica(f"⏭ {r['nome']}", "Te lo ricordo domani.", tag=f"mag_p_{rid}", gruppo="promemoria")
            self.cambiato()

    async def on_bambino_famiglia(self, data):
        """L'app Famiglia manda data di nascita e ultimo peso: li tengo allineati in Salute."""
        nome = (data or {}).get("nome")
        if not nome:
            return
        b = self.db.one("SELECT * FROM bambini WHERE nome = ?", (nome,))
        if not b:
            self.db.x("INSERT INTO bambini(nome) VALUES (?)", (nome,))
            b = self.db.one("SELECT * FROM bambini WHERE nome = ?", (nome,))
        nascita = data.get("nascita") or b["nascita"]
        peso, peso_data = b["peso"], b["peso_data"]
        if data.get("peso") and (not peso_data or (data.get("peso_data") or "") >= peso_data):
            peso, peso_data = data["peso"], data.get("peso_data")
        self.db.x("UPDATE bambini SET nascita = ?, peso = ?, peso_data = ? WHERE id = ?", (nascita, peso, peso_data, b["id"]))
        log.info("Dati di %s aggiornati da Famiglia", nome)

    # --- terapie -------------------------------------------------------
    async def avvisa_dose(self, d, tipo):
        chi = "" if d["persona"] == "Adulto" else f"{d['persona']}: "
        ora_d = d["previsto"][11:16]
        if tipo == "scaduta":
            await self.notifica(f"⚠️ {chi}{d['farmaco']}", f"Dose delle {ora_d} non confermata. Se l'hai data, segnala dall'app.",
                                tag=f"mag_t_{d['id']}", gruppo="terapie",
                                azioni=[{"action": f"MAGTD_{d['id']}", "title": "L'ho data"}])
            return
        testo = f"Ore {ora_d}" + (f" · {d['quantita']}" if d["quantita"] else "") + f" · dose {d['numero']} di {d['totale']}"
        if d["avvisi"] > 1:
            testo += f" · {d['avvisi']}º avviso"
        await self.notifica(f"💊 {chi}{d['farmaco']}", testo, tag=f"mag_t_{d['id']}", gruppo="terapie",
                            azioni=[{"action": f"MAGTD_{d['id']}", "title": "✓ Dato"},
                                    {"action": f"MAGTR_{d['id']}", "title": "Tra 15 min"}])

    async def ciclo_terapie(self):
        await asyncio.sleep(15)
        while True:
            try:
                for d, tipo in self.salute.terapie.da_avvisare():
                    await self.avvisa_dose(d, tipo)
                    self.cambiato()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Errore nelle terapie")
            await asyncio.sleep(60)

    # --- scorte, esaurimento, scadenze, promemoria ---------------------
    async def controlla_scorte(self, ids=None):
        anticipo = int(self.opt["giorni_anticipo_esaurimento"])
        for p in self.db.prodotti(ids):
            k_scorta, k_esaur = f"scorta:{p['id']}", f"esaur:{p['id']}"
            in_esaurimento = p["giorni_rimasti"] is not None and p["giacenza"] > 0 and p["giorni_rimasti"] <= anticipo
            if not p["sotto_scorta"]:
                self.db.cancella_avviso(k_scorta)
            if not in_esaurimento:
                self.db.cancella_avviso(k_esaur)
            if p["sotto_scorta"] and not self.db.avviso_inviato(k_scorta):
                self.db.segna_avviso(k_scorta)
                self.db.segna_avviso(k_esaur)
                if not await self.in_lista(p):
                    await self.notifica(
                        f"{p['magazzino_icona'] or '📦'} Scorta bassa: {p['nome']}",
                        f"Rimasti {fmt(p['giacenza'])} {p['unita']} (avviso a {fmt(p['scorta_min'])}). Lo aggiungo alla spesa?",
                        tag=f"mag_s_{p['id']}", azioni=self.azioni_acquisto(p))
            elif in_esaurimento and not p["sotto_scorta"] and not self.db.avviso_inviato(k_esaur):
                self.db.segna_avviso(k_esaur)
                if not await self.in_lista(p):
                    g = p["giorni_rimasti"]
                    quando = "oggi" if g <= 0 else "domani" if g == 1 else f"tra circa {g} giorni"
                    await self.notifica(
                        f"⏳ Sta per finire: {p['nome']}",
                        f"Al ritmo di consumo attuale finisce {quando} ({fmt(p['giacenza'])} {p['unita']} rimasti). "
                        "Ordinalo ora per non restare senza.",
                        tag=f"mag_s_{p['id']}", azioni=self.azioni_acquisto(p))

    async def controlla_scadenze(self):
        entro = date.today() + timedelta(days=int(self.opt["giorni_preavviso_scadenza"]))
        nuovi = [l for l in self.db.lotti_in_scadenza(entro) if not self.db.avviso_inviato(f"scad:{l['id']}")]
        if not nuovi:
            return
        righe = [f"• {l['nome']} ({fmt(l['quantita'])} {l['unita']}, {l['magazzino'] or '—'}): {giorni_testo(l['scadenza'])}"
                 for l in nuovi[:8]]
        if len(nuovi) > 8:
            righe.append(f"…e altri {len(nuovi) - 8}")
        await self.notifica("⏰ Prodotti in scadenza", "\n".join(righe), tag="mag_scadenze")
        for l in nuovi:
            self.db.segna_avviso(f"scad:{l['id']}")

    async def controlla_promemoria(self):
        oggi = date.today().isoformat()
        for r in self.db.promemoria():
            if r["giorni"] > 0:
                continue
            chiave = f"prom:{r['id']}:{oggi}"
            if self.db.avviso_inviato(chiave):
                continue
            self.db.segna_avviso(chiave)
            testo = "È il momento." if r["giorni"] == 0 else f"In ritardo di {-r['giorni']} giorni."
            if r["prodotto"]:
                testo += f" Userà {fmt(r['quantita_prodotto'])} {r['prodotto_unita']} di {r['prodotto']} dal magazzino."
            await self.notifica(f"{r['icona']} {r['nome']}", testo, tag=f"mag_p_{r['id']}", gruppo="promemoria",
                                azioni=[{"action": f"MAGPF_{r['id']}", "title": "✓ Fatto"},
                                        {"action": f"MAGPR_{r['id']}", "title": "Domani"}])

    async def pianificatore(self):
        await asyncio.sleep(20)
        while True:
            try:
                await self.controlla_scorte()
                adesso = datetime.now()
                giorno = adesso.date().isoformat()
                await self.conti.controlla_frigo()
                if ora_passata(self.opt["ora_avvisi"], adesso) and not self.db.avviso_inviato(f"giro:{giorno}"):
                    self.db.segna_avviso(f"giro:{giorno}")
                    await self.controlla_scadenze()
                    await self.controlla_promemoria()
                    await self.conti.controlla_ricorrenti()
                    await self.conti.controlla_budget()
                if ora_passata("03:30", adesso) and not self.db.avviso_inviato(f"copia_db:{giorno}"):
                    self.db.segna_avviso(f"copia_db:{giorno}")
                    try:
                        log.info("Copia del database: %s", self.db.copia_di_sicurezza("/share/backup_app_casa", "magazzino"))
                    except Exception as e:
                        log.warning("Copia del database non riuscita: %s", e)
                domani = adesso.date() + timedelta(days=1)
                if domani.day == 1 and ora_passata(self.opt["ora_riepilogo_mensile"], adesso) and not self.db.avviso_inviato(f"mensile:{giorno}"):
                    self.db.segna_avviso(f"mensile:{giorno}")
                    await self.conti.resoconto_mensile()
                await self.casa.controlla_surplus()
                await self.impianto.campiona()
                if ora_passata("21:00", adesso) and not self.db.avviso_inviato(f"impianto_sera:{giorno}"):
                    self.db.segna_avviso(f"impianto_sera:{giorno}")
                    await self.impianto.controllo_serale()
                if ora_passata("05:05", adesso) and not self.db.avviso_inviato(f"impianto_notte:{giorno}"):
                    self.db.segna_avviso(f"impianto_notte:{giorno}")
                    await self.impianto.controllo_notte()
                if ora_passata(self.opt["ora_avvisi"], adesso) and not self.db.avviso_inviato(f"garanzie:{giorno}"):
                    self.db.segna_avviso(f"garanzie:{giorno}")
                    await self.beni.avvisi()
                if adesso.weekday() == 6 and ora_passata(self.opt["ora_menu_settimana"], adesso) and not self.db.avviso_inviato(f"menu:{giorno}"):
                    self.db.segna_avviso(f"menu:{giorno}")
                    await self.casa.notifica_menu()
                if str(self.opt.get("comuni_farmacie") or "").strip() and adesso.minute < 5:
                    try:
                        st = await self.ha.get_state("zone.home")
                        a = (st or {}).get("attributes") or {}
                        await self.salute.farmacie_di_turno((a["latitude"], a["longitude"]) if a.get("latitude") else None)
                    except Exception as e:
                        log.info("Farmacie di turno non aggiornate: %s", e)
                if ora_passata(self.opt["ora_ricette"], adesso) and not self.db.avviso_inviato(f"ricette:{giorno}"):
                    self.db.segna_avviso(f"ricette:{giorno}")
                    await self.notifica_ricette()
                self.db.pulizia()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Errore nel controllo periodico")
            await asyncio.sleep(300)

    # --- sensori per Home Assistant / Echo Show ------------------------
    def riepilogo(self):
        prodotti = self.db.prodotti()
        anticipo = int(self.opt["giorni_anticipo_esaurimento"])
        preavviso = int(self.opt["giorni_preavviso_scadenza"])
        sotto = [p for p in prodotti if p["sotto_scorta"]]
        esaur = [p for p in prodotti if not p["sotto_scorta"] and p["giorni_rimasti"] is not None
                 and p["giacenza"] > 0 and p["giorni_rimasti"] <= anticipo]
        scad = self.db.lotti_in_scadenza(date.today() + timedelta(days=preavviso))
        prom = [r for r in self.db.promemoria() if r["giorni"] <= 0]
        spesa_mese = self.conti.sp.riepilogo_mese(date.today().strftime("%Y-%m"))["totale"]
        return {"prodotti": prodotti, "sotto": sotto, "esaur": esaur, "scad": scad, "prom": prom, "spesa_mese": spesa_mese}

    async def pubblica_sensori(self):
        r = self.riepilogo()
        sensori = {
            "sensor.magazzino_sotto_scorta": (len(r["sotto"]), "Magazzino – sotto scorta", "mdi:package-variant-remove",
                                              [f"{p['nome']} ({fmt(p['giacenza'])} {p['unita']})" for p in r["sotto"]], "prodotti"),
            "sensor.magazzino_in_esaurimento": (len(r["esaur"]), "Magazzino – sta per finire", "mdi:timer-sand",
                                                [f"{p['nome']} (~{p['giorni_rimasti']} gg)" for p in r["esaur"]], "prodotti"),
            "sensor.magazzino_in_scadenza": (len(r["scad"]), "Magazzino – in scadenza", "mdi:calendar-alert",
                                             [f"{l['nome']}: {giorni_testo(l['scadenza'])}" for l in r["scad"]], "prodotti"),
            "sensor.magazzino_promemoria": (len(r["prom"]), "Magazzino – promemoria da fare", "mdi:bell-ring-outline",
                                            [f"{x['icona']} {x['nome']}" for x in r["prom"]], "promemoria"),
        }
        frasi = {
            "sensor.magazzino_sotto_scorta": ("Mancano: " + ", ".join(p["nome"] for p in r["sotto"] + r["esaur"]) + ".")
            if (r["sotto"] or r["esaur"]) else "Non manca niente, le scorte sono a posto.",
            "sensor.magazzino_in_scadenza": ("Stanno per scadere: " + ", ".join(f"{l['nome']}, {giorni_testo(l['scadenza'])}" for l in r["scad"]) + ".")
            if r["scad"] else "Niente in scadenza nei prossimi giorni.",
            "sensor.magazzino_promemoria": ("Da fare: " + ", ".join(x["nome"] for x in r["prom"]) + ".") if r["prom"] else "Nessun promemoria per oggi.",
            "sensor.magazzino_in_esaurimento": ("Stanno per finire: " + ", ".join(p["nome"] for p in r["esaur"]) + ".") if r["esaur"] else "",
        }
        for eid, (stato, nome, icona, elenco, unita) in sensori.items():
            await self.ha.set_state(eid, stato, {"friendly_name": nome, "icon": icona, "elenco": elenco,
                                                 "unit_of_measurement": unita, "frase": frasi.get(eid, "")})
        await self.ha.set_state("sensor.magazzino_spesa_mese", r["spesa_mese"], {
            "friendly_name": "Magazzino – spesa del mese", "icon": "mdi:cart-outline",
            "unit_of_measurement": "€", "device_class": "monetary"})
        dosi = [d for d in self.salute.terapie.oggi() if d["stato"] == "attesa"]
        await self.ha.set_state("sensor.magazzino_terapie_oggi", len(dosi), {
            "friendly_name": "Salute – dosi ancora da dare oggi", "icon": "mdi:pill", "unit_of_measurement": "dosi",
            "elenco": [f"{d['previsto'][11:16]} {'' if d['persona'] == 'Adulto' else d['persona'] + ': '}{d['farmaco']}" for d in dosi],
            "frase": ("Oggi: " + "; ".join(f"{d['farmaco']} alle {d['previsto'][11:16]}" for d in dosi) + ".") if dosi else "Nessuna terapia da dare oggi."})
        voci = self.casa.voci_scadenzario()
        await self.ha.set_state("sensor.magazzino_scadenze", len(voci), {
            "friendly_name": "Magazzino – bollette, rate e garanzie in scadenza", "icon": "mdi:calendar-clock", "unit_of_measurement": "scadenze",
            "voci": voci[:60]})
        frase = await self.casa.frase_giornata(r)
        farm = self.salute.ultima_di_turno
        await self.ha.set_state("sensor.casa_giornata", datetime.now().strftime("%H:%M"), {
            "friendly_name": "Casa – la giornata", "icon": "mdi:home-heart", "frase": frase,
            "farmacia_di_turno": f"{farm['nome']} ({farm['comune']}) {farm['telefono']}" if farm else None})
        try:
            prev = self.casa.previsione()
            if prev["totale_previsto"] is not None:
                await self.ha.set_state("sensor.conti_previsione_fine_mese", prev["totale_previsto"], {
                    "friendly_name": "Conti – saldo previsto a fine mese", "icon": "mdi:chart-timeline-variant",
                    "unit_of_measurement": "€", "device_class": "monetary",
                    "conti": {c["chi"]: c["previsto"] for c in prev["conti"]}, "fine_mese": prev["fine_mese"]})
        except Exception as e:
            log.info("Previsione non calcolata: %s", e)

    async def aggiorna_sensori_loop(self):
        await asyncio.sleep(10)
        while True:
            try:
                await self.pubblica_sensori()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("Sensori non aggiornati: %s", e)
            self._sensori_sporchi.clear()
            try:
                await asyncio.wait_for(self._sensori_sporchi.wait(), timeout=300)
                await asyncio.sleep(3)
            except asyncio.TimeoutError:
                pass

    # --- ricette anti-spreco (ai_task di Home Assistant) ---------------
    def ingredienti(self):
        preavviso = max(int(self.opt["giorni_preavviso_scadenza"]), 3)
        scad = self.db.lotti_in_scadenza(date.today() + timedelta(days=preavviso), solo_deperibili=True)
        nomi_scad = list(dict.fromkeys(l["nome"] for l in scad))
        cibo = [p for p in self.db.prodotti() if p["giacenza"] > 0 and p["magazzino"] in ("Frigo", "Congelatore", "Dispensa")]
        altri = [p["nome"] for p in cibo if p["nome"] not in nomi_scad][:60]
        return scad, nomi_scad, altri

    async def genera_ricette(self, forza=False):
        scad, nomi_scad, altri = self.ingredienti()
        firma = hashlib.sha1(json.dumps([date.today().isoformat(), nomi_scad, altri]).encode()).hexdigest()
        cache = self.db.kv_get("ricette")
        if cache and not forza:
            dati = json.loads(cache["valore"])
            if dati.get("firma") == firma:
                return dati
        if not nomi_scad and not altri:
            raise ApiError(400, "Non ci sono prodotti in Frigo, Congelatore o Dispensa: carica qualcosa prima.")
        async with self._lock_ricette:
            dettagli = "; ".join(f"{l['nome']} ({giorni_testo(l['scadenza'])})" for l in scad) or "nessuno"
            istruzioni = (
                "Sei un cuoco di casa italiano attento agli sprechi. Proponi 3 ricette semplici e buone per "
                f"{self.opt['persone']} persone.\n"
                f"Ingredienti da usare PER PRIMI perché stanno per scadere: {dettagli}.\n"
                f"Altri ingredienti disponibili in casa: {', '.join(altri) or 'pochi'}.\n"
                "Puoi aggiungere ingredienti base da dispensa (olio, sale, pepe, aglio, cipolla, spezie, farina, uova).\n"
                f"Attrezzatura disponibile: {self.opt['attrezzature']}. Usala quando ha senso, ma senza forzare.\n"
                "Rispondi SOLO con JSON valido, senza testo prima o dopo, con questa forma:\n"
                '{"ricette":[{"titolo":"...","descrizione":"una frase invitante","tempo_minuti":30,'
                '"difficolta":"facile|media","usa":["ingredienti in scadenza usati"],'
                '"ingredienti":["quantità e ingrediente"],"passi":["passo 1","passo 2"],"consiglio":"..."}]}\n'
                "Scrivi in italiano. Massimo 7 passi per ricetta."
            )
            payload = {"task_name": "Ricette anti-spreco Magazzino Casa", "instructions": istruzioni}
            if self.opt.get("ai_task_entity"):
                payload["entity_id"] = self.opt["ai_task_entity"]
            if not self.ha.enabled:
                raise ApiError(503, "Le ricette funzionano solo dentro Home Assistant.")
            try:
                res = await self.ha.call_service("ai_task", "generate_data", payload, return_response=True)
            except Exception as e:
                msg = str(e)
                if "ai_task" in msg and ("not found" in msg.lower() or "400" in msg):
                    raise ApiError(503, "Configura Google Gemini in Home Assistant (Impostazioni → Dispositivi e servizi) per avere le ricette.")
                raise ApiError(502, f"L'assistente non ha risposto: {msg[:200]}")
            grezzo = ((res or {}).get("service_response") or {}).get("data")
            try:
                ricette = estrai_json(grezzo).get("ricette") or []
            except Exception:
                log.warning("Risposta ricette non leggibile: %s", str(grezzo)[:500])
                raise ApiError(502, "L'assistente ha risposto in un formato inatteso: riprova.")
            dati = {"firma": firma, "data": datetime.now().isoformat(timespec="minutes"),
                    "in_scadenza": nomi_scad, "ricette": ricette[:4]}
            self.db.kv_set("ricette", json.dumps(dati, ensure_ascii=False))
            return dati

    async def notifica_ricette(self):
        _, nomi_scad, _ = self.ingredienti()
        if not nomi_scad:
            return
        try:
            dati = await self.genera_ricette()
        except ApiError as e:
            log.warning("Ricette del giorno non generate: %s", e.messaggio)
            return
        titoli = [r.get("titolo", "") for r in dati["ricette"] if r.get("titolo")]
        if not titoli:
            return
        await self.notifica(
            "🍳 Idee per cena anti-spreco",
            f"Da usare: {', '.join(nomi_scad[:4])}.\n" + "\n".join(f"• {t}" for t in titoli[:3]),
            tag="mag_ricette", gruppo="ricette")

    # --- Keepa (mail lette dall'integrazione IMAP) ---------------------
    async def on_imap(self, data):
        mittente = (data.get("sender") or "").lower()
        if self.opt["keepa_mittente"].lower() not in mittente:
            chiave = f"bolletta:{data.get('entry_id')}:{data.get('uid')}"
            if self.db.avviso_inviato(chiave):
                return
            oggetto = data.get("subject") or ""
            if self.conti.bolletta_inoltrata(mittente, oggetto):
                self.db.segna_avviso(chiave)
                testo = f"{oggetto} {(data.get('text') or '')[:3000]}"
                fornitore = self.conti.e_bolletta(testo, "") or "bolletta"
                chi = str(self.opt.get("chi_bollette_inoltrate") or "").strip() or None
                await self.conti.on_bolletta(fornitore, data, chi)
                return
            fornitore = self.conti.e_bolletta(mittente, oggetto)
            if fornitore:
                self.db.segna_avviso(chiave)
                await self.conti.on_bolletta(fornitore, data)
            return
        chiave = f"keepa:{data.get('entry_id')}:{data.get('uid')}"
        if self.db.avviso_inviato(chiave):
            return
        self.db.segna_avviso(chiave)
        oggetto = data.get("subject") or "Offerta Keepa"
        testo = f"{oggetto}\n{data.get('text') or ''}"
        asins = list(dict.fromkeys(m.upper() for m in ASIN_RE.findall(testo)))
        prezzo = estrai_prezzo(oggetto) or estrai_prezzo(testo)
        prezzo_txt = f"€ {fmt(prezzo)}" if prezzo else "prezzo in calo"
        if not asins:
            self.db.registra_offerta(None, None, oggetto, prezzo, None)
            await self.notifica("💶 Offerta Keepa", f"{oggetto} – {prezzo_txt}", gruppo="offerte")
            return
        abbinati = [a for a in asins if self.db.prodotto_da_asin(a)]
        for asin in abbinati or asins[:1]:
            p = self.db.prodotto_da_asin(asin)
            link = (self.link_amazon(p) if p else None) or f"https://www.{self.opt['dominio_amazon']}/dp/{asin}"
            self.db.registra_offerta(p["id"] if p else None, asin, p["nome"] if p else oggetto, prezzo, link)
            azioni = [{"action": "URI", "title": "Compra su Amazon", "uri": link},
                      {"action": "URI", "title": "Vedi su Keepa", "uri": self.link_keepa(asin)}]
            if p:
                minimo_prima = p["prezzo_minimo"]
                if prezzo:
                    self.db.aggiungi_prezzo(p["id"], prezzo, "keepa", oggetto[:120])
                messaggio = f"{p['nome']} a {prezzo_txt}. In casa: {fmt(p['giacenza'])} {p['unita']}"
                if p["giorni_rimasti"] is not None:
                    messaggio += f" (~{p['giorni_rimasti']} giorni)"
                if prezzo and minimo_prima and prezzo <= minimo_prima:
                    messaggio += ". 🏆 Minimo storico"
                elif p["sotto_scorta"]:
                    messaggio += ". Scorta bassa: buon momento per comprare"
                await self.notifica(f"💶 In offerta: {p['nome']}", messaggio + ".", tag=f"mag_k_{asin}",
                                    azioni=azioni, gruppo="offerte")
                self.cambiato()
            else:
                await self.notifica("💶 Offerta Keepa", f"{oggetto} – {prezzo_txt} (non è nel magazzino).",
                                    tag=f"mag_k_{asin}", azioni=azioni, gruppo="offerte")

    # --- Open Food / Beauty / Pet / Products Facts ---------------------
    async def cerca_barcode_online(self, code):
        fonti = [
            ("https://world.openfoodfacts.org", "Dispensa"),
            ("https://world.openpetfoodfacts.org", "Gatti"),
            ("https://world.openbeautyfacts.org", "Bagno"),
            ("https://world.openproductsfacts.org", "Casa"),
        ]
        campi = "product_name,product_name_it,generic_name_it,brands,image_front_small_url,image_front_url,quantity,categories_tags"
        for base, magazzino in fonti:
            try:
                async with self.http.get(f"{base}/api/v2/product/{code}.json", params={"fields": campi}) as r:
                    if r.status != 200:
                        continue
                    j = await r.json(content_type=None)
            except Exception as e:
                log.info("Ricerca %s su %s fallita: %s", code, base, e)
                continue
            prod = j.get("product") or {}
            if j.get("status") != 1 or not prod:
                continue
            nome = prod.get("product_name_it") or prod.get("product_name") or prod.get("generic_name_it")
            if not nome:
                continue
            if prod.get("quantity"):
                nome = f"{nome} {prod['quantity']}".strip()
            cat = " ".join(prod.get("categories_tags") or [])
            if magazzino == "Dispensa":
                if re.search(r"frozen|surgel", cat):
                    magazzino = "Congelatore"
                elif re.search(r"dairies|milks|yogurts|cheeses|fresh|meats|fishes|eggs", cat):
                    magazzino = "Frigo"
            mag = next((m for m in self.db.magazzini() if m["nome"] == magazzino), None)
            return {
                "nome": nome.strip(),
                "marca": (prod.get("brands") or "").split(",")[0].strip() or None,
                "magazzino_id": mag["id"] if mag else None,
                "foto": prod.get("image_front_small_url") or prod.get("image_front_url"),
                "fonte": base.split("//")[1],
            }
        return None


# --- validazione ----------------------------------------------------------
def pulisci_prodotto(dati, db: Store, parziale=False):
    out = {}
    if "nome" in dati or not parziale:
        nome = (dati.get("nome") or "").strip()
        if not nome:
            raise ApiError(400, "Il nome è obbligatorio")
        out["nome"] = nome[:120]
    for campo in ("marca", "nome_lista", "note", "foto"):
        if campo in dati:
            out[campo] = (dati.get(campo) or "").strip() or None
    if "unita" in dati or not parziale:
        out["unita"] = (dati.get("unita") or "pz").strip()[:20]
    if "magazzino_id" in dati:
        mid = dati.get("magazzino_id")
        if mid in (None, ""):
            out["magazzino_id"] = None
        else:
            if not db.magazzino(int(mid)):
                raise ApiError(400, "Magazzino non valido")
            out["magazzino_id"] = int(mid)
    if "scorta_min" in dati or not parziale:
        out["scorta_min"] = numero(dati.get("scorta_min"), "scorta minima", 0, 0)
    if "prezzo_target" in dati:
        out["prezzo_target"] = numero(dati.get("prezzo_target"), "prezzo target", None, 0)
    if "barcode" in dati:
        bc = re.sub(r"\s+", "", dati.get("barcode") or "")
        out["barcode"] = (bc[1:] if re.fullmatch(r"[Aa]\d{9}", bc) else bc) or None
    if "link_amazon" in dati:
        link = (dati.get("link_amazon") or "").strip() or None
        if link and not link.startswith("http"):
            raise ApiError(400, "Il link Amazon deve iniziare con http")
        out["link_amazon"] = link
    if "asin" in dati or "link_amazon" in out:
        asin = estrai_asin(dati.get("asin")) or estrai_asin(out.get("link_amazon"))
        if dati.get("asin") and not asin:
            raise ApiError(400, "Codice ASIN non valido (10 caratteri, es. B0XXXXXXXX)")
        out["asin"] = asin
    return out


def pulisci_promemoria(dati, db: Store):
    nome = (dati.get("nome") or "").strip()
    if not nome:
        raise ApiError(400, "Scrivi il nome del promemoria")
    ogni = int(numero(dati.get("ogni_giorni"), "ogni quanti giorni", None, 1) or 0)
    if not ogni:
        raise ApiError(400, "Indica ogni quanti giorni")
    out = {"nome": nome[:80], "icona": (dati.get("icona") or "🔔").strip()[:8], "ogni_giorni": ogni,
           "note": (dati.get("note") or "").strip() or None,
           "quantita_prodotto": numero(dati.get("quantita_prodotto"), "quantità", 1, 0)}
    out["prossimo"] = data_iso(dati.get("prossimo"), "prossima volta") or (date.today() + timedelta(days=ogni)).isoformat()
    pid = dati.get("prodotto_id")
    out["prodotto_id"] = int(pid) if pid not in (None, "") and db.prodotto(int(pid)) else None
    mid = dati.get("magazzino_id")
    out["magazzino_id"] = int(mid) if mid not in (None, "") and db.magazzino(int(mid)) else None
    return out


# --- applicazione web -----------------------------------------------------
def crea_app():
    mag = Magazzino()
    db = mag.db

    @web.middleware
    async def sicurezza(request, handler):
        if mag.ha.enabled and request.remote not in (INGRESS_IP, "127.0.0.1"):
            return web.Response(status=403, text="Accesso consentito solo da Home Assistant")
        try:
            risposta = await handler(request)
            if request.method != "GET":
                mag.cambiato()
            return risposta
        except ApiError as e:
            return web.json_response({"errore": e.messaggio}, status=e.status)
        except web.HTTPException:
            raise
        except Exception as e:
            log.exception("Errore su %s %s", request.method, request.path)
            return web.json_response({"errore": f"Errore interno: {e}"}, status=500)

    def prodotto_o_404(request):
        p = db.prodotto(int(request.match_info["id"]))
        if not p:
            raise ApiError(404, "Prodotto non trovato")
        return p

    async def corpo(request):
        try:
            return await request.json()
        except Exception:
            return {}

    async def index(request):
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8").replace("__VERSIONE__", VERSION)
        return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-cache"})

    async def foto(request):
        nome = request.match_info["nome"]
        f = FOTO_DIR / nome
        if not re.fullmatch(r"[a-f0-9]{32}\.jpg", nome) or not f.exists():
            raise web.HTTPNotFound()
        return web.FileResponse(f, headers={"Cache-Control": "max-age=31536000"})

    # --- stato e home ---
    async def stato(request):
        return web.json_response({
            "versione": VERSION, "ha": mag.ha.enabled, "connesso": mag.ha.connesso,
            "lista_spesa": mag.opt["shopping_list_entity"], "notifiche": mag.opt["notify_service"],
            "giorni_preavviso": int(mag.opt["giorni_preavviso_scadenza"]),
            "giorni_anticipo": int(mag.opt["giorni_anticipo_esaurimento"]),
            "ora_avvisi": mag.opt["ora_avvisi"], "ora_ricette": mag.opt["ora_ricette"],
            "dominio_amazon": mag.opt["dominio_amazon"],
            "keepa_dominio": KEEPA_DOMINI.get(mag.opt["dominio_amazon"], 8),
            "chi_paga": mag.conti.persone,
            "magazzini": db.magazzini(),
        })

    async def home(request):
        r = mag.riepilogo()
        preavviso = int(mag.opt["giorni_preavviso_scadenza"])
        tessere = []
        for m in db.magazzini():
            ps = [p for p in r["prodotti"] if p["magazzino_id"] == m["id"]]
            tessere.append({**m, "prodotti": len(ps), "pezzi": arrotonda(sum(p["giacenza"] for p in ps)),
                            "sotto": sum(1 for p in ps if p["sotto_scorta"]),
                            "scadenze": sum(1 for p in ps if p["prossima_scadenza"] and
                                            (date.fromisoformat(p["prossima_scadenza"]) - date.today()).days <= preavviso)})
        cache = db.kv_get("ricette")
        ricette = json.loads(cache["valore"]) if cache else None
        if ricette and not ricette.get("data", "").startswith(date.today().isoformat()):
            ricette = None
        offerte = [o for o in db.offerte_recenti(7) if o["prodotto_id"]][:5]
        return web.json_response({
            "magazzini": tessere,
            "sotto": r["sotto"], "esaur": r["esaur"],
            "scad": [{**l, "quantita": arrotonda(l["quantita"]), "testo": giorni_testo(l["scadenza"])} for l in r["scad"]],
            "promemoria": r["prom"], "prossimi_promemoria": [x for x in db.promemoria() if 0 < x["giorni"] <= 7],
            "offerte": offerte, "spesa_mese": r["spesa_mese"],
            "buoni_prezzi": [p for p in r["prodotti"] if p["buon_prezzo"]][:5],
            "ricette": ricette, "totale_prodotti": len(r["prodotti"]), "farmaci_scaduti": sum(1 for f in mag.salute.farmaci() if f["scaduto"] and f["giacenza"] > 0),
            "dosi_oggi": [d for d in mag.salute.terapie.oggi() if d["stato"] == "attesa"][:3],
            "garanzie_in_scadenza": sum(1 for g in mag.beni.garanzie() if not g["archiviata"] and 0 <= g["giorni"] <= 60),
            "menu_oggi": next((c for c in (mag.casa.menu() or {}).get("cene", []) if c.get("data") == date.today().isoformat()), None),
        })

    # --- magazzini ---
    async def salva_magazzino(request):
        mid = int(request.match_info.get("id", 0)) or None
        dati = await corpo(request)
        out = {}
        if "nome" in dati or not mid:
            nome = (dati.get("nome") or "").strip()
            if not nome:
                raise ApiError(400, "Scrivi il nome del magazzino")
            altro = db.one("SELECT id FROM magazzini WHERE nome = ? COLLATE NOCASE", (nome,))
            if altro and altro["id"] != mid:
                raise ApiError(409, "Esiste già un magazzino con questo nome")
            out["nome"] = nome[:40]
        if "icona" in dati:
            out["icona"] = (dati.get("icona") or "📦").strip()[:8]
        if "colore" in dati:
            if not COLORE_RE.match(dati.get("colore") or ""):
                raise ApiError(400, "Colore non valido")
            out["colore"] = dati["colore"]
        if "deperibile" in dati:
            out["deperibile"] = 1 if dati.get("deperibile") else 0
        db.salva_magazzino(mid, out)
        return web.json_response(db.magazzini())

    async def elimina_magazzino(request):
        db.elimina_magazzino(int(request.match_info["id"]))
        return web.json_response(db.magazzini())

    async def riordina_magazzini(request):
        db.riordina_magazzini([int(i) for i in (await corpo(request)).get("ids", [])])
        return web.json_response(db.magazzini())

    # --- prodotti ---
    async def lista_prodotti(request):
        mid = request.query.get("magazzino")
        return web.json_response(db.prodotti(magazzino_id=int(mid) if mid else None))

    async def crea_prodotto(request):
        dati = await corpo(request)
        pulito = pulisci_prodotto(dati, db)
        if pulito.get("barcode"):
            esiste = db.prodotto_da_barcode(pulito["barcode"])
            if esiste:
                raise ApiError(409, f"Questo codice a barre è già di «{esiste['nome']}»")
        pid = db.crea_prodotto(pulito)
        if isinstance(dati.get("farmaco"), dict) and dati["farmaco"].get("aic"):
            mag.salute.salva_farmaco(pid, dati["farmaco"])
            asyncio.create_task(scarica_in_fondo(pid))
        q = numero(dati.get("quantita_iniziale"), "quantità", 0, 0)
        if q:
            db.carica(pid, q, data_iso(dati.get("scadenza")), "inventario", numero(dati.get("prezzo"), "prezzo", None, 0))
        await mag.controlla_scorte([pid])
        return web.json_response(db.dettaglio(pid), status=201)

    async def leggi_prodotto(request):
        return web.json_response(db.dettaglio(prodotto_o_404(request)["id"]))

    async def modifica_prodotto(request):
        p = prodotto_o_404(request)
        pulito = pulisci_prodotto(await corpo(request), db, parziale=True)
        if pulito.get("barcode"):
            esiste = db.prodotto_da_barcode(pulito["barcode"])
            if esiste and esiste["id"] != p["id"]:
                raise ApiError(409, f"Questo codice a barre è già di «{esiste['nome']}»")
        db.aggiorna_prodotto(p["id"], pulito)
        await mag.controlla_scorte([p["id"]])
        return web.json_response(db.dettaglio(p["id"]))

    async def elimina_prodotto(request):
        db.archivia_prodotto(prodotto_o_404(request)["id"])
        return web.json_response({"ok": True})

    async def movimento(request):
        p = prodotto_o_404(request)
        dati = await corpo(request)
        tipo = dati.get("tipo")
        if tipo == "imposta":
            db.imposta(p["id"], numero(dati.get("quantita"), "quantità", 0, 0), data_iso(dati.get("scadenza")))
        else:
            q = numero(dati.get("quantita"), "quantità", None, 0)
            if not q:
                raise ApiError(400, "Indica una quantità maggiore di zero")
            origine = dati.get("origine") if dati.get("origine") in ("manuale", "scanner", "spesa") else "manuale"
            if tipo == "carico":
                db.carica(p["id"], q, data_iso(dati.get("scadenza")), origine,
                          numero(dati.get("prezzo"), "prezzo", None, 0))
            elif tipo == "scarico":
                if db.scarica(p["id"], q, origine) <= 0:
                    raise ApiError(400, "Non c'è niente da scaricare")
            else:
                raise ApiError(400, "Tipo di movimento non valido")
        await mag.controlla_scorte([p["id"]])
        return web.json_response(db.dettaglio(p["id"]))

    async def prezzo(request):
        p = prodotto_o_404(request)
        dati = await corpo(request)
        valore = numero(dati.get("prezzo"), "prezzo", None, 0)
        if not valore:
            raise ApiError(400, "Indica il prezzo")
        db.aggiungi_prezzo(p["id"], round(valore, 2), "manuale", (dati.get("nota") or "").strip()[:120] or None)
        return web.json_response(db.dettaglio(p["id"]))

    async def prodotto_in_spesa(request):
        p = prodotto_o_404(request)
        return web.json_response({"aggiunto": await mag.aggiungi_spesa(p.get("nome_lista") or p["nome"])})

    async def carica_foto(request):
        p = prodotto_o_404(request)
        m = re.match(r"data:image/jpeg;base64,(.+)", (await corpo(request)).get("dati") or "", re.S)
        if not m:
            raise ApiError(400, "Foto non valida")
        contenuto = base64.b64decode(m.group(1))
        if len(contenuto) > 2_000_000:
            raise ApiError(400, "Foto troppo grande")
        nome = f"{uuid.uuid4().hex}.jpg"
        (FOTO_DIR / nome).write_bytes(contenuto)
        vecchia = p.get("foto") or ""
        if vecchia.startswith("foto/"):
            (FOTO_DIR / vecchia[5:]).unlink(missing_ok=True)
        db.aggiorna_prodotto(p["id"], {"foto": f"foto/{nome}"})
        return web.json_response(db.dettaglio(p["id"]))

    async def elimina_lotto(request):
        pid = db.elimina_lotto(int(request.match_info["id"]))
        if not pid:
            raise ApiError(404, "Confezione non trovata")
        await mag.controlla_scorte([pid])
        return web.json_response(db.dettaglio(pid))

    async def barcode(request):
        code = re.sub(r"\s+", "", request.match_info["code"])
        aic = re.fullmatch(r"A?(\d{9})", code, re.I)
        if aic:
            code = aic.group(1)
        p = db.prodotto_da_barcode(code)
        if not p and aic:
            info = None
            try:
                info = await mag.salute.cerca_aic(code)
            except Exception as e:
                log.info("AIFA non raggiungibile: %s", e)
            if info:
                farmaci = db.one("SELECT id FROM magazzini WHERE nome = 'Farmaci'")
                return web.json_response({"prodotto": None, "suggerimento": {
                    "nome": info["nome_breve"], "marca": "",
                    "fonte": "banca dati AIFA", "magazzino_id": farmaci["id"] if farmaci else None, "unita": "conf",
                    "farmaco": info}})
        if p:
            return web.json_response({"prodotto": db.dettaglio(p["id"])})
        sugg = await mag.cerca_barcode_online(code) if re.fullmatch(r"\d{8,14}", code) else None
        return web.json_response({"prodotto": None, "suggerimento": sugg})

    # --- promemoria ---
    async def lista_promemoria(request):
        return web.json_response(db.promemoria())

    async def salva_promemoria(request):
        rid = int(request.match_info.get("id", 0)) or None
        db.salva_promemoria(rid, pulisci_promemoria(await corpo(request), db))
        return web.json_response(db.promemoria())

    async def elimina_promemoria(request):
        db.elimina_promemoria(int(request.match_info["id"]))
        return web.json_response(db.promemoria())

    async def promemoria_azione(request):
        rid = int(request.match_info["id"])
        if not db.promemoria_uno(rid):
            raise ApiError(404, "Promemoria non trovato")
        esito = None
        if request.match_info["azione"] == "fatto":
            esito = db.promemoria_fatto(rid)
            if esito and esito["prodotto_id"]:
                await mag.controlla_scorte([esito["prodotto_id"]])
        else:
            db.rimanda_promemoria(rid, 1)
        await mag.ha.notify(mag.opt["notify_service"], "", "clear_notification", {"tag": f"mag_p_{rid}"})
        return web.json_response({"esito": esito, "promemoria": db.promemoria()})

    # --- statistiche ---
    async def statistiche(request):
        righe = db.spesa_mensile(12)
        mesi = sorted({r["mese"] for r in righe})
        return web.json_response({"righe": righe, "mesi": mesi, "magazzini": db.magazzini()})

    # --- ricette ---
    async def ricette(request):
        forza = request.query.get("nuove") == "1"
        return web.json_response(await mag.genera_ricette(forza))

    # --- lista spesa ---
    async def spesa(request):
        out = []
        for v in await mag.voci_spesa():
            p = mag.trova_prodotto(v.get("summary"))
            out.append({"uid": v.get("uid"), "testo": v.get("summary"), "stato": v.get("status"),
                        "prodotto_id": p["id"] if p else None,
                        "magazzino_icona": p["magazzino_icona"] if p else None})
        return web.json_response({"voci": out, "connesso": mag.ha.connesso, "lista": mag.opt["shopping_list_entity"]})

    async def spesa_aggiungi(request):
        return web.json_response({"aggiunto": await mag.aggiungi_spesa((await corpo(request)).get("testo"))})

    async def spesa_stato(request):
        uid = request.match_info["uid"]
        completa = request.match_info["azione"] == "completa"
        voce = next((v for v in await mag.voci_spesa() if v.get("uid") == uid), None)
        if completa:
            mag._sopprimi.add(uid)
        await mag.ha.call_service("todo", "update_item", {
            "entity_id": mag.opt["shopping_list_entity"], "item": uid,
            "status": "completed" if completa else "needs_action"})
        p = mag.trova_prodotto(voce.get("summary")) if (voce and completa) else None
        return web.json_response({"prodotto": db.dettaglio(p["id"]) if p else None})

    async def spesa_elimina(request):
        await mag.ha.call_service("todo", "remove_item", {"entity_id": mag.opt["shopping_list_entity"],
                                                          "item": request.match_info["uid"]})
        return web.json_response({"ok": True})

    async def spesa_pulisci(request):
        await mag.ha.call_service("todo", "remove_completed_items", {"entity_id": mag.opt["shopping_list_entity"]})
        return web.json_response({"ok": True})

    async def test_notifica(request):
        await mag.notifica("🌿 Magazzino Casa", "Le notifiche funzionano.", tag="mag_test")
        return web.json_response({"ok": True})


    # --- conti di casa ---
    sp = mag.conti.sp

    def pulisci_spesa(dati, parziale=False):
        out = {}
        if "importo" in dati or not parziale:
            v = numero(dati.get("importo"), "importo", None, 0)
            if not v:
                raise ApiError(400, "Indica l'importo")
            out["importo"] = round(v, 2)
        if "data" in dati or not parziale:
            out["data"] = data_iso(dati.get("data"), "data") or date.today().isoformat()
        if "descrizione" in dati or not parziale:
            out["descrizione"] = (dati.get("descrizione") or "").strip()[:200] or "Spesa"
        if "categoria_id" in dati:
            out["categoria_id"] = int(dati["categoria_id"]) if dati.get("categoria_id") not in (None, "") else None
        if "chi" in dati:
            out["chi"] = (dati.get("chi") or "").strip() or None
        for k in ("nota",):
            if k in dati:
                out[k] = (dati.get(k) or "").strip() or None
        for k in ("esclusa", "detraibile"):
            if k in dati:
                out[k] = 1 if dati.get(k) else 0
        return out

    async def spese_lista(request):
        q = request.query
        return web.json_response(sp.lista(q.get("mese"), int(q["categoria"]) if q.get("categoria") else None,
                                          q.get("da_controllare") == "1"))

    async def spese_crea(request):
        d = pulisci_spesa(await corpo(request))
        entrata = bool((await corpo(request)).get("entrata"))
        sid = sp.aggiungi(d["data"], d["importo"], d["descrizione"], d.get("categoria_id"), d.get("chi") or mag.conti.persone[0],
                          "manuale", nota=d.get("nota"), entrata=entrata)
        if d.get("detraibile"):
            sp.modifica(sid, {"detraibile": 1})
        await mag.conti.controlla_budget()
        return web.json_response({"id": sid}, status=201)

    async def spese_modifica(request):
        sid = int(request.match_info["id"])
        vecchia = db.one("SELECT * FROM spese WHERE id = ?", (sid,))
        if not vecchia:
            raise ApiError(404, "Spesa non trovata")
        d = pulisci_spesa(await corpo(request), parziale=True)
        sp.modifica(sid, d)
        applicate = 0
        if d.get("categoria_id") and d["categoria_id"] != vecchia["categoria_id"] and (await corpo(request)).get("impara", True):
            applicate = sp.impara(sid, d["categoria_id"])
        return web.json_response({"ok": True, "applicate": applicate})

    async def spese_elimina(request):
        sp.elimina(int(request.match_info["id"]))
        return web.json_response({"ok": True})

    async def spese_riepilogo(request):
        mese = request.query.get("mese") or date.today().strftime("%Y-%m")
        return web.json_response({**sp.riepilogo_mese(mese), "andamento": sp.andamento(12), "saldo": sp.saldo(),
                                  "persone": mag.conti.persone})

    async def spese_categorie(request):
        return web.json_response(sp.categorie())

    async def spese_salva_categoria(request):
        cid = int(request.match_info.get("id", 0)) or None
        dati = await corpo(request)
        out = {}
        if "nome" in dati or not cid:
            nome = (dati.get("nome") or "").strip()
            if not nome:
                raise ApiError(400, "Scrivi il nome della categoria")
            out["nome"] = nome[:40]
        if "icona" in dati:
            out["icona"] = (dati.get("icona") or "📎")[:8]
        if "colore" in dati and COLORE_RE.match(dati.get("colore") or ""):
            out["colore"] = dati["colore"]
        if "budget" in dati:
            out["budget"] = numero(dati.get("budget"), "budget", None, 0) or None
        for k in ("detraibile", "esclusa"):
            if k in dati:
                out[k] = 1 if dati.get(k) else 0
        sp.salva_categoria(cid, out)
        await mag.conti.controlla_budget()
        return web.json_response(sp.categorie())

    def _file_da_json(dati, tipi):
        m = re.match(r"data:([\w/+.-]+);base64,(.+)", dati.get("dati") or "", re.S)
        if not m or m.group(1) not in tipi:
            raise ApiError(400, "File non valido")
        contenuto = base64.b64decode(m.group(2))
        if len(contenuto) > 10_000_000:
            raise ApiError(400, "File troppo grande (massimo 10 MB)")
        return m.group(1), contenuto

    async def spese_importa(request):
        dati = await corpo(request)
        _, contenuto = _file_da_json(dati, ("application/pdf",))
        tmp = DATA_DIR / f"import_{uuid.uuid4().hex}.pdf"
        tmp.write_bytes(contenuto)
        try:
            est = await asyncio.to_thread(estratti.leggi, str(tmp))
        except ValueError as e:
            raise ApiError(422, str(e))
        finally:
            tmp.unlink(missing_ok=True)
        if est["tipo"] == "cassa_rurale" and estratti.controlla_saldi(est) is False:
            log.warning("Estratto: i saldi non tornano, controllare la lettura")
        esito = sp.importa(est, (dati.get("chi") or "").strip() or None)
        await mag.conti.controlla_budget()
        return web.json_response(esito)

    async def spese_scontrino(request):
        dati = await corpo(request)
        tipo, contenuto = _file_da_json(dati, ("image/jpeg", "application/pdf"))
        sid, righe = await mag.conti.leggi_scontrino(contenuto, "pdf" if tipo == "application/pdf" else "jpg",
                                                     (dati.get("chi") or "").strip() or mag.conti.persone[0])
        return web.json_response({**db.one(sp._SEL + " WHERE sp.id = ?", (sid,)), "righe": righe})

    async def scontrino_righe(request):
        sid = int(request.match_info["id"])
        r = db.kv_get(f"scontrino_righe:{sid}")
        return web.json_response({"righe": json.loads(r["valore"]) if r else [],
                                  "caricato": (db.kv_get(f"scontrino_caricato:{sid}") or {}).get("valore")})

    async def scontrino_carica(request):
        sid = int(request.match_info["id"])
        if db.kv_get(f"scontrino_caricato:{sid}"):
            raise ApiError(409, "Questo scontrino è già stato caricato in magazzino")
        dati = await corpo(request)
        righe = dati.get("righe")
        if not isinstance(righe, list) or not righe:
            raise ApiError(400, "Nessuna riga da caricare")
        esito = mag.casa.carica_righe(sid, righe)
        await mag.controlla_scorte()
        mag.cambiato()
        return web.json_response(esito)

    async def menu_settimana(request):
        return web.json_response({"menu": mag.casa.menu(), "da_comprare": mag.casa.da_comprare()})

    async def menu_genera(request):
        m = await mag.casa.genera_menu()
        return web.json_response({"menu": m, "da_comprare": mag.casa.da_comprare()})

    async def menu_spesa(request):
        voci = mag.casa.da_comprare()
        aggiunte = 0
        for v in voci:
            try:
                await mag.aggiungi_spesa(v)
                aggiunte += 1
            except Exception as e:
                log.warning("Voce %s non aggiunta: %s", v, e)
        return web.json_response({"aggiunte": aggiunte})

    async def previsione(request):
        return web.json_response(mag.casa.previsione())

    async def giornata(request):
        return web.json_response({"frase": await mag.casa.frase_giornata()})

    async def ricorrenti_lista(request):
        return web.json_response({"ricorrenti": sp.ricorrenti(), "suggeriti": sp.suggerisci_ricorrenti()})

    async def ricorrenti_salva(request):
        rid = int(request.match_info.get("id", 0)) or None
        dati = await corpo(request)
        nome = (dati.get("nome") or "").strip()
        if not nome:
            raise ApiError(400, "Scrivi il nome")
        out = {"nome": nome[:60], "importo": numero(dati.get("importo"), "importo", None, 0),
               "ogni_mesi": int(numero(dati.get("ogni_mesi"), "ogni quanti mesi", 1, 1)),
               "prossima": data_iso(dati.get("prossima"), "prossima data"),
               "categoria_id": int(dati["categoria_id"]) if dati.get("categoria_id") else None,
               "parole": (dati.get("parole") or "").strip() or None,
               "avviso_giorni": int(numero(dati.get("avviso_giorni"), "giorni di preavviso", 7, 0)),
               "nota": (dati.get("nota") or "").strip() or None}
        sp.salva_ricorrente(rid, out)
        return web.json_response({"ok": True})

    async def ricorrenti_elimina(request):
        sp.salva_ricorrente(int(request.match_info["id"]), {"attivo": 0})
        return web.json_response({"ok": True})

    async def spese_detraibili(request):
        anno = int(request.query.get("anno") or date.today().year)
        righe = sp.detraibili(anno)
        if request.query.get("formato") == "csv":
            import csv, io
            buf = io.StringIO()
            w = csv.writer(buf, delimiter=";")
            w.writerow(["Data", "Descrizione", "Categoria", "Chi", "Importo"])
            for r in righe:
                w.writerow([r["data"], r["descrizione"], r["categoria"], r["chi"] or "", f"{r['importo']:.2f}".replace(".", ",")])
            return web.Response(text=buf.getvalue(), content_type="text/csv",
                                headers={"Content-Disposition": f'attachment; filename="spese_detraibili_{anno}.csv"'})
        return web.json_response({"anno": anno, "righe": righe, "totale": round(sum(r["importo"] for r in righe), 2)})

    async def spese_energia(request):
        return web.json_response(await mag.conti.energia(request.query.get("mese") or date.today().strftime("%Y-%m")))

    async def spese_bollette(request):
        return web.json_response([dict(b, anno=mag.conti.confronto_anno(b["id"])) for b in sp.bollette()])

    async def bolletta_conferma(request):
        dati = await request.json() if request.can_read_body else {}
        if not await mag.conti.conferma_bolletta(int(request.match_info["id"]), dati.get("importo"), dati.get("scadenza")):
            raise ApiError(404, "Bolletta non trovata o già confermata")
        return web.json_response({"ok": True})

    async def bolletta_scarta(request):
        sp.scarta_bolletta(int(request.match_info["id"]))
        mag.cambiato()
        return web.json_response({"ok": True})

    # --- salute ---
    async def scarica_in_fondo(pid):
        try:
            await mag.salute.scarica_foglietto(pid)
        except Exception as e:
            log.warning("Foglietto del prodotto %s non scaricato: %s", pid, e)

    def bambino_pulito(dati):
        nome = (dati.get("nome") or "").strip()
        if not nome:
            raise ApiError(400, "Scrivi il nome")
        return {"nome": nome[:40], "nascita": data_iso(dati.get("nascita"), "data di nascita"),
                "peso": numero(dati.get("peso"), "peso", None, 0.5),
                "peso_data": date.today().isoformat() if dati.get("peso") not in (None, "") else None}

    async def salute_home(request):
        return web.json_response({"farmaci": mag.salute.farmaci(), "bambini": mag.salute.bambini(),
                                  "diario": mag.salute.diario(giorni=int(request.query.get("giorni") or 7))})

    async def salute_farmacie(request):
        casa = None
        st = await mag.ha.get_state("zone.home")
        if st and st.get("attributes", {}).get("latitude"):
            casa = (st["attributes"]["latitude"], st["attributes"]["longitude"])
        if not str(mag.opt.get("comuni_farmacie") or "").strip():
            return web.json_response({"farmacie": [], "configurato": False})
        return web.json_response({"farmacie": await mag.salute.farmacie_di_turno(casa), "configurato": True, "fonti": mag.salute.fonti,
                                  "aggiornato": datetime.now().isoformat(timespec="minutes")})

    async def salute_aifa(request):
        q = (request.query.get("q") or "").strip()
        if len(q) < 3:
            raise ApiError(400, "Scrivi almeno 3 lettere")
        try:
            return web.json_response([x for x in await mag.salute.aifa(q) if x["commercio"] and not x["revocato"]][:40])
        except Exception as e:
            raise ApiError(502, f"Banca dati AIFA non raggiungibile ({e})")

    async def salute_farmaco(request):
        p = prodotto_o_404(request)
        f = mag.salute.dettaglio(p["id"])
        return web.json_response({"prodotto_id": p["id"], "farmaco": f})

    async def salute_farmaco_collega(request):
        p = prodotto_o_404(request)
        info = await corpo(request)
        if not info.get("aic"):
            raise ApiError(400, "Scegli una confezione")
        mag.salute.salva_farmaco(p["id"], info)
        if not p.get("barcode"):
            db.aggiorna_prodotto(p["id"], {"barcode": info["aic"]})
        await scarica_in_fondo(p["id"])
        return web.json_response({"prodotto_id": p["id"], "farmaco": mag.salute.dettaglio(p["id"])})

    async def salute_foglietto_aggiorna(request):
        p = prodotto_o_404(request)
        try:
            await mag.salute.scarica_foglietto(p["id"])
        except ApiError:
            raise
        except Exception as e:
            raise ApiError(502, f"Foglietto non scaricato ({e})")
        return web.json_response({"prodotto_id": p["id"], "farmaco": mag.salute.dettaglio(p["id"])})

    async def salute_foglietto_pdf(request):
        nome = request.match_info["nome"]
        f = DATA_DIR / "foglietti" / nome
        if not re.fullmatch(r"fi_\d+_\d{6}\.pdf", nome) or not f.exists():
            raise web.HTTPNotFound()
        return web.FileResponse(f, headers={"Content-Type": "application/pdf", "Cache-Control": "max-age=86400"})

    async def salute_sintomo(request):
        dati = await corpo(request)
        persona = (dati.get("persona") or "").strip() or None
        return web.json_response(await mag.salute.consiglia(dati.get("sintomo"), persona,
                                                            numero(dati.get("temperatura"), "temperatura", None, 30)))

    async def salute_bambino(request):
        bid = int(request.match_info.get("id", 0)) or None
        out = bambino_pulito(await corpo(request))
        if bid:
            vecchio = db.one("SELECT * FROM bambini WHERE id = ?", (bid,))
            if not vecchio:
                raise ApiError(404, "Bambino non trovato")
            if out["peso"] == vecchio["peso"]:
                out["peso_data"] = vecchio["peso_data"]
            db.x("UPDATE bambini SET nome = ?, nascita = ?, peso = ?, peso_data = ? WHERE id = ?",
                 (out["nome"], out["nascita"], out["peso"], out["peso_data"], bid))
        else:
            db.x("INSERT INTO bambini(nome, nascita, peso, peso_data) VALUES (?,?,?,?)",
                 (out["nome"], out["nascita"], out["peso"], out["peso_data"]))
        return web.json_response(mag.salute.bambini())

    async def salute_bambino_elimina(request):
        db.x("DELETE FROM bambini WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response(mag.salute.bambini())

    async def salute_diario_aggiungi(request):
        dati = await corpo(request)
        persona = (dati.get("persona") or "").strip()
        tipo = dati.get("tipo")
        if not persona or tipo not in ("febbre", "farmaco", "nota"):
            raise ApiError(400, "Indica chi e cosa registrare")
        quando = dati.get("quando") or datetime.now().isoformat(timespec="minutes")
        try:
            quando = datetime.fromisoformat(str(quando)[:16]).isoformat(timespec="minutes")
        except ValueError:
            raise ApiError(400, "Ora non valida")
        temp = numero(dati.get("temperatura"), "temperatura", None, 30)
        if temp is not None and temp > 43:
            raise ApiError(400, "Temperatura non valida")
        pid, farmaco, principio = None, (dati.get("farmaco") or "").strip() or None, None
        if tipo == "farmaco":
            if dati.get("prodotto_id"):
                pid = int(dati["prodotto_id"])
                p = db.prodotto(pid)
                if not p:
                    raise ApiError(404, "Farmaco non trovato")
                farmaco = p["nome"]
                principio = (mag.salute.dettaglio(pid) or {}).get("principio_attivo")
            if not farmaco:
                raise ApiError(400, "Quale farmaco?")
        if tipo == "febbre" and temp is None:
            raise ApiError(400, "Scrivi la temperatura")
        db.x("INSERT INTO diario_salute(persona, quando, tipo, temperatura, prodotto_id, farmaco, principio_attivo, quantita, nota) "
             "VALUES (?,?,?,?,?,?,?,?,?)",
             (persona[:40], quando, tipo, temp, pid, farmaco, principio, (dati.get("quantita") or "").strip()[:40] or None,
              (dati.get("nota") or "").strip()[:300] or None))
        return web.json_response({"diario": mag.salute.diario(giorni=int(dati.get("giorni") or 7))})

    async def terapie_lista(request):
        return web.json_response({"terapie": mag.salute.terapie.elenco(request.query.get("tutte") == "1"),
                                  "oggi": mag.salute.terapie.oggi()})

    async def terapie_crea(request):
        tid = mag.salute.terapie.crea(await corpo(request))
        mag.cambiato()
        return web.json_response({"id": tid, "terapie": mag.salute.terapie.elenco()})

    async def terapie_interrompi(request):
        mag.salute.terapie.interrompi(int(request.match_info["id"]))
        mag.cambiato()
        return web.json_response({"terapie": mag.salute.terapie.elenco()})

    async def terapie_elimina(request):
        mag.salute.terapie.elimina(int(request.match_info["id"]))
        mag.cambiato()
        return web.json_response({"terapie": mag.salute.terapie.elenco()})

    async def dose_azione(request):
        did = int(request.match_info["id"])
        dati = await corpo(request)
        az = dati.get("azione")
        if az == "data":
            quando = None
            if dati.get("quando"):
                try:
                    quando = datetime.fromisoformat(str(dati["quando"])[:16]).isoformat(timespec="minutes")
                except ValueError:
                    raise ApiError(400, "Ora non valida")
            mag.salute.terapie.conferma(did, quando)
        elif az == "saltata":
            mag.salute.terapie.salta(did)
        else:
            raise ApiError(400, "Azione non valida")
        await mag.ha.notify(mag.opt["notify_service"], "", "clear_notification", {"tag": f"mag_t_{did}"})
        mag.cambiato()
        return web.json_response({"terapie": mag.salute.terapie.elenco()})

    # --- garanzie e patrimonio ---
    async def garanzie(request):
        return web.json_response(mag.beni.garanzie())

    async def salva_garanzia(request):
        gid = int(request.match_info.get("id", 0)) or None
        d = await corpo(request)
        gid = mag.beni.salva_garanzia(gid, d)
        for campo in ("scontrino", "manuale"):
            if d.get(f"{campo}_dati"):
                mag.beni.allega(gid, campo, d[f"{campo}_dati"])
        return web.json_response(mag.beni.garanzie())

    async def elimina_garanzia(request):
        mag.beni.elimina_garanzia(int(request.match_info["id"]))
        return web.json_response(mag.beni.garanzie())

    async def file_garanzia(request):
        f = mag.beni.file(request.match_info["nome"])
        if not f:
            raise web.HTTPNotFound()
        return web.FileResponse(f, headers={"Cache-Control": "private, max-age=86400"})

    async def patrimonio(request):
        return web.json_response(mag.beni.patrimonio())

    async def salva_debito(request):
        mag.beni.salva_debito(int(request.match_info.get("id", 0)) or None, await corpo(request))
        return web.json_response(mag.beni.patrimonio())

    async def elimina_debito(request):
        db.x("DELETE FROM debiti WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response(mag.beni.patrimonio())

    async def impianto(request):
        return web.json_response(await mag.impianto.riepilogo())

    async def salute_diario_elimina(request):
        db.x("DELETE FROM diario_salute WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response({"ok": True})

    app = web.Application(middlewares=[sicurezza], client_max_size=32 * 1024 * 1024)
    app["mag"] = mag
    app.on_startup.append(mag.avvia)
    app.on_cleanup.append(mag.ferma)
    r = app.router
    r.add_get("/", index)
    r.add_static("/static", STATIC_DIR, append_version=False)
    r.add_get("/foto/{nome}", foto)
    r.add_get("/api/stato", stato)
    r.add_get("/api/home", home)
    r.add_post("/api/magazzini", salva_magazzino)
    r.add_post("/api/magazzini/ordine", riordina_magazzini)
    r.add_put("/api/magazzini/{id:\\d+}", salva_magazzino)
    r.add_delete("/api/magazzini/{id:\\d+}", elimina_magazzino)
    r.add_get("/api/prodotti", lista_prodotti)
    r.add_post("/api/prodotti", crea_prodotto)
    r.add_get("/api/prodotti/{id:\\d+}", leggi_prodotto)
    r.add_put("/api/prodotti/{id:\\d+}", modifica_prodotto)
    r.add_delete("/api/prodotti/{id:\\d+}", elimina_prodotto)
    r.add_post("/api/prodotti/{id:\\d+}/movimento", movimento)
    r.add_post("/api/prodotti/{id:\\d+}/prezzo", prezzo)
    r.add_post("/api/prodotti/{id:\\d+}/spesa", prodotto_in_spesa)
    r.add_post("/api/prodotti/{id:\\d+}/foto", carica_foto)
    r.add_post("/api/lotti/{id:\\d+}/elimina", elimina_lotto)
    r.add_get("/api/barcode/{code}", barcode)
    r.add_get("/api/promemoria", lista_promemoria)
    r.add_post("/api/promemoria", salva_promemoria)
    r.add_put("/api/promemoria/{id:\\d+}", salva_promemoria)
    r.add_delete("/api/promemoria/{id:\\d+}", elimina_promemoria)
    r.add_post("/api/promemoria/{id:\\d+}/{azione:fatto|rimanda}", promemoria_azione)
    r.add_get("/api/statistiche", statistiche)
    r.add_get("/api/ricette", ricette)
    r.add_get("/api/spesa", spesa)
    r.add_post("/api/spesa", spesa_aggiungi)
    r.add_post("/api/spesa/pulisci", spesa_pulisci)
    r.add_post("/api/spesa/{uid}/{azione:completa|riapri}", spesa_stato)
    r.add_delete("/api/spesa/{uid}", spesa_elimina)
    r.add_post("/api/test-notifica", test_notifica)
    r.add_get("/api/spese", spese_lista)
    r.add_post("/api/spese", spese_crea)
    r.add_put("/api/spese/{id:\\d+}", spese_modifica)
    r.add_delete("/api/spese/{id:\\d+}", spese_elimina)
    r.add_get("/api/spese/riepilogo", spese_riepilogo)
    r.add_get("/api/spese/categorie", spese_categorie)
    r.add_post("/api/spese/categorie", spese_salva_categoria)
    r.add_put("/api/spese/categorie/{id:\\d+}", spese_salva_categoria)
    r.add_post("/api/spese/importa", spese_importa)
    r.add_post("/api/spese/scontrino", spese_scontrino)
    r.add_get("/api/spese/ricorrenti", ricorrenti_lista)
    r.add_post("/api/spese/ricorrenti", ricorrenti_salva)
    r.add_put("/api/spese/ricorrenti/{id:\\d+}", ricorrenti_salva)
    r.add_delete("/api/spese/ricorrenti/{id:\\d+}", ricorrenti_elimina)
    r.add_get("/api/spese/detraibili", spese_detraibili)
    r.add_get("/api/spese/energia", spese_energia)
    r.add_get("/api/spese/bollette", spese_bollette)
    r.add_post("/api/spese/bollette/{id}/conferma", bolletta_conferma)
    r.add_delete("/api/spese/bollette/{id}", bolletta_scarta)
    r.add_get("/api/salute", salute_home)
    r.add_get("/api/salute/farmacie", salute_farmacie)
    r.add_get("/api/salute/aifa", salute_aifa)
    r.add_get("/api/salute/farmaci/{id:\\d+}", salute_farmaco)
    r.add_post("/api/salute/farmaci/{id:\\d+}", salute_farmaco_collega)
    r.add_post("/api/salute/farmaci/{id:\\d+}/foglietto", salute_foglietto_aggiorna)
    r.add_get("/salute/foglietto/{nome}", salute_foglietto_pdf)
    r.add_post("/api/salute/sintomo", salute_sintomo)
    r.add_post("/api/salute/bambini", salute_bambino)
    r.add_put("/api/salute/bambini/{id:\\d+}", salute_bambino)
    r.add_delete("/api/salute/bambini/{id:\\d+}", salute_bambino_elimina)
    r.add_post("/api/salute/diario", salute_diario_aggiungi)
    r.add_delete("/api/salute/diario/{id:\\d+}", salute_diario_elimina)
    r.add_get("/api/salute/terapie", terapie_lista)
    r.add_get("/api/spese/scontrino/{id:\\d+}", scontrino_righe)
    r.add_post("/api/spese/scontrino/{id:\\d+}/carica", scontrino_carica)
    r.add_get("/api/menu", menu_settimana)
    r.add_post("/api/menu", menu_genera)
    r.add_post("/api/menu/spesa", menu_spesa)
    r.add_get("/api/spese/previsione", previsione)
    r.add_get("/api/giornata", giornata)
    r.add_get("/api/garanzie", garanzie)
    r.add_post("/api/garanzie", salva_garanzia)
    r.add_put("/api/garanzie/{id:\\d+}", salva_garanzia)
    r.add_delete("/api/garanzie/{id:\\d+}", elimina_garanzia)
    r.add_get("/garanzie/{nome}", file_garanzia)
    r.add_get("/api/patrimonio", patrimonio)
    r.add_post("/api/debiti", salva_debito)
    r.add_put("/api/debiti/{id:\\d+}", salva_debito)
    r.add_delete("/api/debiti/{id:\\d+}", elimina_debito)
    r.add_get("/api/impianto", impianto)
    r.add_post("/api/salute/terapie", terapie_crea)
    r.add_post("/api/salute/terapie/{id:\\d+}/interrompi", terapie_interrompi)
    r.add_delete("/api/salute/terapie/{id:\\d+}", terapie_elimina)
    r.add_post("/api/salute/dosi/{id:\\d+}", dose_azione)
    return app


if __name__ == "__main__":
    web.run_app(crea_app(), host="0.0.0.0", port=int(os.environ.get("PORT", 8099)), access_log=None)
