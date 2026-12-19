"""Famiglia – app per Home Assistant: menu dell'asilo (anche con Alexa), babysitter, scadenze di famiglia."""
import asyncio
import base64
import json
import logging
import os
import re
import subprocess
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from aiohttp import web

from db import (COLORI_BABYSITTER, GIORNI, TIPI_APPUNTAMENTO, appuntamenti, MESI, Store, durata_testo, leggi_frase_turno, lista_parlata)
from errori import ApiError, estrai_json
from ha import HAClient
from vita import Vita

VERSION = "1.3.0"
DATA_DIR = Path(os.environ.get("FAM_DATA", "/data"))
STATIC_DIR = Path(__file__).parent / "static"
MEDIA_DIR = Path("/media/famiglia")
LIBRETTI_DIR = DATA_DIR / "libretti"
INGRESS_IP = "172.30.32.2"

OPZIONI_DEFAULT = {
    "notify_service": "notify.notify",
    "bambini": "",
    "chi_paga": "Io",
    "ora_avvisi": "08:30",
    "ora_sera": "19:30",
    "calendario": "",
    "ai_task_entity": "",
    "sensore_km": "",
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("famiglia")


def numero(v, campo, default=None, minimo=None):
    if v is None or v == "":
        return default
    try:
        n = float(str(v).replace(",", "."))
    except ValueError:
        raise ApiError(400, f"Il campo '{campo}' deve essere un numero")
    if minimo is not None and n < minimo:
        raise ApiError(400, f"Il campo '{campo}' non può essere minore di {minimo}")
    return n


def data_iso(v, campo="data"):
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ApiError(400, f"Data non valida in '{campo}'")


def ora_hhmm(v):
    if not v:
        return None
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", str(v).strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ApiError(400, "Orario non valido (es. 15:30)")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def euro(v):
    return f"€ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def ora_passata(hhmm, adesso):
    h, _, m = str(hhmm).partition(":")
    return (adesso.hour, adesso.minute) >= (int(h), int(m or 0))


class Famiglia:
    def __init__(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.opt = dict(OPZIONI_DEFAULT)
        f = DATA_DIR / "options.json"
        if f.exists():
            try:
                self.opt.update({k: v for k, v in json.loads(f.read_text()).items() if v is not None})
            except Exception as e:
                log.error("options.json non leggibile: %s", e)
        self.bambini = [b.strip() for b in str(self.opt.get("bambini") or "").split(",") if b.strip()]
        self.persone = [b.strip() for b in str(self.opt["chi_paga"]).split(",") if b.strip()]
        self.db = Store(str(DATA_DIR / "famiglia.db"))
        self.vita = Vita(self)
        self.ha = HAClient()
        self.panel_url = None
        self._task = None
        self._sporco = asyncio.Event()

    async def avvia(self, app):
        self.ha.on_event("mobile_app_notification_action", self.on_azione)
        await self.ha.start()
        info = await self.ha.supervisor_get("/addons/self/info")
        if info and info.get("slug"):
            self.panel_url = f"/hassio/ingress/{info['slug']}"
        self._task = [asyncio.create_task(self.pianificatore()), asyncio.create_task(self.sensori_loop())]
        log.info("Famiglia %s avviata. Opzioni: %s", VERSION, self.opt)

    async def ferma(self, app):
        for t in self._task or []:
            t.cancel()
        await self.ha.stop()

    def cambiato(self):
        self._sporco.set()

    async def notifica(self, titolo, testo, tag=None, azioni=None, gruppo="famiglia"):
        data = {"group": gruppo, "channel": "Famiglia"}
        if tag:
            data["tag"] = tag
        if azioni:
            data["actions"] = azioni
        if self.panel_url:
            data["clickAction"] = self.panel_url
        await self.ha.notify(self.opt["notify_service"], titolo, testo, data)

    # --- frasi per Alexa ---------------------------------------------------
    def frase_menu(self, d: date, quando: str):
        m = self.db.menu_del(d)
        chi = lista_parlata(self.bambini) or "i bambini"
        giorno = GIORNI[d.weekday()]
        if m["stato"] == "weekend":
            frase = f"{quando.capitalize()} è {giorno}: l'asilo è chiuso."
        elif m["stato"] == "chiuso":
            frase = f"{quando.capitalize()} l'asilo è chiuso: {m['motivo']}."
        elif m["stato"] == "manca":
            frase = f"Non ho ancora il menu dell'asilo per {quando}."
        else:
            frase = f"{quando.capitalize()} all'asilo {chi} mangiano {lista_parlata([p[0].lower() + p[1:] for p in m['piatti']])}."
            if m.get("merenda"):
                frase += f" Merenda: {m['merenda'][0].lower() + m['merenda'][1:]}."
        avvisi = self.db.avvisi_del(d)
        if avvisi:
            frase += " Ricordati: " + "; ".join(a["testo"] + (f" ({a['bambino']})" if a["bambino"] else "") for a in avvisi) + "."
        return m, frase

    async def pubblica_sensori(self):
        oggi = date.today()
        for eid, d, quando, nome in (("sensor.asilo_menu_oggi", oggi, "oggi", "Asilo – menu di oggi"),
                                     ("sensor.asilo_menu_domani", oggi + timedelta(days=1), "domani", "Asilo – menu di domani")):
            m, frase = self.frase_menu(d, quando)
            stato = (", ".join(m.get("piatti") or []) or {"weekend": "chiuso (weekend)", "chiuso": "chiuso", "manca": "menu mancante"}.get(m["stato"], ""))[:250]
            await self.ha.set_state(eid, stato, {"friendly_name": nome, "icon": "mdi:silverware-fork-knife", "frase": frase,
                                                 "piatti": m.get("piatti") or [], "merenda": m.get("merenda"), "data": d.isoformat(),
                                                 "avvisi": [a["testo"] for a in self.db.avvisi_del(d)]})
        bs = self.db.babysitter(True)
        da_pagare = round(sum(b["da_pagare"] for b in bs), 2)
        await self.ha.set_state("sensor.babysitter_da_pagare", da_pagare, {
            "friendly_name": "Babysitter – da pagare", "icon": "mdi:account-child", "unit_of_measurement": "€", "device_class": "monetary",
            "dettaglio": [f"{b['nome']}: {euro(b['da_pagare'])} ({durata_testo(b['minuti_da_pagare'])})" for b in bs if b["da_pagare"]]})
        sc = [s for s in self.db.scadenze() if s["giorni"] <= 30]
        vicini = [s for s in sc if s["giorni"] <= 3]
        app = [a for a in appuntamenti(self.db, anche_fatti=False) if 0 <= a["giorni"] <= 1]
        frase = []
        if app:
            frase.append("Pediatra: " + "; ".join(f"{a['bambino']}, {a['titolo']} {'oggi' if a['giorni'] == 0 else 'domani'}"
                                                   + (f" alle {a['ora']}" if a["ora"] else "") for a in app))
        att = self.vita.attivita_del(oggi)
        if att:
            frase.append("Oggi: " + "; ".join(self.vita.frase_attivita(a) for a in att))
        comp = [c for c in self.vita.compleanni() if c["giorni"] <= 1]
        if comp:
            frase.append("Compleanni: " + "; ".join(f"{c['nome']} {'oggi' if c['giorni'] == 0 else 'domani'}" for c in comp))
        if vicini:
            frase.append("Scadenze: " + "; ".join(f"{s['titolo']}{' di ' + s['persona'] if s['persona'] else ''} "
                                                  + ("oggi" if s["giorni"] == 0 else "domani" if s["giorni"] == 1 else
                                                     f"tra {s['giorni']} giorni" if s["giorni"] > 0 else "scaduta") for s in vicini))
        await self.ha.set_state("sensor.famiglia_scadenze", len(sc), {
            "friendly_name": "Famiglia – scadenze entro 30 giorni", "icon": "mdi:calendar-alert", "unit_of_measurement": "scadenze",
            "elenco": [f"{s['titolo']}{' – ' + s['persona'] if s['persona'] else ''}: {date.fromisoformat(s['data']).strftime('%d/%m')}" for s in sc],
            "frase": ". ".join(frase) + "." if frase else "Nessuna scadenza nei prossimi giorni."})
        prossimi = appuntamenti(self.db, anche_fatti=False)
        await self.ha.set_state("sensor.famiglia_pediatra", len([a for a in prossimi if a["giorni"] >= 0]), {
            "friendly_name": "Famiglia – appuntamenti pediatra", "icon": "mdi:stethoscope", "unit_of_measurement": "appuntamenti",
            "elenco": [f"{a['icona']} {a['bambino']}: {a['titolo']} {date.fromisoformat(a['data']).strftime('%d/%m')}{' ' + a['ora'] if a['ora'] else ''}"
                       for a in prossimi if a["giorni"] >= 0][:10]})
        await self.ha.set_state("sensor.famiglia_attivita_oggi", len(att), {
            "friendly_name": "Famiglia – attività di oggi", "icon": "mdi:human-child", "unit_of_measurement": "attività",
            "elenco": [self.vita.frase_attivita(a) for a in att]})
        settimana = {}
        for i in range(9):
            d = oggi + timedelta(days=i)
            m = self.db.menu_del(d)
            if m["stato"] == "aperto" and m.get("piatti"):
                settimana[d.isoformat()] = ", ".join(m["piatti"])
        await self.ha.set_state("sensor.asilo_menu_settimana", len(settimana), {
            "friendly_name": "Asilo – menu dei prossimi giorni", "icon": "mdi:calendar-week", "unit_of_measurement": "giorni",
            "giorni": settimana})

    async def scadenzario(self, giorni=90):
        """Tutto in una sola lista: scadenze, compleanni, visite dal pediatra, bollette, rate e garanzie."""
        oggi = date.today()
        voci = []
        for s in self.db.scadenze():
            voci.append({"data": s["data"], "titolo": s["titolo"] + (f" – {s['persona']}" if s["persona"] else ""), "tipo": "scadenza", "icona": "📌",
                         "importo": None, "nota": None, "id": s["id"]})
        for c in self.vita.compleanni():
            voci.append({"data": c["prossimo"], "titolo": f"Compleanno di {c['nome']}" + (f" ({c['anni']} anni)" if c.get("anni") else ""),
                         "tipo": "compleanno", "icona": "🎂", "importo": None, "nota": None})
        for a in appuntamenti(self.db, anche_fatti=False):
            voci.append({"data": a["data"], "titolo": f"{a['bambino']}: {a['titolo']}", "tipo": "pediatra", "icona": a["icona"],
                         "importo": None, "nota": a["ora"] or None})
        try:
            st = await self.ha.get_state("sensor.magazzino_scadenze")
            voci += list((st or {}).get("attributes", {}).get("voci") or [])
        except Exception as e:
            log.info("Scadenze del Magazzino non lette: %s", e)
        out = []
        for v in voci:
            try:
                g = (date.fromisoformat(v["data"]) - oggi).days
            except (ValueError, TypeError):
                continue
            if -7 <= g <= giorni:
                out.append({**v, "giorni": g})
        return sorted(out, key=lambda v: (v["data"], v["titolo"]))

    async def sensori_loop(self):
        await asyncio.sleep(8)
        while True:
            try:
                await self.pubblica_sensori()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("Sensori non aggiornati: %s", e)
            self._sporco.clear()
            try:
                await asyncio.wait_for(self._sporco.wait(), timeout=600)
                await asyncio.sleep(2)
            except asyncio.TimeoutError:
                pass

    # --- avvisi periodici -----------------------------------------------
    async def pianificatore(self):
        await asyncio.sleep(25)
        while True:
            try:
                adesso = datetime.now()
                g = adesso.date().isoformat()
                if ora_passata(self.opt["ora_avvisi"], adesso) and not self.db.avviso_inviato(f"mattina:{g}"):
                    self.db.segna_avviso(f"mattina:{g}")
                    await self.avvisi_scadenze()
                if ora_passata(self.opt["ora_sera"], adesso) and not self.db.avviso_inviato(f"sera:{g}"):
                    self.db.segna_avviso(f"sera:{g}")
                    await self.avvisi_sera()
                if adesso.hour == 0 and adesso.minute < 10:
                    self.cambiato()
                if ora_passata("03:30", adesso) and not self.db.avviso_inviato(f"copia_db:{g}"):
                    self.db.segna_avviso(f"copia_db:{g}")
                    try:
                        log.info("Copia del database: %s", self.db.copia_di_sicurezza("/share/backup_app_casa", "famiglia"))
                    except Exception as e:
                        log.warning("Copia del database non riuscita: %s", e)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Errore nel controllo periodico")
            await asyncio.sleep(300)

    async def avvisa_appuntamento(self, a, quando):
        testo = f"{a['bambino']}: {quando}" + (f" alle {a['ora']}" if a["ora"] else "") + (f" · {a['luogo']}" if a["luogo"] else "")
        if a["nota"]:
            testo += f"\n{a['nota']}"
        await self.notifica(f"{a['icona']} {a['titolo']}", testo, tag=f"fam_app_{a['id']}", gruppo="pediatra",
                            azioni=[{"action": f"FAMAF_{a['id']}", "title": "✓ Fatto"}] if quando == "oggi" else None)

    async def avvisi_appuntamenti(self, quali):
        for a in appuntamenti(self.db, anche_fatti=False):
            for giorni, quando in quali:
                k = f"app:{a['id']}:{a['data']}:{giorni}"
                if a["giorni"] == giorni and not self.db.avviso_inviato(k):
                    self.db.segna_avviso(k)
                    await self.avvisa_appuntamento(a, quando)

    async def avvisi_sera(self):
        await self.avvisi_appuntamenti([(1, "domani")])
        await self.avvisi_attivita_domani()
        domani = date.today() + timedelta(days=1)
        avvisi = self.db.avvisi_del(domani)
        ch = self.db.chiusura(domani)
        if ch and not self.db.chiusura(date.today()) and domani.weekday() < 5:
            await self.notifica("🏫 Domani l'asilo è chiuso", ch["motivo"] or "Chiusura", tag="fam_chiusura")
        if avvisi:
            await self.notifica("🎒 Per domani all'asilo", "\n".join(f"• {a['testo']}" + (f" ({a['bambino']})" if a["bambino"] else "") for a in avvisi),
                                tag="fam_avvisi_asilo")

    async def avvisi_compleanni(self):
        for c in self.vita.compleanni():
            if c["giorni"] not in (0, 7):
                continue
            k = f"comp:{c['id']}:{c['prossimo']}:{c['giorni']}"
            if self.db.avviso_inviato(k):
                continue
            self.db.segna_avviso(k)
            anni = f" ({c['anni']} anni)" if c["anni"] else ""
            if c["giorni"] == 0:
                await self.notifica(f"🎂 Oggi è il compleanno di {c['nome']}{anni}", c["idee"] and f"Idee regalo: {c['idee']}" or "Ricordati di fare gli auguri!",
                                    tag=f"fam_comp_{c['id']}", gruppo="compleanni")
            else:
                await self.notifica(f"🎁 Tra una settimana compie gli anni {c['nome']}{anni}",
                                    f"Il {date.fromisoformat(c['prossimo']).strftime('%d/%m')}." + (f" Idee: {c['idee']}" if c["idee"] else " Ancora nessuna idea regalo segnata."),
                                    tag=f"fam_comp_{c['id']}", gruppo="compleanni")

    async def km_auto(self):
        ent = (self.opt.get("sensore_km") or "").strip()
        if not ent:
            return None
        st = await self.ha.get_state(ent)
        try:
            return round(float((st or {}).get("state")))
        except (TypeError, ValueError):
            return None

    async def avvisi_km(self):
        ent = (self.opt.get("sensore_km") or "").strip()
        if not ent:
            return
        st = await self.ha.get_state(ent)
        try:
            km = float((st or {}).get("state"))
        except (TypeError, ValueError):
            return
        for s in self.db.q("SELECT * FROM scadenze WHERE attiva = 1 AND km IS NOT NULL"):
            mancano = s["km"] - km
            for soglia in (1000, 0):
                k = f"km:{s['id']}:{s['km']}:{soglia}"
                if mancano <= soglia and not self.db.avviso_inviato(k):
                    self.db.segna_avviso(f"km:{s['id']}:{s['km']}:1000")
                    self.db.segna_avviso(k)
                    testo = f"Mancano {mancano:.0f} km" if mancano > 0 else f"Superato di {-mancano:.0f} km"
                    await self.notifica(f"{s['icona']} {s['titolo']}", f"{testo} (a {s['km']:,} km; ora {km:,.0f}).".replace(",", "."),
                                        tag=f"fam_scad_{s['id']}", azioni=[{"action": f"FAMSR_{s['id']}", "title": "✓ Fatto"}])
                    break

    async def avvisi_attivita_domani(self):
        domani = date.today() + timedelta(days=1)
        att = self.vita.attivita_del(domani)
        if att and not self.db.avviso_inviato(f"att:{domani.isoformat()}"):
            self.db.segna_avviso(f"att:{domani.isoformat()}")
            await self.notifica("🧸 Domani", "\n".join(self.vita.frase_attivita(a) for a in att), tag="fam_attivita", gruppo="attivita")

    async def avvisi_scadenze(self):
        await self.avvisi_appuntamenti([(0, "oggi"), (7, "tra una settimana")])
        await self.avvisi_compleanni()
        await self.avvisi_km()
        for s in self.db.scadenze():
            soglie = sorted({int(x) for x in re.findall(r"\d+", s["avvisi"] or "")} | {0}, reverse=True)
            for soglia in soglie:
                if s["giorni"] <= soglia:
                    k = f"scad:{s['id']}:{s['data']}:{soglia}"
                    if not self.db.avviso_inviato(k):
                        for altra in soglie:
                            if altra >= soglia:
                                self.db.segna_avviso(f"scad:{s['id']}:{s['data']}:{altra}")
                        quando = "oggi" if s["giorni"] == 0 else "domani" if s["giorni"] == 1 else \
                            f"tra {s['giorni']} giorni" if s["giorni"] > 0 else f"da {-s['giorni']} giorni"
                        verbo = "è scaduta" if s["giorni"] < 0 else "scade"
                        await self.notifica(f"{s['icona']} {s['titolo']}" + (f" – {s['persona']}" if s["persona"] else ""),
                                            f"{verbo.capitalize()} {quando} ({date.fromisoformat(s['data']).strftime('%d/%m/%Y')})."
                                            + (f" {s['nota']}" if s["nota"] else ""), tag=f"fam_scad_{s['id']}",
                                            azioni=[{"action": f"FAMSR_{s['id']}", "title": "✓ Fatto / rinnovato"}])
                    break

    async def on_azione(self, data):
        a = data.get("action") or ""
        if a.startswith("FAMAF_"):
            self.db.x("UPDATE appuntamenti SET fatto = 1 WHERE id = ?", (int(a[6:]),))
            await self.notifica("✓ Fatto", "Segnato nell'app Famiglia.", tag=f"fam_app_{a[6:]}", gruppo="pediatra")
            self.cambiato()
            return
        if a.startswith("FAMSR_"):
            s = self.db.rinnova_scadenza(int(a[6:]))
            if s:
                testo = f"Prossima scadenza: {date.fromisoformat(s['data']).strftime('%d/%m/%Y')}." if s["attiva"] else "Archiviata."
                await self.notifica(f"✓ {s['titolo']}", testo, tag=f"fam_scad_{s['id']}")
                self.cambiato()

    # --- calendario Google (via Home Assistant) ------------------------
    async def evento_calendario(self, titolo, giorno, inizio=None, fine=None, descrizione=None, fino_al=None):
        cal = (self.opt.get("calendario") or "").strip()
        if not cal:
            return
        dati = {"entity_id": cal, "summary": titolo}
        if descrizione:
            dati["description"] = descrizione
        if inizio and fine:
            fine_dt = datetime.fromisoformat(f"{giorno}T{fine}")
            ini_dt = datetime.fromisoformat(f"{giorno}T{inizio}")
            if fine_dt <= ini_dt:
                fine_dt += timedelta(days=1)
            dati.update({"start_date_time": ini_dt.isoformat(timespec="minutes"), "end_date_time": fine_dt.isoformat(timespec="minutes")})
        else:
            dati.update({"start_date": giorno, "end_date": (date.fromisoformat(fino_al or giorno) + timedelta(days=1)).isoformat()})
        try:
            await self.ha.call_service("calendar", "create_event", dati)
        except Exception as e:
            log.warning("Evento non creato nel calendario %s: %s", cal, e)

    # --- import del menu da PDF con l'assistente AI --------------------
    async def leggi_menu_pdf(self, contenuto: bytes):
        tmp = DATA_DIR / f"menu_{uuid.uuid4().hex}.pdf"
        tmp.write_bytes(contenuto)
        try:
            testo = subprocess.run(["pdftotext", "-layout", str(tmp), "-"], capture_output=True, text=True, timeout=60).stdout
        except Exception:
            testo = ""
        istruzioni = (
            "Questo è il menu a rotazione di una scuola dell'infanzia italiana. Estrai ogni settimana e ogni giorno "
            "da lunedì (1) a venerdì (5). Rispondi SOLO con JSON valido:\n"
            '{"nome":"es. Menu invernale","settimane":4,"giorni":[{"settimana":1,"giorno":1,"piatti":["primo","secondo","contorno","frutta/pane"],'
            '"merenda":"se indicata, altrimenti stringa vuota"}],"validita":"es. da ottobre ad aprile, se indicata"}\n'
            "Scrivi i piatti con l'iniziale maiuscola, senza grammature né allergeni.")
        payload = {"task_name": "Menu asilo", "instructions": istruzioni}
        if self.opt.get("ai_task_entity"):
            payload["entity_id"] = self.opt["ai_task_entity"]
        if len(testo.strip()) > 200:
            payload["instructions"] += "\n\nTESTO DEL MENU:\n" + testo[:30000]
            tmp.unlink(missing_ok=True)
        else:
            MEDIA_DIR.mkdir(parents=True, exist_ok=True)
            nome = f"menu_{uuid.uuid4().hex}.pdf"
            tmp.rename(MEDIA_DIR / nome)
            payload["attachments"] = [{"media_content_id": f"media-source://media_source/local/famiglia/{nome}",
                                       "media_content_type": "application/pdf"}]
        try:
            res = await self.ha.call_service("ai_task", "generate_data", payload, return_response=True)
            dati = estrai_json(((res or {}).get("service_response") or {}).get("data"))
        except Exception as e:
            raise ApiError(503, f"Non riesco a leggere il menu ({str(e)[:120]}). Serve Google Gemini collegato in Home Assistant; "
                                "intanto puoi scriverlo a mano.")
        giorni = [{"settimana": int(g.get("settimana", 1)), "giorno": int(g.get("giorno", 1)),
                   "piatti": "\n".join(g.get("piatti") or []), "merenda": g.get("merenda") or ""} for g in dati.get("giorni", [])
                  if 1 <= int(g.get("giorno", 0)) <= 5]
        return {"nome": dati.get("nome") or "Menu", "settimane": int(dati.get("settimane") or max([g["settimana"] for g in giorni] or [4])),
                "giorni": giorni, "validita": dati.get("validita")}


def crea_app():
    fam = Famiglia()
    db = fam.db

    @web.middleware
    async def sicurezza(request, handler):
        if fam.ha.enabled and request.remote not in (INGRESS_IP, "127.0.0.1"):
            return web.Response(status=403, text="Accesso consentito solo da Home Assistant")
        try:
            r = await handler(request)
            if request.method != "GET":
                fam.cambiato()
            return r
        except ApiError as e:
            return web.json_response({"errore": e.messaggio}, status=e.status)
        except web.HTTPException:
            raise
        except Exception as e:
            log.exception("Errore su %s %s", request.method, request.path)
            return web.json_response({"errore": f"Errore interno: {e}"}, status=500)

    async def corpo(request):
        try:
            return await request.json()
        except Exception:
            return {}

    async def index(request):
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8").replace("__VERSIONE__", VERSION)
        return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-cache"})

    # --- oggi -------------------------------------------------------------
    async def stato(request):
        return web.json_response({"versione": VERSION, "connesso": fam.ha.connesso, "ha": fam.ha.enabled, "bambini": fam.bambini,
                                  "persone": fam.persone, "calendario": fam.opt.get("calendario"), "ora_sera": fam.opt["ora_sera"],
                                  "ora_avvisi": fam.opt["ora_avvisi"], "km_auto": await fam.km_auto()})

    async def oggi(request):
        o = date.today()
        mese = o.strftime("%Y-%m")
        mo, fo = fam.frase_menu(o, "oggi")
        md, fd = fam.frase_menu(o + timedelta(days=1), "domani")
        prossimo = o + timedelta(days=1)
        while prossimo.weekday() >= 5:
            prossimo += timedelta(days=1)
        return web.json_response({
            "oggi": {**mo, "frase": fo, "avvisi": db.avvisi_del(o)},
            "domani": {**md, "frase": fd, "avvisi": db.avvisi_del(o + timedelta(days=1))},
            "babysitter": db.riepilogo_babysitter(mese),
            "ultimi_turni": db.turni()[:3],
            "scadenze": [s for s in db.scadenze() if s["giorni"] <= 45][:5],
            "prossimi_avvisi": db.q("SELECT * FROM avvisi_asilo WHERE data >= ? ORDER BY data LIMIT 5", (o.isoformat(),)),
            "chiusure": db.q("SELECT * FROM chiusure WHERE al >= ? ORDER BY dal LIMIT 3", (o.isoformat(),)),
            "attivita_oggi": fam.vita.attivita_del(o),
            "attivita_domani": fam.vita.attivita_del(o + timedelta(days=1)),
            "compleanni": [c for c in fam.vita.compleanni() if c["giorni"] <= 14],
        })

    # --- menu -------------------------------------------------------------
    async def menu_settimana(request):
        base = date.fromisoformat(request.query.get("dal") or date.today().isoformat())
        lun = base - timedelta(days=base.weekday())
        return web.json_response({"dal": lun.isoformat(), "giorni": [{**db.menu_del(lun + timedelta(days=i)),
                                                                          "avvisi": db.avvisi_del(lun + timedelta(days=i))} for i in range(5)]})

    async def cicli(request):
        return web.json_response(db.cicli())

    async def salva_ciclo(request):
        cid = int(request.match_info.get("id", 0)) or None
        d = await corpo(request)
        nome = (d.get("nome") or "").strip() or "Menu"
        inizio = data_iso(d.get("inizio"), "inizio della settimana 1")
        if not inizio:
            raise ApiError(400, "Indica il lunedì in cui parte la settimana 1")
        sett = int(numero(d.get("settimane"), "settimane", 4, 1))
        if sett > 12:
            raise ApiError(400, "Massimo 12 settimane")
        cid = db.salva_ciclo(cid, {"nome": nome[:60], "inizio": inizio, "settimane": sett, "dal": data_iso(d.get("dal")), "al": data_iso(d.get("al"))},
                             d.get("giorni"))
        return web.json_response({"id": cid})

    async def elimina_ciclo(request):
        db.elimina_ciclo(int(request.match_info["id"]))
        return web.json_response({"ok": True})

    async def importa_menu(request):
        d = await corpo(request)
        m = re.match(r"data:application/pdf;base64,(.+)", d.get("dati") or "", re.S)
        if not m:
            raise ApiError(400, "Carica il menu in PDF")
        return web.json_response(await fam.leggi_menu_pdf(base64.b64decode(m.group(1))))

    async def eccezione(request):
        d = await corpo(request)
        giorno = data_iso(d.get("data"))
        if not (d.get("piatti") or "").strip():
            db.x("DELETE FROM menu_eccezioni WHERE data = ?", (giorno,))
        else:
            db.x("INSERT OR REPLACE INTO menu_eccezioni(data, piatti, merenda) VALUES (?,?,?)", (giorno, d["piatti"].strip(), (d.get("merenda") or "").strip() or None))
        return web.json_response(db.menu_del(date.fromisoformat(giorno)))

    async def chiusure(request):
        if request.method == "POST":
            d = await corpo(request)
            dal, al = data_iso(d.get("dal")), data_iso(d.get("al")) or data_iso(d.get("dal"))
            if not dal:
                raise ApiError(400, "Indica la data")
            if al < dal:
                raise ApiError(400, "La fine è prima dell'inizio")
            motivo = (d.get("motivo") or "").strip() or "Asilo chiuso"
            db.x("INSERT INTO chiusure(dal, al, motivo) VALUES (?,?,?)", (dal, al, motivo[:80]))
            await fam.evento_calendario(f"🏫 Asilo chiuso – {motivo}", dal, fino_al=al)
        return web.json_response(db.q("SELECT * FROM chiusure WHERE al >= ? ORDER BY dal", ((date.today() - timedelta(days=60)).isoformat(),)))

    async def elimina_chiusura(request):
        db.x("DELETE FROM chiusure WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response({"ok": True})

    async def avvisi(request):
        if request.method == "POST":
            d = await corpo(request)
            testo = (d.get("testo") or "").strip()
            giorno = data_iso(d.get("data"))
            if not testo or not giorno:
                raise ApiError(400, "Scrivi l'avviso e il giorno")
            db.x("INSERT INTO avvisi_asilo(data, testo, bambino) VALUES (?,?,?)", (giorno, testo[:200], (d.get("bambino") or "").strip() or None))
            await fam.evento_calendario(f"🎒 {testo}", giorno)
        return web.json_response(db.q("SELECT * FROM avvisi_asilo WHERE data >= ? ORDER BY data", ((date.today() - timedelta(days=7)).isoformat(),)))

    async def elimina_avviso(request):
        db.x("DELETE FROM avvisi_asilo WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response({"ok": True})

    # --- babysitter -----------------------------------------------------
    async def babysitter(request):
        return web.json_response(db.babysitter())

    async def salva_babysitter(request):
        bid = int(request.match_info.get("id", 0)) or None
        d = await corpo(request)
        nome = (d.get("nome") or "").strip()
        tariffa = numero(d.get("tariffa"), "tariffa", None, 0)
        if not nome or not tariffa:
            raise ApiError(400, "Scrivi nome e tariffa oraria")
        attiva = 0 if d.get("attiva") is False else 1
        if bid:
            db.x("UPDATE babysitter SET nome=?, tariffa=?, telefono=?, attiva=? WHERE id=?", (nome[:40], tariffa, (d.get("telefono") or "").strip() or None, attiva, bid))
        else:
            n = db.one("SELECT COUNT(*) n FROM babysitter")["n"]
            db.x("INSERT INTO babysitter(nome, tariffa, colore, telefono) VALUES (?,?,?,?)",
                 (nome[:40], tariffa, COLORI_BABYSITTER[n % len(COLORI_BABYSITTER)], (d.get("telefono") or "").strip() or None))
        return web.json_response(db.babysitter())

    async def turni(request):
        q = request.query
        return web.json_response(db.turni(q.get("mese"), int(q["babysitter"]) if q.get("babysitter") else None, q.get("da_pagare") == "1"))

    async def interpreta(request):
        testo = ((await corpo(request)).get("testo") or "").strip()
        r = leggi_frase_turno(testo)
        b = db.trova_babysitter(r["nome"]) if r["nome"] else (db.babysitter(True)[0] if len(db.babysitter(True)) == 1 else None)
        return web.json_response({**r, "babysitter": b})

    async def crea_turno(request):
        d = await corpo(request)
        bid = int(d.get("babysitter_id") or 0)
        b = db.one("SELECT * FROM babysitter WHERE id = ?", (bid,))
        if not b:
            raise ApiError(400, "Scegli la babysitter")
        giorno = data_iso(d.get("data")) or date.today().isoformat()
        inizio, fine = ora_hhmm(d.get("inizio")), ora_hhmm(d.get("fine"))
        if inizio and fine:
            a, z = datetime.fromisoformat(f"{giorno}T{inizio}"), datetime.fromisoformat(f"{giorno}T{fine}")
            if z <= a:
                z += timedelta(days=1)
            minuti = int((z - a).total_seconds() // 60)
        else:
            minuti = int(numero(d.get("minuti"), "durata", 0, 0))
        if not minuti or minuti > 24 * 60:
            raise ApiError(400, "Indica una durata valida")
        tid = db.aggiungi_turno(bid, giorno, minuti, inizio, fine, (d.get("nota") or "").strip() or None)
        t = db.one("SELECT t.*, b.nome FROM turni t JOIN babysitter b ON b.id = t.babysitter_id WHERE t.id = ?", (tid,))
        await fam.evento_calendario(f"👩‍🍼 {b['nome']} · {durata_testo(minuti)}", giorno, inizio, fine, f"{euro(t['importo'])} da pagare")
        return web.json_response(t, status=201)

    async def elimina_turno(request):
        t = db.one("SELECT * FROM turni WHERE id = ?", (int(request.match_info["id"]),))
        if t and t["pagamento_id"]:
            raise ApiError(400, "Questo turno è già stato pagato")
        db.x("DELETE FROM turni WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response({"ok": True})

    async def paga(request):
        bid = int(request.match_info["id"])
        d = await corpo(request)
        chi = (d.get("chi") or "").strip() or fam.persone[0]
        b = db.one("SELECT * FROM babysitter WHERE id = ?", (bid,))
        esito = db.paga(bid, chi, nota=(d.get("nota") or "").strip() or None)
        if not esito:
            raise ApiError(400, "Non ci sono ore da pagare")
        try:
            await fam.ha.fire_event("casa_spesa", {"importo": esito["importo"], "data": date.today().isoformat(),
                                                   "descrizione": f"Babysitter {b['nome']} ({esito['turni']} turni)",
                                                   "categoria": "Babysitter", "chi": chi, "fonte": "famiglia", "rif": f"famiglia-pag-{esito['id']}"})
        except Exception as e:
            log.warning("Spesa non inviata ai Conti di casa: %s", e)
        return web.json_response(esito)

    async def pagamenti(request):
        return web.json_response(db.pagamenti(int(request.query["babysitter"]) if request.query.get("babysitter") else None))

    async def riepilogo_stampa(request):
        bid = int(request.query.get("babysitter") or 0)
        mese = request.query.get("mese") or date.today().strftime("%Y-%m")
        b = db.one("SELECT * FROM babysitter WHERE id = ?", (bid,))
        if not b:
            raise web.HTTPNotFound()
        turni = sorted(db.turni(mese, bid), key=lambda t: (t["data"], t["inizio"] or ""))
        tot_min = sum(t["minuti"] for t in turni)
        tot = sum(t["importo"] for t in turni)
        pagati = sum(t["importo"] for t in turni if t["pagamento_id"])
        nome_mese = f"{MESI[int(mese[5:]) - 1]} {mese[:4]}"
        righe_html = "".join(
            f"<tr><td>{GIORNI[date.fromisoformat(t['data']).weekday()][:3]} {date.fromisoformat(t['data']).strftime('%d/%m')}</td>"
            f"<td>{(t['inizio'] + '–' + t['fine']) if t['inizio'] else ''}</td><td>{durata_testo(t['minuti'])}</td>"
            f"<td class='n'>{euro(t['importo'])}</td><td>{'✓ pagato' if t['pagamento_id'] else ''}</td></tr>" for t in turni)
        html = f"""<!DOCTYPE html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Riepilogo {b['nome']} – {nome_mese}</title>
<style>body{{font:15px/1.5 Georgia,serif;color:#2c3329;max-width:680px;margin:30px auto;padding:0 20px}}h1{{font-size:26px;margin:0}}
.sub{{color:#7b7868;margin:4px 0 22px}}table{{width:100%;border-collapse:collapse;font-family:system-ui,sans-serif;font-size:14px}}
th,td{{padding:8px 6px;border-bottom:1px solid #e6dfcf;text-align:left}}th{{color:#7b7868;font-weight:600;font-size:12px;text-transform:uppercase}}
.n{{text-align:right}}tfoot td{{font-weight:700;border-bottom:0}}.box{{display:flex;gap:12px;margin:20px 0;font-family:system-ui,sans-serif}}
.box div{{flex:1;background:#f6f1e7;border-radius:14px;padding:12px}}.box b{{display:block;font-size:20px}}
button{{margin-top:24px;padding:12px 18px;border-radius:12px;border:0;background:#4f6b4a;color:#fff;font-size:15px}}@media print{{button{{display:none}}}}</style></head>
<body><h1>Riepilogo ore – {b['nome']}</h1><div class="sub">{nome_mese} · tariffa {euro(b['tariffa'])}/ora</div>
<div class="box"><div>Ore<b>{durata_testo(tot_min)}</b></div><div>Totale<b>{euro(tot)}</b></div><div>Da pagare<b>{euro(tot - pagati)}</b></div></div>
<table><thead><tr><th>Giorno</th><th>Orario</th><th>Durata</th><th class="n">Importo</th><th></th></tr></thead><tbody>{righe_html or '<tr><td colspan=5>Nessun turno</td></tr>'}</tbody>
<tfoot><tr><td>Totale</td><td></td><td>{durata_testo(tot_min)}</td><td class="n">{euro(tot)}</td><td></td></tr></tfoot></table>
<button onclick="window.print()">Stampa o salva in PDF</button></body></html>"""
        return web.Response(text=html, content_type="text/html")

    # --- crescita, compleanni, attività ------------------------------------
    async def crescita(request):
        return web.json_response({"bimbi": fam.vita.bimbi()})

    async def salva_bimbo(request):
        d = await corpo(request)
        nome = request.match_info["nome"]
        fam.vita.salva_bimbo(nome, data_iso(d.get("nascita")), d.get("sesso"))
        await invia_misura(nome)
        return web.json_response({"bimbi": fam.vita.bimbi()})

    async def invia_misura(nome):
        b = next((x for x in fam.vita.bimbi() if x["nome"] == nome), None)
        if b:
            await fam.ha.fire_event("famiglia_bambino", {"nome": nome, "nascita": b["nascita"],
                                                         "peso": b["peso"]["peso"] if b["peso"] else None,
                                                         "peso_data": b["peso"]["data"] if b["peso"] else None})

    async def aggiungi_misura(request):
        d = await corpo(request)
        fam.vita.aggiungi_misura(d)
        await invia_misura(d.get("bambino"))
        return web.json_response({"bimbi": fam.vita.bimbi()})

    async def elimina_misura(request):
        r = db.one("SELECT bambino FROM misure WHERE id = ?", (int(request.match_info["id"]),))
        db.x("DELETE FROM misure WHERE id = ?", (int(request.match_info["id"]),))
        if r:
            await invia_misura(r["bambino"])
        return web.json_response({"bimbi": fam.vita.bimbi()})

    async def compleanni(request):
        return web.json_response(fam.vita.compleanni())

    async def salva_compleanno(request):
        cid = int(request.match_info.get("id", 0)) or None
        fam.vita.salva_compleanno(cid, await corpo(request))
        fam.cambiato()
        return web.json_response(fam.vita.compleanni())

    async def elimina_compleanno(request):
        db.x("DELETE FROM compleanni WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response(fam.vita.compleanni())

    async def attivita(request):
        oggi_d = date.today()
        return web.json_response({"attivita": fam.vita.attivita(),
                                  "settimana": {(oggi_d + timedelta(days=i)).isoformat(): fam.vita.attivita_del(oggi_d + timedelta(days=i)) for i in range(7)}})

    async def salva_attivita(request):
        aid = int(request.match_info.get("id", 0)) or None
        fam.vita.salva_attivita(aid, await corpo(request), ora_hhmm)
        fam.cambiato()
        return await attivita(request)

    async def elimina_attivita(request):
        db.x("DELETE FROM attivita WHERE id = ?", (int(request.match_info["id"]),))
        fam.cambiato()
        return await attivita(request)

    # --- pediatra e vaccini ----------------------------------------------
    async def pediatra(request):
        return web.json_response({"appuntamenti": appuntamenti(db), "tipi": TIPI_APPUNTAMENTO,
                                  "libretto": db.q("SELECT * FROM libretto ORDER BY bambino, creato DESC")})

    async def salva_appuntamento(request):
        aid = int(request.match_info.get("id", 0)) or None
        d = await corpo(request)
        bambino = (d.get("bambino") or "").strip()[:40]
        titolo = (d.get("titolo") or "").strip()[:80]
        giorno = data_iso(d.get("data"))
        tipo = d.get("tipo") if d.get("tipo") in TIPI_APPUNTAMENTO else "visita"
        if not bambino or not titolo or not giorno:
            raise ApiError(400, "Indica bambino, cosa e quando")
        ora_v = ora_hhmm(d.get("ora")) if d.get("ora") else None
        vals = (bambino, tipo, titolo, giorno, ora_v, (d.get("luogo") or "").strip()[:80] or None, (d.get("nota") or "").strip()[:300] or None,
                1 if d.get("fatto") in (True, 1, "1", "true") else 0)
        if aid:
            db.x("UPDATE appuntamenti SET bambino=?, tipo=?, titolo=?, data=?, ora=?, luogo=?, nota=?, fatto=? WHERE id = ?", vals + (aid,))
        else:
            db.x("INSERT INTO appuntamenti(bambino, tipo, titolo, data, ora, luogo, nota, fatto, creato) VALUES (?,?,?,?,?,?,?,?,?)",
                 vals + (datetime.now().isoformat(timespec="seconds"),))
            await fam.evento_calendario(f"{TIPI_APPUNTAMENTO[tipo]} {bambino}: {titolo}", giorno, ora_v,
                                        (datetime.strptime(ora_v, "%H:%M") + timedelta(hours=1)).strftime("%H:%M") if ora_v else None, vals[5])
        fam.cambiato()
        return web.json_response({"appuntamenti": appuntamenti(db)})

    async def elimina_appuntamento(request):
        db.x("DELETE FROM appuntamenti WHERE id = ?", (int(request.match_info["id"]),))
        fam.cambiato()
        return web.json_response({"appuntamenti": appuntamenti(db)})

    async def carica_libretto(request):
        d = await corpo(request)
        m = re.match(r"data:image/(jpeg|png|webp);base64,(.+)", d.get("dati") or "", re.S)
        bambino = (d.get("bambino") or "").strip()[:40]
        if not m or not bambino:
            raise ApiError(400, "Scegli il bambino e una foto")
        contenuto = base64.b64decode(m.group(2))
        if len(contenuto) > 8_000_000:
            raise ApiError(413, "Foto troppo grande")
        LIBRETTI_DIR.mkdir(parents=True, exist_ok=True)
        nome = f"{uuid.uuid4().hex}.{'jpg' if m.group(1) == 'jpeg' else m.group(1)}"
        (LIBRETTI_DIR / nome).write_bytes(contenuto)
        db.x("INSERT INTO libretto(bambino, file, nota, creato) VALUES (?,?,?,?)",
             (bambino, nome, (d.get("nota") or "").strip()[:120] or None, datetime.now().isoformat(timespec="seconds")))
        return web.json_response({"libretto": db.q("SELECT * FROM libretto ORDER BY bambino, creato DESC")})

    async def elimina_libretto(request):
        r = db.one("SELECT * FROM libretto WHERE id = ?", (int(request.match_info["id"]),))
        if r:
            (LIBRETTI_DIR / r["file"]).unlink(missing_ok=True)
            db.x("DELETE FROM libretto WHERE id = ?", (r["id"],))
        return web.json_response({"libretto": db.q("SELECT * FROM libretto ORDER BY bambino, creato DESC")})

    async def foto_libretto(request):
        nome = request.match_info["nome"]
        f = LIBRETTI_DIR / nome
        if not re.fullmatch(r"[0-9a-f]{32}\.(jpg|png|webp)", nome) or not f.exists():
            raise web.HTTPNotFound()
        return web.FileResponse(f, headers={"Cache-Control": "private, max-age=86400"})

    # --- scadenze ---------------------------------------------------------
    async def scadenze(request):
        return web.json_response(db.scadenze())

    async def scadenzario(request):
        giorni = min(365, max(7, int(request.query.get("giorni") or 90)))
        return web.json_response(await fam.scadenzario(giorni))

    async def salva_scadenza(request):
        sid = int(request.match_info.get("id", 0)) or None
        d = await corpo(request)
        titolo = (d.get("titolo") or "").strip()
        giorno = data_iso(d.get("data"))
        if not titolo or not giorno:
            raise ApiError(400, "Scrivi cosa scade e quando")
        avvisi = ",".join(str(int(x)) for x in re.findall(r"\d+", str(d.get("avvisi") or "30,7,1"))) or "30,7,1"
        ripeti = int(numero(d.get("ripeti_mesi"), "ripeti", 0, 0) or 0) or None
        vals = (titolo[:80], (d.get("icona") or "📌")[:8], (d.get("persona") or "").strip() or None, giorno, avvisi, ripeti, (d.get("nota") or "").strip() or None)
        km = int(numero(d.get("km"), "km", None, 1) or 0) or None
        if sid:
            db.x("UPDATE scadenze SET titolo=?, icona=?, persona=?, data=?, avvisi=?, ripeti_mesi=?, nota=?, km=? WHERE id=?", (*vals, km, sid))
        else:
            db.x("INSERT INTO scadenze(titolo, icona, persona, data, avvisi, ripeti_mesi, nota, km) VALUES (?,?,?,?,?,?,?,?)", (*vals, km))
            await fam.evento_calendario(f"{vals[1]} {titolo}" + (f" – {vals[2]}" if vals[2] else ""), giorno)
        return web.json_response(db.scadenze())

    async def rinnova(request):
        d = await corpo(request)
        db.rinnova_scadenza(int(request.match_info["id"]), data_iso(d.get("data")))
        return web.json_response(db.scadenze())

    async def elimina_scadenza(request):
        db.x("UPDATE scadenze SET attiva = 0 WHERE id = ?", (int(request.match_info["id"]),))
        return web.json_response(db.scadenze())

    app = web.Application(middlewares=[sicurezza], client_max_size=16 * 1024 * 1024)
    app.on_startup.append(fam.avvia)
    app.on_cleanup.append(fam.ferma)
    r = app.router
    r.add_get("/", index)
    r.add_static("/static", STATIC_DIR, append_version=False)
    r.add_get("/api/stato", stato)
    r.add_get("/api/oggi", oggi)
    r.add_get("/api/menu/settimana", menu_settimana)
    r.add_get("/api/menu/cicli", cicli)
    r.add_post("/api/menu/cicli", salva_ciclo)
    r.add_put("/api/menu/cicli/{id:\\d+}", salva_ciclo)
    r.add_delete("/api/menu/cicli/{id:\\d+}", elimina_ciclo)
    r.add_post("/api/menu/importa", importa_menu)
    r.add_post("/api/menu/eccezione", eccezione)
    r.add_get("/api/chiusure", chiusure)
    r.add_post("/api/chiusure", chiusure)
    r.add_delete("/api/chiusure/{id:\\d+}", elimina_chiusura)
    r.add_get("/api/avvisi", avvisi)
    r.add_post("/api/avvisi", avvisi)
    r.add_delete("/api/avvisi/{id:\\d+}", elimina_avviso)
    r.add_get("/api/babysitter", babysitter)
    r.add_post("/api/babysitter", salva_babysitter)
    r.add_put("/api/babysitter/{id:\\d+}", salva_babysitter)
    r.add_post("/api/babysitter/{id:\\d+}/paga", paga)
    r.add_get("/api/turni", turni)
    r.add_post("/api/turni", crea_turno)
    r.add_post("/api/turni/interpreta", interpreta)
    r.add_delete("/api/turni/{id:\\d+}", elimina_turno)
    r.add_get("/api/pagamenti", pagamenti)
    r.add_get("/riepilogo", riepilogo_stampa)
    r.add_get("/api/crescita", crescita)
    r.add_put("/api/crescita/{nome}", salva_bimbo)
    r.add_post("/api/misure", aggiungi_misura)
    r.add_delete("/api/misure/{id:\\d+}", elimina_misura)
    r.add_get("/api/compleanni", compleanni)
    r.add_post("/api/compleanni", salva_compleanno)
    r.add_put("/api/compleanni/{id:\\d+}", salva_compleanno)
    r.add_delete("/api/compleanni/{id:\\d+}", elimina_compleanno)
    r.add_get("/api/attivita", attivita)
    r.add_post("/api/attivita", salva_attivita)
    r.add_put("/api/attivita/{id:\\d+}", salva_attivita)
    r.add_delete("/api/attivita/{id:\\d+}", elimina_attivita)
    r.add_get("/api/pediatra", pediatra)
    r.add_post("/api/pediatra", salva_appuntamento)
    r.add_put("/api/pediatra/{id:\\d+}", salva_appuntamento)
    r.add_delete("/api/pediatra/{id:\\d+}", elimina_appuntamento)
    r.add_post("/api/libretto", carica_libretto)
    r.add_delete("/api/libretto/{id:\\d+}", elimina_libretto)
    r.add_get("/libretto/{nome}", foto_libretto)
    r.add_get("/api/scadenze", scadenze)
    r.add_get("/api/scadenzario", scadenzario)
    r.add_post("/api/scadenze", salva_scadenza)
    r.add_put("/api/scadenze/{id:\\d+}", salva_scadenza)
    r.add_post("/api/scadenze/{id:\\d+}/rinnova", rinnova)
    r.add_delete("/api/scadenze/{id:\\d+}", elimina_scadenza)
    return app


if __name__ == "__main__":
    web.run_app(crea_app(), host="0.0.0.0", port=int(os.environ.get("PORT", 8099)), access_log=None)
