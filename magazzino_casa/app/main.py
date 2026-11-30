"""Magazzino Casa – add-on Home Assistant: scorte, scadenze, lista spesa Alexa, offerte Keepa."""
import asyncio
import base64
import json
import logging
import os
import re
import unicodedata
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

from db import CATEGORIE, Store, arrotonda
from ha import HAClient

VERSION = "1.0.0"
DATA_DIR = Path(os.environ.get("MAG_DATA", "/data"))
STATIC_DIR = Path(__file__).parent / "static"
FOTO_DIR = DATA_DIR / "foto"
INGRESS_IP = "172.30.32.2"
KEEPA_DOMINI = {"amazon.it": 8, "amazon.de": 3, "amazon.fr": 4, "amazon.es": 9, "amazon.co.uk": 2, "amazon.com": 1}

OPZIONI_DEFAULT = {
    "notify_service": "notify.mobile_app_oppo_find_x9",
    "shopping_list_entity": "todo.shopping_list",
    "giorni_preavviso_scadenza": 3,
    "ora_controllo_scadenze": "09:00",
    "keepa_mittente": "keepa.com",
    "dominio_amazon": "amazon.it",
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("magazzino")

ASIN_RE = re.compile(r"(?:/dp/|/gp/product/|/gp/aw/d/|[?&]asin=|product/\d{1,2}-)([A-Z0-9]{10})(?![A-Z0-9])", re.I)
PREZZO_RE = re.compile(r"€\s*(\d[\d.,]*)|(\d[\d.,]*)\s*€")


class ApiError(Exception):
    def __init__(self, status, messaggio):
        super().__init__(messaggio)
        self.status = status
        self.messaggio = messaggio


# --- funzioni di supporto -------------------------------------------------
def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def fmt(v):
    v = arrotonda(v or 0)
    return str(v).replace(".", ",")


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
    d = (date.fromisoformat(scadenza) - date.today()).days
    if d < 0:
        return f"scaduto il {date.fromisoformat(scadenza).strftime('%d/%m')}"
    if d == 0:
        return "scade oggi"
    if d == 1:
        return "scade domani"
    return f"scade tra {d} giorni ({date.fromisoformat(scadenza).strftime('%d/%m')})"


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

    @staticmethod
    def _leggi_opzioni():
        opt = dict(OPZIONI_DEFAULT)
        f = DATA_DIR / "options.json"
        if f.exists():
            try:
                opt.update({k: v for k, v in json.loads(f.read_text()).items() if v not in (None, "")})
            except Exception as e:
                log.error("options.json non leggibile: %s", e)
        return opt

    # --- ciclo di vita -------------------------------------------------
    async def avvia(self, app):
        self.ha.todo_entity = self.opt["shopping_list_entity"]
        self.ha.on_event("mobile_app_notification_action", self.on_azione_notifica)
        self.ha.on_event("imap_content", self.on_imap)
        self.ha.on_todo = self.on_todo
        await self.ha.start()
        self.http = ClientSession(
            headers={"User-Agent": f"MagazzinoCasa/{VERSION} (Home Assistant add-on)"},
            timeout=ClientTimeout(total=15),
        )
        info = await self.ha.supervisor_get("/addons/self/info")
        if info and info.get("slug"):
            self.panel_url = f"/hassio/ingress/{info['slug']}"
        self._task = asyncio.create_task(self.pianificatore())
        log.info("Magazzino Casa %s avviato. Opzioni: %s", VERSION, self.opt)

    async def ferma(self, app):
        if self._task:
            self._task.cancel()
        await self.ha.stop()
        if self.http:
            await self.http.close()

    # --- notifiche -----------------------------------------------------
    async def notifica(self, titolo, testo, tag=None, azioni=None, apri_app=True):
        data = {}
        if tag:
            data["tag"] = tag
        if azioni:
            data["actions"] = azioni
        if apri_app and self.panel_url:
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
            f"Quanti ne carico in magazzino ({p['unita']})? Ora ne hai {fmt(p['giacenza'])}. "
            "Per indicare la scadenza caricalo dall'app.",
            tag=f"mag_q_{did}",
            azioni=[
                {"action": f"MAGQ_{did}_1", "title": "1"},
                {"action": f"MAGQ_{did}_2", "title": "2"},
                {"action": "REPLY", "title": "Altro numero"},
            ],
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

    # --- scorte e scadenze ---------------------------------------------
    async def controlla_scorte(self, ids=None):
        for p in self.db.prodotti(ids):
            chiave = f"scorta:{p['id']}"
            if not p["sotto_scorta"]:
                self.db.cancella_avviso(chiave)
                continue
            if self.db.avviso_inviato(chiave):
                continue
            self.db.segna_avviso(chiave)
            if await self.in_lista(p):
                continue
            azioni = [{"action": f"MAGS_{p['id']}", "title": "Aggiungi alla spesa"}]
            link = self.link_amazon(p)
            if link:
                azioni.append({"action": "URI", "title": "Vedi su Amazon", "uri": link})
            await self.notifica(
                f"📦 Scorta bassa: {p['nome']}",
                f"Rimasti {fmt(p['giacenza'])} {p['unita']} (avviso a {fmt(p['scorta_min'])}). Lo aggiungo alla lista della spesa?",
                tag=f"mag_s_{p['id']}",
                azioni=azioni,
            )

    async def controlla_scadenze(self):
        entro = date.today() + timedelta(days=int(self.opt["giorni_preavviso_scadenza"]))
        nuovi = [l for l in self.db.lotti_in_scadenza(entro) if not self.db.avviso_inviato(f"scad:{l['id']}")]
        if not nuovi:
            return
        righe = [f"• {l['nome']} ({fmt(l['quantita'])} {l['unita']}{', ' + l['posizione'] if l['posizione'] else ''}): {giorni_testo(l['scadenza'])}"
                 for l in nuovi[:8]]
        if len(nuovi) > 8:
            righe.append(f"…e altri {len(nuovi) - 8}")
        await self.notifica("⏰ Prodotti in scadenza", "\n".join(righe), tag="mag_scadenze")
        for l in nuovi:
            self.db.segna_avviso(f"scad:{l['id']}")

    async def pianificatore(self):
        await asyncio.sleep(20)
        while True:
            try:
                await self.controlla_scorte()
                adesso = datetime.now()
                h, _, m = str(self.opt["ora_controllo_scadenze"]).partition(":")
                chiave = f"giro:{adesso.date().isoformat()}"
                if (adesso.hour, adesso.minute) >= (int(h), int(m or 0)) and not self.db.avviso_inviato(chiave):
                    self.db.segna_avviso(chiave)
                    await self.controlla_scadenze()
                self.db.pulizia()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Errore nel controllo periodico")
            await asyncio.sleep(300)

    # --- Keepa (mail lette dall'integrazione IMAP) ---------------------
    async def on_imap(self, data):
        mittente = (data.get("sender") or "").lower()
        if self.opt["keepa_mittente"].lower() not in mittente:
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
            await self.notifica("💶 Offerta Keepa", f"{oggetto} – {prezzo_txt}")
            return
        abbinati = [a for a in asins if self.db.prodotto_da_asin(a)]
        for asin in abbinati or asins[:1]:
            p = self.db.prodotto_da_asin(asin)
            link = (self.link_amazon(p) if p else None) or f"https://www.{self.opt['dominio_amazon']}/dp/{asin}"
            self.db.registra_offerta(p["id"] if p else None, asin, p["nome"] if p else oggetto, prezzo, link)
            azioni = [{"action": "URI", "title": "Compra su Amazon", "uri": link},
                      {"action": "URI", "title": "Vedi su Keepa", "uri": self.link_keepa(asin)}]
            if p:
                if prezzo:
                    self.db.aggiungi_prezzo(p["id"], prezzo, "keepa", oggetto[:120])
                messaggio = f"{p['nome']} a {prezzo_txt}. In magazzino: {fmt(p['giacenza'])} {p['unita']}"
                if p["sotto_scorta"]:
                    messaggio += " (scorta bassa: buon momento per comprare)"
                await self.notifica(f"💶 In offerta: {p['nome']}", messaggio + ".", tag=f"mag_k_{asin}", azioni=azioni)
            else:
                await self.notifica("💶 Offerta Keepa", f"{oggetto} – {prezzo_txt} (non è nel magazzino).",
                                    tag=f"mag_k_{asin}", azioni=azioni)

    # --- Open Food / Beauty / Products Facts ---------------------------
    async def cerca_barcode_online(self, code):
        fonti = [
            ("https://world.openfoodfacts.org", "Alimentari"),
            ("https://world.openbeautyfacts.org", "Persona"),
            ("https://world.openproductsfacts.org", "Casa"),
        ]
        campi = "product_name,product_name_it,generic_name_it,brands,image_front_small_url,image_front_url,quantity"
        for base, categoria in fonti:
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
            return {
                "nome": nome.strip(),
                "marca": (prod.get("brands") or "").split(",")[0].strip() or None,
                "categoria": categoria,
                "foto": prod.get("image_front_small_url") or prod.get("image_front_url"),
                "fonte": base.split("//")[1],
            }
        return None


# --- validazione prodotto -------------------------------------------------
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
    if "categoria" in dati or not parziale:
        cat = dati.get("categoria") or "Alimentari"
        if cat not in CATEGORIE:
            raise ApiError(400, "Categoria non valida")
        out["categoria"] = cat
    if "unita" in dati or not parziale:
        out["unita"] = (dati.get("unita") or "pz").strip()[:20]
    if "posizione_id" in dati:
        pid = dati.get("posizione_id")
        if pid in (None, ""):
            out["posizione_id"] = None
        else:
            if not db.one("SELECT id FROM posizioni WHERE id = ?", (int(pid),)):
                raise ApiError(400, "Posizione non valida")
            out["posizione_id"] = int(pid)
    if "scorta_min" in dati or not parziale:
        out["scorta_min"] = numero(dati.get("scorta_min"), "scorta minima", 0, 0)
    if "prezzo_target" in dati:
        out["prezzo_target"] = numero(dati.get("prezzo_target"), "prezzo target", None, 0)
    if "barcode" in dati:
        out["barcode"] = re.sub(r"\s+", "", dati.get("barcode") or "") or None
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


# --- applicazione web -----------------------------------------------------
def crea_app():
    mag = Magazzino()
    db = mag.db

    @web.middleware
    async def sicurezza(request, handler):
        if mag.ha.enabled and request.remote not in (INGRESS_IP, "127.0.0.1"):
            return web.Response(status=403, text="Accesso consentito solo da Home Assistant")
        try:
            return await handler(request)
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

    # pagine statiche
    async def index(request):
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8").replace("__VERSIONE__", VERSION)
        return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-cache"})

    async def foto(request):
        nome = request.match_info["nome"]
        f = FOTO_DIR / nome
        if not re.fullmatch(r"[a-f0-9]{32}\.jpg", nome) or not f.exists():
            raise web.HTTPNotFound()
        return web.FileResponse(f, headers={"Cache-Control": "max-age=31536000"})

    # stato
    async def stato(request):
        return web.json_response({
            "versione": VERSION,
            "ha": mag.ha.enabled,
            "connesso": mag.ha.connesso,
            "lista_spesa": mag.opt["shopping_list_entity"],
            "notifiche": mag.opt["notify_service"],
            "giorni_preavviso": mag.opt["giorni_preavviso_scadenza"],
            "dominio_amazon": mag.opt["dominio_amazon"],
            "keepa_dominio": KEEPA_DOMINI.get(mag.opt["dominio_amazon"], 8),
            "categorie": CATEGORIE,
            "posizioni": db.posizioni(),
        })

    # prodotti
    async def lista_prodotti(request):
        return web.json_response(db.prodotti())

    async def crea_prodotto(request):
        dati = await corpo(request)
        pulito = pulisci_prodotto(dati, db)
        if pulito.get("barcode"):
            esiste = db.prodotto_da_barcode(pulito["barcode"])
            if esiste:
                raise ApiError(409, f"Questo codice a barre è già di «{esiste['nome']}»")
        pid = db.crea_prodotto(pulito)
        q = numero(dati.get("quantita_iniziale"), "quantità", 0, 0)
        if q:
            db.carica(pid, q, data_iso(dati.get("scadenza")), "inventario")
        await mag.controlla_scorte([pid])
        return web.json_response(db.dettaglio(pid), status=201)

    async def leggi_prodotto(request):
        p = prodotto_o_404(request)
        return web.json_response(db.dettaglio(p["id"]))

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
        p = prodotto_o_404(request)
        db.archivia_prodotto(p["id"])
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
            origine = dati.get("origine") or "manuale"
            if tipo == "carico":
                db.carica(p["id"], q, data_iso(dati.get("scadenza")), origine)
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
        aggiunto = await mag.aggiungi_spesa(p.get("nome_lista") or p["nome"])
        return web.json_response({"aggiunto": aggiunto})

    async def carica_foto(request):
        p = prodotto_o_404(request)
        dati = await corpo(request)
        m = re.match(r"data:image/jpeg;base64,(.+)", dati.get("dati") or "", re.S)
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
            raise ApiError(404, "Lotto non trovato")
        await mag.controlla_scorte([pid])
        return web.json_response(db.dettaglio(pid))

    async def barcode(request):
        code = re.sub(r"\s+", "", request.match_info["code"])
        p = db.prodotto_da_barcode(code)
        if p:
            return web.json_response({"prodotto": db.dettaglio(p["id"])})
        suggerimento = await mag.cerca_barcode_online(code) if re.fullmatch(r"\d{8,14}", code) else None
        return web.json_response({"prodotto": None, "suggerimento": suggerimento})

    # posizioni
    async def crea_posizione(request):
        nome = ((await corpo(request)).get("nome") or "").strip()
        if not nome:
            raise ApiError(400, "Scrivi il nome della posizione")
        if db.one("SELECT id FROM posizioni WHERE nome = ? COLLATE NOCASE", (nome,)):
            raise ApiError(409, "Posizione già presente")
        db.aggiungi_posizione(nome[:40])
        return web.json_response(db.posizioni(), status=201)

    async def elimina_posizione(request):
        db.elimina_posizione(int(request.match_info["id"]))
        return web.json_response(db.posizioni())

    # avvisi
    async def avvisi(request):
        entro = date.today() + timedelta(days=max(int(mag.opt["giorni_preavviso_scadenza"]), 7))
        return web.json_response({
            "sotto_scorta": [p for p in db.prodotti() if p["sotto_scorta"]],
            "scadenze": [{**l, "quantita": arrotonda(l["quantita"]), "testo": giorni_testo(l["scadenza"])}
                         for l in db.lotti_in_scadenza(entro)],
            "offerte": db.offerte_recenti(),
        })

    # lista spesa
    async def spesa(request):
        voci = await mag.voci_spesa()
        out = []
        for v in voci:
            p = mag.trova_prodotto(v.get("summary"))
            out.append({"uid": v.get("uid"), "testo": v.get("summary"), "stato": v.get("status"),
                        "prodotto_id": p["id"] if p else None})
        return web.json_response({"voci": out, "connesso": mag.ha.connesso, "lista": mag.opt["shopping_list_entity"]})

    async def spesa_aggiungi(request):
        aggiunto = await mag.aggiungi_spesa((await corpo(request)).get("testo"))
        return web.json_response({"aggiunto": aggiunto})

    async def spesa_stato(request):
        uid = request.match_info["uid"]
        completa = request.match_info["azione"] == "completa"
        voce = next((v for v in await mag.voci_spesa() if v.get("uid") == uid), None)
        if completa:
            mag._sopprimi.add(uid)  # la quantità la chiede l'app, non serve la notifica
        await mag.ha.call_service("todo", "update_item", {
            "entity_id": mag.opt["shopping_list_entity"], "item": uid,
            "status": "completed" if completa else "needs_action",
        })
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
        await mag.notifica("🧪 Magazzino Casa", "Le notifiche funzionano.", tag="mag_test")
        return web.json_response({"ok": True})

    app = web.Application(middlewares=[sicurezza], client_max_size=4 * 1024 * 1024)
    app.on_startup.append(mag.avvia)
    app.on_cleanup.append(mag.ferma)
    r = app.router
    r.add_get("/", index)
    r.add_static("/static", STATIC_DIR, append_version=False)
    r.add_get("/foto/{nome}", foto)
    r.add_get("/api/stato", stato)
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
    r.add_post("/api/posizioni", crea_posizione)
    r.add_delete("/api/posizioni/{id:\\d+}", elimina_posizione)
    r.add_get("/api/avvisi", avvisi)
    r.add_get("/api/spesa", spesa)
    r.add_post("/api/spesa", spesa_aggiungi)
    r.add_post("/api/spesa/pulisci", spesa_pulisci)
    r.add_post("/api/spesa/{uid}/{azione:completa|riapri}", spesa_stato)
    r.add_delete("/api/spesa/{uid}", spesa_elimina)
    r.add_post("/api/test-notifica", test_notifica)
    return app


if __name__ == "__main__":
    web.run_app(crea_app(), host="0.0.0.0", port=int(os.environ.get("PORT", 8099)), access_log=None)
