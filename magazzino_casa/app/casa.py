"""Funzioni di casa: carico dallo scontrino, menu della settimana, energia in più, previsione di fine mese, riepilogo della giornata."""
import calendar
import json
import logging
import re
import statistics
import unicodedata
from datetime import date, datetime, timedelta

from errori import ApiError, estrai_json

log = logging.getLogger("magazzino.casa")
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
PAROLE_VUOTE = {"gr", "g", "kg", "ml", "lt", "l", "pz", "conf", "x", "da", "di", "del", "con", "e", "al", "alla", "per", "bio",
                "coop", "conad", "esselunga", "despar", "eurospin", "lidl", "pam", "tigre", "pack", "cf", "busta", "vasch"}


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def parole(s):
    return {w[:6] for w in norm(s).split() if len(w) >= 3 and not w.isdigit() and w not in PAROLE_VUOTE}


def num(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


class Casa:
    def __init__(self, mag):
        self.mag = mag
        self.db = mag.db
        self.opt = mag.opt
        self._surplus_visto = 0

    def voci_scadenzario(self, giorni=90):
        """Scadenze economiche e di casa per lo scadenzario unico di Famiglia."""
        oggi = date.today()
        limite = oggi + timedelta(days=giorni)
        voci = []

        def aggiungi(quando, titolo, tipo, icona, importo=None, nota=None):
            if not quando:
                return
            try:
                d = date.fromisoformat(str(quando)[:10])
            except ValueError:
                return
            if oggi - timedelta(days=7) <= d <= limite:
                voci.append({"data": d.isoformat(), "titolo": titolo, "tipo": tipo, "icona": icona,
                             "importo": round(importo, 2) if importo else None, "nota": nota})

        for b in self.mag.conti.sp.bollette():
            if b["scadenza"] and not (b["spesa_id"] and self.mag.db.one("SELECT 1 x FROM spese WHERE id = ? AND doppione_di IS NOT NULL", (b["spesa_id"],))):
                aggiungi(b["scadenza"], f"Bolletta {b['fornitore']}", "bolletta", "🧾", b["importo"], None if b["confermata"] else "da confermare")
        for r in self.mag.conti.sp.ricorrenti():
            aggiungi(r["prossima"], r["nome"], "ricorrente", "🔁", r["importo"])
        for g in self.mag.beni.garanzie():
            if not g["archiviata"]:
                aggiungi(g["scade"], f"Garanzia {g['oggetto']}", "garanzia", "🛡️")
        return sorted(voci, key=lambda v: v["data"])

    async def ai(self, nome, istruzioni, allegato=None):
        payload = {"task_name": nome, "instructions": istruzioni}
        if allegato:
            payload["attachments"] = [allegato]
        if self.opt.get("ai_task_entity"):
            payload["entity_id"] = self.opt["ai_task_entity"]
        if not self.mag.ha.enabled:
            raise ApiError(503, "Serve l'assistente AI di Home Assistant (Google Gemini).")
        try:
            res = await self.mag.ha.call_service("ai_task", "generate_data", payload, return_response=True)
        except Exception as e:
            raise ApiError(503, f"L'assistente AI non risponde ({str(e)[:120]}). Collega Google Gemini in Home Assistant.")
        try:
            return estrai_json(((res or {}).get("service_response") or {}).get("data"))
        except Exception:
            raise ApiError(502, "L'assistente ha risposto in un formato inatteso: riprova.")

    # ================= scontrino → magazzino =================
    def abbina(self, descrizione, prodotti):
        """Trova il prodotto di casa per una riga di scontrino: prima gli abbinamenti già confermati, poi le parole in comune."""
        chiave = norm(descrizione)
        salvato = self.db.kv_get(f"abb:{chiave}")
        if salvato:
            pid = int(salvato["valore"])
            if pid == 0:
                return {"prodotto_id": None, "ignora": True, "sicuro": True}
            if any(p["id"] == pid for p in prodotti):
                return {"prodotto_id": pid, "sicuro": True}
        pr = parole(descrizione)
        migliore, punti = None, 0.0
        for p in prodotti:
            pp = parole(f"{p['nome']} {p.get('marca') or ''} {p.get('nome_lista') or ''}")
            if not pp or not pr:
                continue
            comuni = len(pr & pp)
            if not comuni:
                continue
            s = comuni / len(pr | pp) + (0.3 if norm(p["nome"]).split()[0][:5] in chiave else 0)
            if s > punti:
                migliore, punti = p, s
        if migliore and punti >= 0.34:
            return {"prodotto_id": migliore["id"], "sicuro": punti >= 0.6}
        return {"prodotto_id": None, "sicuro": False}

    def proposta_righe(self, righe):
        prodotti = self.db.prodotti()
        magazzini = {m["nome"]: m["id"] for m in self.db.magazzini()}
        out = []
        for r in righe:
            desc = str(r.get("descrizione") or "").strip()
            if not desc:
                continue
            q = num(r.get("quantita")) or 1
            prezzo = num(r.get("prezzo"))
            if prezzo is not None and prezzo <= 0:
                continue  # sconti e resi non si caricano
            a = self.abbina(desc, prodotti)
            mag_suggerito = magazzini.get(str(r.get("magazzino") or ""), None)
            out.append({"descrizione": desc[:80], "quantita": q, "prezzo_totale": prezzo,
                        "prezzo_unit": round(prezzo / q, 3) if prezzo and q else None,
                        "prodotto_id": a["prodotto_id"], "sicuro": a["sicuro"], "ignora": a.get("ignora", False) or bool(r.get("non_casa")) or bool(r.get("garanzia")),
                        "nome_nuovo": (r.get("nome") or desc).strip()[:60], "magazzino_id": mag_suggerito,
                        "scadenza_giorni": int(r["scadenza_giorni"]) if str(r.get("scadenza_giorni") or "").isdigit() else None,
                        "garanzia": bool(r.get("garanzia"))})
        return out

    def istruzioni_righe(self):
        mags = ", ".join(m["nome"] for m in self.db.magazzini())
        return (', "righe":[{"descrizione":"testo della riga come stampato","nome":"nome comune del prodotto, es. Latte intero",'
                '"quantita":1,"prezzo":1.29,"magazzino":"uno tra: ' + mags + '","scadenza_giorni":null,"non_casa":false,"garanzia":false}]. '
                "righe = ogni prodotto comprato (una riga per articolo, quantita = pezzi, prezzo = totale della riga dopo gli sconti). "
                "Non mettere sconti, buoni, sacchetti o totali tra le righe. scadenza_giorni solo per freschi (es. latte 7, carne 3), altrimenti null. "
                "non_casa = true per cose che non si tengono in dispensa (es. bar, ristorante, carburante). "
                "garanzia = true per elettrodomestici, elettronica, attrezzi e mobili (oggetti con garanzia), false per cibo e consumabili.")

    def carica_righe(self, sid, righe):
        """Carica in magazzino le righe confermate e ricorda gli abbinamenti."""
        caricati, creati, garanzie = 0, 0, 0
        oggi = date.today()
        spesa = self.db.one("SELECT * FROM spese WHERE id = ?", (sid,)) if sid else None
        for r in righe:
            if r.get("garanzia") and not r.get("ignora_garanzia"):
                self.mag.beni.salva_garanzia(None, {"oggetto": (r.get("nome_nuovo") or r.get("descrizione") or "")[:80],
                                                    "acquisto": (spesa or {}).get("data") or oggi.isoformat(),
                                                    "negozio": (spesa or {}).get("esercente") or (spesa or {}).get("descrizione"),
                                                    "prezzo": r.get("prezzo_totale"), "spesa_id": sid, "mesi": 24})
                garanzie += 1
        for r in righe:
            if not r.get("ignora") and not r.get("prodotto_id") and (num(r.get("quantita")) or 0) > 0:
                if not (r.get("nome_nuovo") or r.get("descrizione") or "").strip() or not r.get("magazzino_id"):
                    raise ApiError(400, f"Scegli magazzino e nome per «{r.get('descrizione')}»")
        for r in righe:
            desc = norm(r.get("descrizione"))
            if r.get("ignora"):
                if desc:
                    self.db.kv_set(f"abb:{desc}", "0")
                continue
            q = num(r.get("quantita"))
            if not q or q <= 0:
                continue
            pid = int(r["prodotto_id"]) if r.get("prodotto_id") else None
            if not pid:
                nome = (r.get("nome_nuovo") or r.get("descrizione") or "").strip()[:60]
                pid = self.db.crea_prodotto({"nome": nome, "magazzino_id": int(r["magazzino_id"]), "unita": "pz", "scorta_min": 0})
                creati += 1
            gg = r.get("scadenza_giorni")
            scad = (oggi + timedelta(days=int(gg))).isoformat() if str(gg or "").isdigit() and int(gg) > 0 else None
            pu = num(r.get("prezzo_unit"))
            self.db.carica(pid, q, scad, "spesa", pu if pu and pu > 0 else None)
            if desc:
                self.db.kv_set(f"abb:{desc}", str(pid))
            caricati += 1
        if sid:
            self.db.kv_set(f"scontrino_caricato:{sid}", datetime.now().isoformat(timespec="minutes"))
        return {"caricati": caricati, "creati": creati, "garanzie": garanzie}

    # ================= menu della settimana =================
    async def asilo_settimana(self):
        st = await self.mag.ha.get_state("sensor.asilo_menu_settimana")
        return ((st or {}).get("attributes") or {}).get("giorni") or {}

    async def genera_menu(self):
        oggi = date.today()
        inizio = oggi + timedelta(days=(7 - oggi.weekday()) % 7 or 7) if oggi.weekday() == 6 else oggi + timedelta(days=1)
        giorni = [inizio + timedelta(days=i) for i in range(7)]
        asilo = await self.asilo_settimana()
        prodotti = [p for p in self.db.prodotti() if p["giacenza"] > 0 and p["magazzino"] in ("Frigo", "Congelatore", "Dispensa")]
        scad = self.db.lotti_in_scadenza(oggi + timedelta(days=7), solo_deperibili=True)
        righe_giorni = []
        for d in giorni:
            pranzo = asilo.get(d.isoformat())
            righe_giorni.append(f"- {GIORNI[d.weekday()]} {d.day}/{d.month}" + (f" (a pranzo all'asilo i bambini mangiano: {pranzo})" if pranzo else ""))
        istruzioni = (
            f"Sei un cuoco di casa italiano. Prepara le 7 cene della settimana per una famiglia di {self.opt['persone']} persone con due bambini piccoli.\n"
            "Giorni:\n" + "\n".join(righe_giorni) + "\n"
            "Da usare per primi (scadono presto): " + ("; ".join(f"{l['nome']} entro il {l['scadenza']}" for l in scad) or "niente") + ".\n"
            f"In casa ci sono: {', '.join(p['nome'] for p in prodotti[:80]) or 'poco'}.\n"
            f"Attrezzatura: {self.opt['attrezzature']}.\n"
            "Regole: la cena non ripete il piatto principale del pranzo dell'asilo dello stesso giorno (se mangiano pasta, la sera niente pasta); "
            "piatti semplici, adatti ai bambini, vari nella settimana (pesce almeno una volta, legumi almeno una volta); "
            "consuma prima ciò che scade.\n"
            'Rispondi SOLO con JSON: {"cene":[{"data":"AAAA-MM-GG","piatto":"...","note":"breve","usa":["ingredienti di casa"],'
            '"da_comprare":["ingredienti che mancano, nome semplice da lista della spesa"]}]}')
        dati = await self.ai("Menu della settimana Magazzino Casa", istruzioni)
        cene = [c for c in dati.get("cene") or [] if c.get("piatto")][:7]
        if not cene:
            raise ApiError(502, "L'assistente non ha proposto le cene: riprova.")
        menu = {"creato": datetime.now().isoformat(timespec="minutes"), "dal": giorni[0].isoformat(), "al": giorni[-1].isoformat(),
                "cene": cene, "asilo": {k: v for k, v in asilo.items() if giorni[0].isoformat() <= k <= giorni[-1].isoformat()}}
        self.db.kv_set("menu_settimana", json.dumps(menu, ensure_ascii=False))
        return menu

    def menu(self):
        r = self.db.kv_get("menu_settimana")
        return json.loads(r["valore"]) if r else None

    def da_comprare(self):
        m = self.menu()
        if not m:
            return []
        visti, out = set(), []
        for c in m["cene"]:
            if (c.get("data") or "") < date.today().isoformat():
                continue
            for x in c.get("da_comprare") or []:
                k = norm(x)
                if k and k not in visti:
                    visti.add(k)
                    out.append(str(x).strip())
        return out

    async def notifica_menu(self):
        try:
            m = await self.genera_menu()
        except ApiError as e:
            log.warning("Menu della settimana non generato: %s", e.messaggio)
            return
        righe = [f"{GIORNI[date.fromisoformat(c['data']).weekday()][:3].capitalize()}: {c['piatto']}"
                 for c in m["cene"] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(c.get("data")))]
        mancano = self.da_comprare()
        await self.mag.notifica("🍽️ Le cene della settimana", "\n".join(righe) + (f"\nDa comprare: {len(mancano)} cose" if mancano else ""),
                                tag="mag_menu", gruppo="ricette",
                                azioni=[{"action": "MAGMENU_SPESA", "title": "Aggiungi alla spesa"}] if mancano else None)

    # ================= energia in più =================
    async def _valore(self, entita):
        if not entita:
            return None
        st = await self.mag.ha.get_state(entita)
        return num((st or {}).get("state"))

    async def controlla_surplus(self):
        rete_e = self.opt.get("sensore_potenza_rete")
        if not rete_e:
            return
        adesso = datetime.now()
        giorno = adesso.date().isoformat()
        if not 8 <= adesso.hour < 18 or self.db.avviso_inviato(f"surplus:{giorno}"):
            return
        rete = await self._valore(rete_e)
        batt = await self._valore(self.opt.get("sensore_batteria"))
        soglia_w = float(self.opt.get("soglia_surplus_w") or 1500)
        soglia_b = float(self.opt.get("soglia_batteria") or 90)
        ok = rete is not None and rete >= soglia_w and (batt is None or batt >= soglia_b)
        self._surplus_visto = self._surplus_visto + 1 if ok else 0
        if self._surplus_visto >= 2:
            self.db.segna_avviso(f"surplus:{giorno}")
            self._surplus_visto = 0
            testo = f"Stai cedendo alla rete circa {rete / 1000:.1f} kW".replace(".", ",")
            testo += (f" con la batteria al {batt:.0f}%" if batt is not None else "") + ": è un buon momento per lavatrice, lavastoviglie o asciugatrice."
            await self.mag.notifica("☀️ Sole in più adesso", testo, tag="mag_surplus", gruppo="energia")

    # ================= previsione di fine mese =================
    def previsione(self):
        sp = self.mag.conti.sp
        oggi = date.today()
        fine = date(oggi.year, oggi.month, calendar.monthrange(oggi.year, oggi.month)[1])
        conti = []
        for imp in self.db.q("SELECT i.* FROM importazioni i JOIN (SELECT chi, MAX(saldo_data) AS d FROM importazioni "
                             "WHERE tipo = 'cassa_rurale' AND saldo IS NOT NULL GROUP BY chi) u ON u.chi = i.chi AND u.d = i.saldo_data "
                             "WHERE i.tipo = 'cassa_rurale' AND i.saldo IS NOT NULL GROUP BY i.chi"):
            chi, dal = imp["chi"], date.fromisoformat(imp["saldo_data"])
            giorni = max(0, (fine - dal).days)
            inizio90 = (dal - timedelta(days=90)).isoformat()
            uscite = [s for s in sp.tra(inizio90, dal.isoformat(), chi) if sp.conta(s)]
            uscite_tot = sum(s["importo"] for s in uscite)
            primo = min((s["data"] for s in uscite), default=dal.isoformat())
            giorni_dati = max(30, (dal - date.fromisoformat(primo)).days + 1)
            al_giorno = uscite_tot / giorni_dati
            entrate = [s for s in sp.tra(inizio90, dal.isoformat(), chi) if sp.entrata_valida(s)]
            per_mese = {}
            for e in entrate:
                per_mese.setdefault(e["data"][:7], []).append(e)
            mesi_pieni = [m for m in per_mese if m < dal.strftime("%Y-%m")] or list(per_mese)
            media_mese = sum(sum(x["importo"] for x in per_mese[m]) for m in mesi_pieni) / len(mesi_pieni) if mesi_pieni else 0
            giorno_stip = int(statistics.median([int(max(per_mese[m], key=lambda x: x["importo"])["data"][8:10]) for m in mesi_pieni])) if mesi_pieni else 27
            attese = 0.0
            d = date(dal.year, dal.month, 1)
            while d <= fine:
                g = date(d.year, d.month, min(giorno_stip, calendar.monthrange(d.year, d.month)[1]))
                if dal < g <= fine:
                    attese += media_mese
                d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
            previsto = imp["saldo"] + attese - al_giorno * giorni
            conti.append({"chi": chi, "saldo": round(imp["saldo"], 2), "saldo_data": imp["saldo_data"], "entrate_attese": round(attese, 2),
                          "uscite_attese": round(al_giorno * giorni, 2), "al_giorno": round(al_giorno, 2), "previsto": round(previsto, 2),
                          "giorni": giorni, "vecchio": (oggi - dal).days > 35})
        in_arrivo = [r for r in sp.ricorrenti() if r["giorni"] is not None and 0 <= r["giorni"] <= (fine - oggi).days and not r.get("entrata")]
        return {"fine_mese": fine.isoformat(), "conti": conti,
                "totale_previsto": round(sum(c["previsto"] for c in conti), 2) if conti else None,
                "ricorrenti": [{"nome": r["nome"], "importo": r["importo"], "data": r["prossima"], "icona": r.get("icona")} for r in in_arrivo]}

    # ================= riepilogo della giornata (voce e Echo Show) =================
    async def frase_giornata(self, r=None):
        r = r or self.mag.riepilogo()
        pezzi = []
        st = await self.mag.ha.get_state("sensor.asilo_menu_oggi")
        frase_asilo = ((st or {}).get("attributes") or {}).get("frase")
        if frase_asilo:
            pezzi.append(frase_asilo.rstrip(".") + ".")
        dosi = [d for d in self.mag.salute.terapie.oggi() if d["stato"] == "attesa"]
        if dosi:
            pezzi.append("Terapie di oggi: " + "; ".join(
                f"{'' if d['persona'] == 'Adulto' else d['persona'] + ', '}{d['farmaco']} alle {d['previsto'][11:16]}" for d in dosi[:4]) + ".")
        if r["scad"]:
            pezzi.append("Scadono presto: " + ", ".join(dict.fromkeys(l["nome"] for l in r["scad"][:5])) + ".")
        if r["prom"]:
            pezzi.append("Da fare: " + ", ".join(x["nome"] for x in r["prom"][:4]) + ".")
        if r["sotto"]:
            pezzi.append("Mancano: " + ", ".join(p["nome"] for p in r["sotto"][:5]) + ".")
        st = await self.mag.ha.get_state("sensor.famiglia_scadenze")
        fam = ((st or {}).get("attributes") or {}).get("frase")
        if fam and "nessuna" not in fam.lower():
            pezzi.append(fam.rstrip(".") + ".")
        farm = self.mag.salute.ultima_di_turno
        if farm:
            pezzi.append(f"Farmacia di turno: {farm['nome']} a {farm['comune']}.")
        return " ".join(pezzi) or "Oggi niente di particolare in casa."


