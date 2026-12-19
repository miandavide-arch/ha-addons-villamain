"""Conti di casa: bollette dalla mail, scontrini con l'AI, budget, ricorrenti, energia, frigo/congelatore, resoconto mensile."""
import base64
import hashlib
import json
import logging
import re
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from errori import ApiError, estrai_json
from spese import Spese

log = logging.getLogger("magazzino.conti")
MEDIA_DIR = Path("/media/magazzino_casa")
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]
IMP_RE = r"(\d{1,3}(?:\.\d{3})*,\d{2}|\d+[.,]\d{2})"


def num(s):
    s = s.strip()
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    return float(s)


def data_it(s):
    m = re.match(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", s)
    if not m:
        return None
    g, me, a = map(int, m.groups())
    a = a + 2000 if a < 100 else a
    try:
        return date(a, me, g).isoformat()
    except ValueError:
        return None


def leggi_bolletta(testo):
    """Estrae importo, scadenza, periodo e consumi dal testo di una mail di bolletta."""
    t = " ".join((testo or "").split())
    tl = t.lower()
    importo = None
    for pat in (rf"(?:totale|importo)(?: da pagare| bolletta| fattura| complessivo)?[^0-9€]{{0,25}}€?\s*{IMP_RE}",
                rf"€\s*{IMP_RE}", rf"{IMP_RE}\s*(?:€|euro)"):
        m = re.search(pat, t, re.I)
        if m:
            importo = num(m.group(1))
            break
    scad = None
    m = re.search(r"scadenza[^0-9]{0,30}(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})", t, re.I)
    if m:
        scad = data_it(m.group(1))
    dal = al = None
    m = re.search(r"dal\s+(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})\s+al\s+(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})", t, re.I)
    if m:
        dal, al = data_it(m.group(1)), data_it(m.group(2))
    kwh = smc = None
    m = re.search(r"(\d{1,3}(?:\.\d{3})*(?:,\d+)?|\d+(?:[.,]\d+)?)\s*kwh", tl)
    if m:
        kwh = num(m.group(1)) if "," in m.group(1) else float(m.group(1).replace(".", "")) if re.fullmatch(r"\d{1,3}(\.\d{3})+", m.group(1)) else float(m.group(1))
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*smc", tl)
    if m:
        smc = num(m.group(1)) if "," in m.group(1) else float(m.group(1))
    tipo = "luce" if (kwh or re.search(r"luce|energia elettrica|\bpod\b", tl)) else "gas" if (smc or re.search(r"\bgas\b|\bpdr\b", tl)) \
        else "acqua" if "acqua" in tl else "telefono" if re.search(r"fibra|mobile|internet|telefon", tl) else None
    return {"importo": importo, "scadenza": scad, "periodo_dal": dal, "periodo_al": al, "kwh": kwh, "smc": smc, "tipo": tipo}


class Conti:
    def __init__(self, mag):
        self.mag = mag
        self.opt = mag.opt
        self.persone = [p.strip() for p in str(self.opt.get("chi_paga") or "Io").split(",") if p.strip()]
        self.sp = Spese(mag.db, self.persone)
        self.frigo_spento_da = {}

    # --- spese da altre app (es. babysitter dall'app Famiglia) ---------
    async def on_spesa_evento(self, data):
        try:
            imp = float(data.get("importo") or 0)
        except (TypeError, ValueError):
            return
        if imp <= 0:
            return
        cat = self.sp.cat_id(data.get("categoria") or "") or None
        sid = self.sp.aggiungi(data.get("data") or date.today().isoformat(), imp, data.get("descrizione") or "Spesa",
                               cat, data.get("chi") or self.persone[0], data.get("fonte") or "app", data.get("rif"))
        if sid:
            log.info("Spesa registrata da evento: %s € %s", data.get("descrizione"), imp)
            await self.controlla_budget()
            self.mag.cambiato()

    # --- bollette dalla mail -------------------------------------------
    def e_bolletta(self, mittente, oggetto):
        fornitori = [f.strip().lower() for f in str(self.opt.get("fornitori_bollette") or "").split(",") if f.strip()]
        testo = f"{mittente} {oggetto}".lower()
        return next((f for f in fornitori if f in testo), None)

    def chi_da_casella(self, username):
        u = (username or "").lower()
        for p in self.persone:
            if p.lower() in u:
                return p
        return self.persone[0]

    def bolletta_inoltrata(self, mittente, oggetto):
        """Una mail inoltrata (es. da Tania) con la parola chiave nell'oggetto e un mittente che non è un fornitore."""
        parola = str(self.opt.get("parola_bollette_inoltrate") or "").strip().lower()
        return bool(parola) and parola in (oggetto or "").lower() and not self.e_bolletta(mittente, "")

    async def pdf_della_mail(self, data):
        for chiave, parte in (data.get("parts") or {}).items():
            if "pdf" in str((parte or {}).get("content_type") or "").lower():
                res = await self.mag.ha.call_service("imap", "fetch_part", {"entry": data.get("entry_id"), "uid": data.get("uid"), "part": chiave},
                                                     return_response=True)
                b64 = ((res or {}).get("service_response") or {}).get("part_data")
                if b64:
                    return base64.b64decode(b64)
        return None

    async def leggi_pdf_bolletta(self, contenuto: bytes):
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        nome = f"{uuid.uuid4().hex}.pdf"
        (MEDIA_DIR / nome).write_bytes(contenuto)
        payload = {"task_name": "Bolletta Magazzino Casa",
                   "instructions": ("Leggi questa bolletta italiana. Rispondi SOLO con JSON: "
                                    '{"fornitore":"...","importo":12.34,"scadenza":"AAAA-MM-GG","periodo_dal":"AAAA-MM-GG","periodo_al":"AAAA-MM-GG",'
                                    '"kwh":null,"smc":null,"tipo":"luce|gas|acqua|telefono|rifiuti|altro"}. '
                                    "importo = totale da pagare. kwh/smc = consumo fatturato nel periodo, null se non c'è."),
                   "attachments": [{"media_content_id": f"media-source://media_source/local/magazzino_casa/{nome}",
                                    "media_content_type": "application/pdf"}]}
        if self.opt.get("ai_task_entity"):
            payload["entity_id"] = self.opt["ai_task_entity"]
        try:
            res = await self.mag.ha.call_service("ai_task", "generate_data", payload, return_response=True)
            dati = estrai_json(((res or {}).get("service_response") or {}).get("data"))
        finally:
            (MEDIA_DIR / nome).unlink(missing_ok=True)
        def numero(v):
            if v in (None, "", "null"):
                return None
            try:
                return float(v) if isinstance(v, (int, float)) else num(str(v))
            except ValueError:
                return None
        data_ok = lambda v: v if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v or "")) else None
        return {"fornitore": dati.get("fornitore"), "importo": numero(dati.get("importo")), "scadenza": data_ok(dati.get("scadenza")),
                "periodo_dal": data_ok(dati.get("periodo_dal")), "periodo_al": data_ok(dati.get("periodo_al")),
                "kwh": numero(dati.get("kwh")), "smc": numero(dati.get("smc")), "tipo": dati.get("tipo") if dati.get("tipo") in ("luce", "gas", "acqua", "telefono") else None}

    async def on_bolletta(self, fornitore, data, chi=None):
        oggetto = data.get("subject") or ""
        info = leggi_bolletta(f"{oggetto}\n{data.get('text') or ''}")
        if not info["importo"] or (fornitore == "bolletta" and not info["tipo"]):
            try:
                pdf = await self.pdf_della_mail(data)
                if pdf:
                    letto = await self.leggi_pdf_bolletta(pdf)
                    if letto["importo"]:
                        info = {**info, **{k: v for k, v in letto.items() if v is not None and k != "fornitore"}}
                        if fornitore == "bolletta" and letto.get("fornitore"):
                            fornitore = str(letto["fornitore"])[:40]
            except Exception as e:
                log.warning("PDF della bolletta non letto: %s", e)
        if not info["importo"]:
            log.info("Mail di %s senza importo leggibile: %s", fornitore, oggetto)
            await self.mag.notifica("🧾 Bolletta da controllare", f"Non riesco a leggere l'importo di «{oggetto[:80]}»: inseriscila dai Conti.",
                                    tag=f"mag_bol_{data.get('uid')}", gruppo="conti")
            return
        chi = chi or self.chi_da_casella(data.get("username"))
        rif = hashlib.sha1(f"mail|{data.get('entry_id')}|{data.get('uid')}|{oggetto}".encode()).hexdigest()
        attesa = self.sp.da_confermare(fornitore.title())
        bid = self.sp.registra_bolletta(fornitore.title(), info["importo"], info["scadenza"], chi, oggetto, info["tipo"],
                                        info["periodo_dal"], info["periodo_al"], info["kwh"], info["smc"], rif, in_attesa=attesa)
        if not bid:
            return
        testo = f"€ {info['importo']:.2f}".replace(".", ",")
        if info["scadenza"]:
            testo += f", scade il {date.fromisoformat(info['scadenza']).strftime('%d/%m')}"
        if info["kwh"]:
            testo += f" · {info['kwh']:g} kWh"
        confronto = await self.confronto_bolletta(bid)
        if confronto and confronto.get("anomalia"):
            testo += f"\n⚠️ {confronto['messaggio']}"
        anno = self.confronto_anno(bid)
        if anno:
            testo += f"\n{'⚠️ ' if anno['anomalia'] else ''}{anno['messaggio']}"
        if attesa:
            await self.mag.notifica(f"🧾 Bolletta {fornitore.title()} da confermare ({chi})", testo, tag=f"mag_bol_{bid}", gruppo="conti",
                                    azioni=[{"action": f"MAGBOL_OK_{bid}", "title": "✓ Giusta"}, {"action": f"MAGBOL_NO_{bid}", "title": "✗ Scarta"}])
            self.mag.cambiato()
            return
        await self.mag.notifica(f"🧾 Bolletta {fornitore.title()} ({chi})", testo, tag=f"mag_bol_{bid}", gruppo="conti")
        await self.controlla_budget()
        self.mag.cambiato()

    async def conferma_bolletta(self, bid, importo=None, scadenza=None):
        if not self.sp.conferma_bolletta(bid, importo, scadenza):
            return False
        await self.controlla_budget()
        self.mag.cambiato()
        return True

    def confronto_anno(self, bid):
        """Confronta la bolletta con quella dello stesso fornitore e tipo dello stesso periodo dell'anno prima."""
        b = self.mag.db.one("SELECT * FROM bollette WHERE id = ?", (bid,))
        rif = (b or {}).get("periodo_al") or (b or {}).get("scadenza")
        if not b or not rif or not b["importo"]:
            return None
        try:
            d = date.fromisoformat(rif)
        except ValueError:
            return None
        prima = d.replace(year=d.year - 1, day=min(d.day, 28))
        p = self.mag.db.one(
            "SELECT * FROM bollette WHERE id != ? AND confermata = 1 AND fornitore = ? AND COALESCE(tipo,'') = COALESCE(?, '') "
            "AND ABS(julianday(COALESCE(periodo_al, scadenza)) - julianday(?)) <= 45 ORDER BY ABS(julianday(COALESCE(periodo_al, scadenza)) - julianday(?)) LIMIT 1",
            (bid, b["fornitore"], b["tipo"], prima.isoformat(), prima.isoformat()))
        if not p or not p["importo"]:
            return None
        diff = (b["importo"] - p["importo"]) / p["importo"] * 100
        msg = f"Un anno fa € {p['importo']:.2f} ({diff:+.0f}%)".replace(".", ",")
        if b["kwh"] and p["kwh"]:
            dk = (b["kwh"] - p["kwh"]) / p["kwh"] * 100
            msg += f", consumo {b['kwh']:g} kWh contro {p['kwh']:g} ({dk:+.0f}%)"
        return {"importo_prima": p["importo"], "differenza": round(diff, 1), "anomalia": diff > 25, "messaggio": msg}

    # --- scontrini e fatture con l'AI ----------------------------------
    async def leggi_scontrino(self, contenuto: bytes, estensione: str, chi: str):
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        nome = f"{uuid.uuid4().hex}.{estensione}"
        (MEDIA_DIR / nome).write_bytes(contenuto)
        categorie = [c["nome"] for c in self.sp.categorie() if not c["esclusa"]]
        istruzioni = ("Leggi questo scontrino o fattura italiana. Rispondi SOLO con JSON: "
                      '{"data":"AAAA-MM-GG","importo":12.34,"negozio":"...","descrizione":"breve, es. spesa settimanale",'
                      f'"categoria":"una tra: {", ".join(categorie)}","detraibile":false'
                      + self.mag.casa.istruzioni_righe() + "}. "
                      "importo = totale pagato. detraibile = true solo per spese mediche/farmacia con codice fiscale, "
                      "rette scolastiche, assicurazioni o lavori in casa.")
        payload = {"task_name": "Scontrino Magazzino Casa", "instructions": istruzioni,
                   "attachments": [{"media_content_id": f"media-source://media_source/local/magazzino_casa/{nome}",
                                    "media_content_type": "application/pdf" if estensione == "pdf" else "image/jpeg"}]}
        if self.opt.get("ai_task_entity"):
            payload["entity_id"] = self.opt["ai_task_entity"]
        try:
            res = await self.mag.ha.call_service("ai_task", "generate_data", payload, return_response=True)
            dati = estrai_json(((res or {}).get("service_response") or {}).get("data"))
        except Exception as e:
            raise ApiError(503, f"Non riesco a leggere lo scontrino ({str(e)[:120]}). Serve Google Gemini collegato in Home Assistant.")
        try:
            imp = float(str(dati.get("importo")).replace(",", "."))
        except (TypeError, ValueError):
            raise ApiError(422, "Non trovo il totale nello scontrino: inseriscilo a mano.")
        cat = self.sp.cat_id(dati.get("categoria") or "") or self.sp.indovina_categoria(dati.get("negozio") or "")
        d = dati.get("data") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(dati.get("data") or "")) else date.today().isoformat()
        desc = " – ".join(x for x in (dati.get("negozio"), dati.get("descrizione")) if x) or "Scontrino"
        sid = self.sp.aggiungi(d, imp, desc, cat, chi, "foto", allegato=nome)
        if dati.get("detraibile"):
            self.sp.modifica(sid, {"detraibile": 1})
        righe = self.mag.casa.proposta_righe(dati.get("righe") or []) if isinstance(dati.get("righe"), list) else []
        if righe:
            self.mag.db.kv_set(f"scontrino_righe:{sid}", json.dumps(righe, ensure_ascii=False))
        await self.controlla_budget()
        return sid, righe

    # --- budget -----------------------------------------------------------
    async def controlla_budget(self):
        mese = date.today().strftime("%Y-%m")
        for c in self.sp.riepilogo_mese(mese)["categorie"]:
            if not c.get("budget"):
                continue
            perc = c["totale"] / c["budget"] * 100
            for soglia in (100, 80):
                if perc >= soglia:
                    chiave = f"budget:{c['categoria_id']}:{mese}:{soglia}"
                    if not self.mag.db.avviso_inviato(chiave):
                        self.mag.db.segna_avviso(chiave)
                        if soglia == 100:
                            self.mag.db.segna_avviso(f"budget:{c['categoria_id']}:{mese}:80")
                        await self.mag.notifica(
                            f"{c['icona']} Budget {c['categoria']}: {perc:.0f}%",
                            f"Spesi € {c['totale']:.2f} su € {c['budget']:.2f} questo mese.".replace(".", ","),
                            tag=f"mag_bud_{c['categoria_id']}", gruppo="conti")
                    break

    # --- ricorrenti ---------------------------------------------------
    async def controlla_ricorrenti(self):
        for r in self.sp.ricorrenti():
            if r["giorni"] is None or r["giorni"] > r["avviso_giorni"] or r["giorni"] < -3:
                continue
            chiave = f"ric:{r['id']}:{r['prossima']}"
            if self.mag.db.avviso_inviato(chiave):
                continue
            self.mag.db.segna_avviso(chiave)
            quando = "oggi" if r["giorni"] <= 0 else "domani" if r["giorni"] == 1 else f"tra {r['giorni']} giorni"
            importo = f" (circa € {r['importo']:.2f})".replace(".", ",") if r["importo"] else ""
            await self.mag.notifica(f"🔁 {r['nome']}", f"Rinnovo o addebito {quando}{importo}.", tag=f"mag_ric_{r['id']}", gruppo="conti")

    # --- riepilogo di fine mese ----------------------------------------
    async def resoconto_mensile(self):
        """Ultimo giorno del mese: spese, risparmio, bollette, fotovoltaico e scadenze dei prossimi giorni."""
        oggi = date.today()
        mese = oggi.strftime("%Y-%m")
        prima = (oggi.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        r, r0 = self.sp.riepilogo_mese(mese), self.sp.riepilogo_mese(prima)
        righe = []
        if r["totale"]:
            riga = f"💶 Spese € {r['totale']:.0f}".replace(".", ",")
            if r0["totale"]:
                diff = r["totale"] - r0["totale"]
                riga += f" ({'+' if diff >= 0 else '−'}€ {abs(diff):.0f} rispetto a {MESI[int(prima[5:]) - 1]})"
            righe.append(riga)
            if r.get("entrate"):
                righe.append(f"📈 Entrate € {r['entrate']:.0f}, {'avanzo' if r['risparmio'] >= 0 else 'disavanzo'} € {abs(r['risparmio']):.0f}")
            righe.append("Più alte: " + ", ".join(f"{c['icona']} {c['categoria']} € {c['totale']:.0f}" for c in r["categorie"][:3]))
            fuori = [c for c in r["categorie"] if c.get("budget") and c["totale"] > c["budget"]]
            if fuori:
                righe.append("⚠️ Fuori budget: " + ", ".join(c["categoria"] for c in fuori))
            if r["da_controllare"]:
                righe.append(f"{r['da_controllare']} spese da controllare")
        bol = self.mag.db.q("SELECT fornitore, importo FROM bollette WHERE confermata = 1 AND creato LIKE ? ORDER BY creato", (mese + "%",))
        if bol:
            righe.append("🧾 Bollette arrivate: " + ", ".join(f"{b['fornitore']} € {b['importo']:.0f}" for b in bol))
        da_conf = self.mag.db.one("SELECT COUNT(*) n FROM bollette WHERE confermata = 0")["n"]
        if da_conf:
            righe.append(f"⏳ {da_conf} bollette da confermare")
        try:
            en = await self.energia(mese)
            fv = en.get("fotovoltaico") or {}
            if fv.get("produzione"):
                righe.append(f"☀️ Fotovoltaico {fv['produzione']:.0f} kWh, usati in casa {fv.get('autoconsumo') or 0:.0f}"
                             + (f", risparmiati € {fv['risparmio']:.0f}" if fv.get("risparmio") else ""))
        except Exception as e:
            log.info("Energia non inclusa nel riepilogo: %s", e)
        prossime = [v for v in self.mag.casa.voci_scadenzario(14) if v["data"] >= oggi.isoformat()][:5]
        if prossime:
            righe.append("📅 Prossime: " + ", ".join(f"{v['titolo']} {date.fromisoformat(v['data']).strftime('%d/%m')}" for v in prossime))
        if not righe:
            return
        await self.mag.notifica(f"📊 Riepilogo di {MESI[oggi.month - 1]}", "\n".join(righe), tag="mag_resoconto", gruppo="conti")

    # --- energia: bolletta vs contatore, auto, fotovoltaico ------------
    async def kwh(self, opzione, dal: date, al: date):
        eid = (self.opt.get(opzione) or "").strip()
        if not eid:
            return None
        try:
            righe = await self.mag.ha.variazione(eid, f"{dal.isoformat()}T00:00:00", f"{(al + timedelta(days=1)).isoformat()}T00:00:00", "day")
        except Exception as e:
            log.warning("Statistiche %s non disponibili: %s", eid, e)
            return None
        return round(sum(x["valore"] for x in righe), 1)

    async def confronto_bolletta(self, bid):
        b = self.mag.db.one("SELECT * FROM bollette WHERE id = ?", (bid,))
        if not b or not b["kwh"] or not b["periodo_dal"] or not b["periodo_al"]:
            return None
        misurati = await self.kwh("sensore_prelievo_rete", date.fromisoformat(b["periodo_dal"]), date.fromisoformat(b["periodo_al"]))
        if misurati is None or not misurati:
            return None
        diff = (b["kwh"] - misurati) / misurati * 100
        anomalia = abs(diff) > 15
        msg = (f"In bolletta {b['kwh']:g} kWh, il contatore di casa ne ha misurati {misurati:g} ({diff:+.0f}%)"
               + (": controlla se sono consumi stimati." if anomalia else "."))
        return {"bolletta": b["kwh"], "misurati": misurati, "differenza": round(diff, 1), "anomalia": anomalia, "messaggio": msg}

    async def energia(self, mese: str):
        dal = date.fromisoformat(f"{mese}-01")
        al = min((dal.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1), date.today())
        prezzo = self.sp.prezzo_kwh() or float(self.opt.get("prezzo_kwh_default") or 0) or None
        prod = await self.kwh("sensore_produzione_fv", dal, al)
        imm = await self.kwh("sensore_immissione_rete", dal, al)
        prel = await self.kwh("sensore_prelievo_rete", dal, al)
        ric = await self.kwh("sensore_ricarica_auto", dal, al)
        km = await self.kwh("sensore_km_auto", dal, al)
        autoconsumo = round(prod - imm, 1) if prod is not None and imm is not None else None
        auto_spese = sum(sp["importo"] for sp in self.sp.lista(mese, self.sp.cat_id("Auto e trasporti"), limite=999) if self.sp.conta(sp))
        costo_ric = round(ric * prezzo, 2) if ric is not None and prezzo else None
        totale_auto = round(auto_spese + (costo_ric or 0), 2)
        return {
            "mese": mese, "prezzo_kwh": prezzo,
            "fotovoltaico": {"produzione": prod, "immissione": imm, "autoconsumo": autoconsumo, "prelievo": prel,
                             "risparmio": round(autoconsumo * prezzo, 2) if autoconsumo is not None and prezzo else None},
            "auto": {"ricarica_kwh": ric, "costo_ricarica": costo_ric, "altre_spese": round(auto_spese, 2), "totale": totale_auto,
                     "km": km, "al_km": round(totale_auto / km, 3) if km else None},
            "bollette": [dict(b, confronto=await self.confronto_bolletta(b["id"])) for b in self.sp.bollette()[:6] if b["tipo"] == "luce"],
            "configurato": {k: bool((self.opt.get(k) or "").strip()) for k in
                            ("sensore_produzione_fv", "sensore_immissione_rete", "sensore_prelievo_rete", "sensore_ricarica_auto", "sensore_km_auto")},
        }

    # --- frigo e congelatore -------------------------------------------
    async def controlla_frigo(self):
        for opz, nome, mag_nome in (("sensore_potenza_frigo", "frigo", "Frigo"), ("sensore_potenza_congelatore", "congelatore", "Congelatore")):
            eid = (self.opt.get(opz) or "").strip()
            if not eid:
                continue
            st = await self.mag.ha.get_state(eid)
            try:
                watt = float(st["state"])
            except (TypeError, ValueError, KeyError):
                watt = None  # presa irraggiungibile: conta come spento
            spento = watt is None or watt < 3
            adesso = datetime.now()
            if not spento:
                if self.frigo_spento_da.pop(eid, None) and self.mag.db.avviso_inviato(f"frigo:{eid}"):
                    self.mag.db.cancella_avviso(f"frigo:{eid}")
                    await self.mag.notifica(f"✅ Il {nome} è ripartito", f"Assorbe di nuovo {watt:.0f} W.", tag=f"mag_frigo_{nome}", gruppo="allarmi")
                continue
            inizio = self.frigo_spento_da.setdefault(eid, adesso)
            minuti = (adesso - inizio).total_seconds() / 60
            if minuti >= int(self.opt.get("minuti_allarme_frigo") or 60) and not self.mag.db.avviso_inviato(f"frigo:{eid}"):
                self.mag.db.segna_avviso(f"frigo:{eid}")
                prodotti = [p for p in self.mag.db.prodotti() if p["magazzino"] == mag_nome and p["giacenza"] > 0]
                elenco = ", ".join(p["nome"] for p in prodotti[:8]) or "nessun prodotto registrato"
                motivo = "non risponde" if watt is None else "non assorbe corrente"
                await self.mag.notifica(f"🚨 Il {nome} {motivo} da {minuti:.0f} minuti",
                                        f"Controlla porta, presa e interruttore. Dentro: {elenco}.", tag=f"mag_frigo_{nome}", gruppo="allarmi")