# ================= salute dell'impianto =================
UNITA_KWH = {"wh": 0.001, "kwh": 1.0, "mwh": 1000.0}


class Impianto:
    """Controlli serali e notturni: fotovoltaico contro la previsione, batteria, pompa del pozzo."""

    def __init__(self, mag):
        self.mag = mag
        self.db = mag.db
        self.opt = mag.opt

    def _storia(self, chiave, giorni=21):
        r = self.db.kv_get(chiave)
        return json.loads(r["valore"]) if r else {}

    def _salva_storia(self, chiave, storia, giorni=30):
        tieni = dict(sorted(storia.items())[-giorni:])
        self.db.kv_set(chiave, json.dumps(tieni))

    async def _kwh_oggi(self, entita):
        st = await self.mag.ha.get_state(entita)
        unita = str(((st or {}).get("attributes") or {}).get("unit_of_measurement") or "kWh").lower()
        inizio = datetime.combine(date.today(), datetime.min.time()).astimezone()
        righe = await self.mag.ha.variazione(entita, inizio.isoformat(), datetime.now().astimezone().isoformat(), "hour")
        return sum(x["valore"] for x in righe) * UNITA_KWH.get(unita, 1.0)

    async def stato(self, entita):
        st = await self.mag.ha.get_state(entita)
        return num((st or {}).get("state"))

    def coppie_fv(self):
        out = []
        for pezzo in str(self.opt.get("fv_confronto") or "").split(","):
            if ">" in pezzo:
                prod, prev = (x.strip() for x in pezzo.split(">", 1))
                if prod and prev:
                    out.append((prod, prev))
        return out

    async def controllo_serale(self):
        """Alle 21: rendimento di ogni impianto contro Forecast.Solar e carica massima della batteria."""
        oggi = date.today().isoformat()
        soglia = float(self.opt.get("soglia_rendimento_fv") or 70) / 100
        prev_tot = 0.0
        for prod, prev in self.coppie_fv():
            try:
                reale = await self._kwh_oggi(prod)
            except Exception as e:
                log.info("Produzione %s non letta: %s", prod, e)
                continue
            atteso = await self.stato(prev)
            if atteso is None:
                continue
            prev_tot += atteso
            chiave = f"fv_storia:{prod}"
            storia = self._storia(chiave)
            storia[oggi] = [round(reale, 2), round(atteso, 2)]
            self._salva_storia(chiave, storia)
            giorni_validi = [(d, r, a) for d, (r, a) in sorted(storia.items())[-3:] if a >= 2]
            if len(giorni_validi) == 3 and all(r < a * soglia for _, r, a in giorni_validi) and not self.db.avviso_inviato(f"fv_basso:{prod}:{oggi[:7]}"):
                if not any(self.db.avviso_inviato(f"fv_basso:{prod}:{(date.today() - timedelta(days=i)).isoformat()}") for i in range(7)):
                    self.db.segna_avviso(f"fv_basso:{prod}:{oggi}")
                    nome = (await self.mag.ha.get_state(prod) or {}).get("attributes", {}).get("friendly_name", prod)
                    media = sum(r / a for _, r, a in giorni_validi) / 3 * 100
                    await self.mag.notifica("☀️ Il fotovoltaico rende poco",
                                            f"{nome}: negli ultimi 3 giorni ha prodotto in media il {media:.0f}% del previsto. "
                                            "Controlla pannelli (sporco, ombre) e inverter.", tag="mag_fv", gruppo="energia")
        batt_e = self.opt.get("sensore_batteria")
        if batt_e:
            massimo = self.db.kv_get(f"batt_max:{oggi}")
            mx = float(massimo["valore"]) if massimo else None
            if mx is not None and prev_tot >= 8 and mx < float(self.opt.get("batteria_minima_giorno") or 30) \
                    and not self.db.avviso_inviato(f"batt_bassa:{oggi}"):
                self.db.segna_avviso(f"batt_bassa:{oggi}")
                await self.mag.notifica("🔋 La batteria non si è caricata",
                                        f"Oggi era prevista una buona produzione ({prev_tot:.0f} kWh) ma la batteria è arrivata al massimo al {mx:.0f}%. "
                                        "Controlla l'inverter Huawei o le impostazioni di carica.", tag="mag_batt", gruppo="energia")

    async def campiona(self):
        """Ogni 5 minuti: carica massima della batteria e accensioni della pompa."""
        oggi = date.today().isoformat()
        batt_e = self.opt.get("sensore_batteria")
        if batt_e:
            v = await self.stato(batt_e)
            if v is not None:
                r = self.db.kv_get(f"batt_max:{oggi}")
                if not r or v > float(r["valore"]):
                    self.db.kv_set(f"batt_max:{oggi}", str(v))
        acc_e = self.opt.get("sensore_pozzo_accensioni_ora")
        soglia = int(self.opt.get("soglia_accensioni_ora") or 15)
        if acc_e:
            v = await self.stato(acc_e)
            ora_k = datetime.now().strftime("%Y-%m-%dT%H")
            recente = any(self.db.avviso_inviato(f"pozzo_acc:{(datetime.now() - timedelta(hours=h)).strftime('%Y-%m-%dT%H')}") for h in range(6))
            if v is not None and v >= soglia and not recente:
                self.db.segna_avviso(f"pozzo_acc:{ora_k}")
                await self.mag.notifica("💧 Pompa del pozzo: troppe accensioni",
                                        f"{v:.0f} accensioni nell'ultima ora. Può essere una perdita, un rubinetto aperto o un problema all'autoclave/vaso d'espansione.",
                                        tag="mag_pozzo", gruppo="energia")

    async def controllo_notte(self):
        """Alle 5: energia della pompa dell'acqua di casa tra l'1 e le 5, confrontata con le notti precedenti."""
        ent = self.opt.get("sensore_pozzo_energia")
        if not ent:
            return
        oggi = date.today()
        inizio = datetime.combine(oggi, datetime.min.time()).replace(hour=1).astimezone()
        fine = inizio.replace(hour=5)
        try:
            st = await self.mag.ha.get_state(ent)
            unita = str(((st or {}).get("attributes") or {}).get("unit_of_measurement") or "kWh").lower()
            righe = await self.mag.ha.variazione(ent, inizio.isoformat(), fine.isoformat(), "hour")
        except Exception as e:
            log.info("Pozzo non letto: %s", e)
            return
        kwh = sum(x["valore"] for x in righe) * UNITA_KWH.get(unita, 1.0)
        storia = self._storia("pozzo_notti")
        precedenti = [v for _, v in sorted(storia.items())[-14:]]
        storia[oggi.isoformat()] = round(kwh, 4)
        self._salva_storia("pozzo_notti", storia)
        if len(precedenti) < 5:
            return
        base = statistics.median(precedenti)
        soglia = max(float(self.opt.get("pozzo_notte_kwh") or 0.05), base * 3)
        if kwh > soglia and not self.db.avviso_inviato(f"pozzo_notte:{oggi.isoformat()}"):
            self.db.segna_avviso(f"pozzo_notte:{oggi.isoformat()}")
            await self.mag.notifica("💧 La pompa del pozzo ha lavorato di notte",
                                    f"Tra l'1 e le 5 ha consumato {kwh * 1000:.0f} Wh (di solito {base * 1000:.0f} Wh). "
                                    "Se nessuno ha usato acqua, controlla perdite, scarichi del WC e irrigazione.", tag="mag_pozzo_notte", gruppo="energia")

    async def riepilogo(self):
        out = {"fv": [], "batteria_max_oggi": None, "pozzo_notti": self._storia("pozzo_notti")}
        for prod, prev in self.coppie_fv():
            st = await self.mag.ha.get_state(prod)
            out["fv"].append({"sensore": prod, "nome": ((st or {}).get("attributes") or {}).get("friendly_name", prod),
                              "storia": self._storia(f"fv_storia:{prod}")})
        r = self.db.kv_get(f"batt_max:{date.today().isoformat()}")
        out["batteria_max_oggi"] = float(r["valore"]) if r else None
        return out
