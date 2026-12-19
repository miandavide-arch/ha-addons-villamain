"""Spese di casa: movimenti, categorie, regole automatiche, budget, ricorrenti, bollette, saldo tra persone."""
import hashlib
import re
import unicodedata
from datetime import date, datetime, timedelta

CATEGORIE_DEFAULT = [
    # nome, icona, colore, detraibile, esclusa dai totali
    ("Spesa alimentare", "🛒", "#9bb07f", 0, 0),
    ("Luce e gas", "💡", "#d29b36", 0, 0),
    ("Acqua", "💧", "#6f93a8", 0, 0),
    ("Telefono e internet", "📶", "#8fa9c4", 0, 0),
    ("Casa e manutenzione", "🔧", "#c9a26b", 1, 0),
    ("Mobili e arredo", "🛋️", "#b8957a", 0, 0),
    ("Acquisti online", "📦", "#d4a373", 0, 0),
    ("Auto e trasporti", "🚗", "#7f9f6a", 0, 0),
    ("Bambini e scuola", "🧸", "#e09f7d", 1, 0),
    ("Babysitter", "👩‍🍼", "#c79a9a", 0, 0),
    ("Salute", "💊", "#c4704f", 1, 0),
    ("Gatti", "🐱", "#b48fb0", 0, 0),
    ("Abbonamenti", "🔁", "#a3a380", 0, 0),
    ("Assicurazioni", "🛡️", "#7fa7a0", 1, 0),
    ("Svago e ristoranti", "🍕", "#e3b55a", 0, 0),
    ("Tasse e imposte", "🧾", "#8c8577", 0, 0),
    ("Banca e commissioni", "🏦", "#9a958a", 0, 0),
    ("Contanti", "💶", "#b8b2a7", 0, 0),
    ("Altro", "📎", "#b8b2a7", 0, 0),
    ("Da controllare", "❓", "#c4704f", 0, 0),
    ("Carta di credito", "💳", "#9a958a", 0, 0),
    ("Trasferimenti tra noi", "🔄", "#9a958a", 0, 1),
]
# categorie di entrata: nome, icona, colore
CATEGORIE_ENTRATA = [
    ("Stipendio", "💼", "#7f9a74"),
    ("Straordinari", "⏱️", "#9bb07f"),
    ("Entrate extra", "✨", "#d29b36"),
]
REGOLE_ENTRATA = [
    (r"straordinar", "Straordinari"),
    (r"accredito emolumenti|stipendio|emolumenti|retribuz|cedolino", "Stipendio"),
]

REGOLE_DEFAULT = [
    # prima i movimenti "tecnici", poi gli esercenti
    (r"addebito nexi|nexi s\.p\.a", "Carta di credito"),
    (r"prelevamento|prelievo|\batm\b", "Contanti"),
    (r"imposta di bollo|recupero spese|commission|canone|competenze|spese tenuta", "Banca e commissioni"),
    (r"\bf24\b|delega unificata|agenzia (delle )?entrate|\btari\b|\bimu\b|bollo auto|pagopa", "Tasse e imposte"),
    (r"\bcoop\b|conad|despar|eurospin|lidl|discou|esselunga|supermercat|\baldi\b|penny|famila|carrefour|interspar|\bpam\b|tigota|ipermercat|alimentari|panific|macelleri", "Spesa alimentare"),
    (r"energyme|\benel\b|\bhera\b|edison|\ba2a\b|\biren\b|plenitude|sorgenia|octopus|acegas|\bestra\b|illumia|engie", "Luce e gas"),
    (r"\bcafc\b|acquedott", "Acqua"),
    (r"\bwind\b|wind tre|vodafone|\btim\b|iliad|fastweb|\bho\.|eolo|kena", "Telefono e internet"),
    (r"unipolmove|telepass|autostrad|\bq8\b|\besso\b|tamoil|ionity|enel x|free to x|ewiva|be charge|parcheggi|trenitalia|\bitalo\b|ryanair|easyjet", "Auto e trasporti"),
    (r"anthropic|netflix|spotify|disney|apple\.com|google one|youtube|amazon prime|primevideo|dazn|now tv|icloud", "Abbonamenti"),
    (r"amazon|amzn|ebay|zalando|temu|aliexpress|shein", "Acquisti online"),
    (r"ikea|mondo convenienza|maison du monde|poltrone|arredament|mobilific", "Mobili e arredo"),
    (r"termoidraul|idraulic|elettricist|leroy|brico|\bobi\b|ferrament|edilizia|serrament", "Casa e manutenzione"),
    (r"farmaci|parafarm|ospedal|\basl\b|asufc|dentist|medic|ottic|ticket sanit", "Salute"),
    (r"arcaplanet|zooplus|veterinar|maxi zoo|isola dei tesori", "Gatti"),
    (r"assicuraz|allianz|generali|unipolsai|reale mutua|cattolica|\baxa\b|zurich|vittoria ass", "Assicurazioni"),
    (r"scuola|asilo|mensa|libreri|giocattol|toys|prenatal|chicco", "Bambini e scuola"),
    (r"ristorant|pizzer|trattori|osteria|\bbar\b|gelater|cinema|mcdonald|burger", "Svago e ristoranti"),
    (r"paypal|satispay", "Da controllare"),
]


def ora():
    return datetime.now().isoformat(timespec="seconds")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def chiave_esercente(descrizione: str) -> str:
    """Parte significativa della descrizione, per imparare le categorie (es. 'paypal saracin1925')."""
    t = norm(descrizione)
    t = re.sub(r"\b(disposizioni di bonifico|r\.i\.d\. / s\.d\.d\.|cred\.|a fav:|pag\. :|id\.mandato|iban:.*|rif\..*)", " ", t)
    t = re.sub(r"[^a-z ]+", " ", t)
    parole = [p for p in t.split() if len(p) > 2][:3]
    return " ".join(parole)


SCHEMA = """
CREATE TABLE IF NOT EXISTS categorie_spesa(
  id INTEGER PRIMARY KEY, nome TEXT UNIQUE NOT NULL, icona TEXT, colore TEXT,
  budget REAL, detraibile INTEGER NOT NULL DEFAULT 0, esclusa INTEGER NOT NULL DEFAULT 0, ordine INTEGER DEFAULT 0,
  tipo TEXT NOT NULL DEFAULT 'uscita'
);
CREATE TABLE IF NOT EXISTS spese(
  id INTEGER PRIMARY KEY,
  data TEXT NOT NULL,
  importo REAL NOT NULL,
  descrizione TEXT NOT NULL,
  categoria_id INTEGER REFERENCES categorie_spesa(id) ON DELETE SET NULL,
  chi TEXT,
  fonte TEXT NOT NULL DEFAULT 'manuale',
  rif TEXT UNIQUE,
  entrata INTEGER NOT NULL DEFAULT 0,
  esclusa INTEGER NOT NULL DEFAULT 0,
  doppione_di INTEGER REFERENCES spese(id) ON DELETE SET NULL,
  detraibile INTEGER,
  nota TEXT,
  allegato TEXT,
  creato TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_spese_data ON spese(data);
CREATE INDEX IF NOT EXISTS ix_spese_categoria ON spese(categoria_id);
CREATE INDEX IF NOT EXISTS ix_spese_fonte ON spese(fonte, entrata);
CREATE TABLE IF NOT EXISTS regole_spesa(
  id INTEGER PRIMARY KEY, chiave TEXT UNIQUE NOT NULL, categoria_id INTEGER NOT NULL REFERENCES categorie_spesa(id) ON DELETE CASCADE, creato TEXT
);
CREATE TABLE IF NOT EXISTS ricorrenti(
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, importo REAL, ogni_mesi INTEGER NOT NULL DEFAULT 1,
  prossima TEXT, categoria_id INTEGER REFERENCES categorie_spesa(id) ON DELETE SET NULL,
  parole TEXT, avviso_giorni INTEGER NOT NULL DEFAULT 7, attivo INTEGER NOT NULL DEFAULT 1, nota TEXT
);
CREATE TABLE IF NOT EXISTS bollette(
  id INTEGER PRIMARY KEY, fornitore TEXT, tipo TEXT, importo REAL, scadenza TEXT,
  periodo_dal TEXT, periodo_al TEXT, kwh REAL, smc REAL, spesa_id INTEGER REFERENCES spese(id) ON DELETE SET NULL,
  chi TEXT, oggetto TEXT, creato TEXT NOT NULL, confermata INTEGER NOT NULL DEFAULT 1, rif TEXT
);
CREATE TABLE IF NOT EXISTS importazioni(
  id INTEGER PRIMARY KEY, tipo TEXT, intestatario TEXT, chi TEXT, nuovi INTEGER, doppi INTEGER, data TEXT
);
"""


class Spese:
    def __init__(self, store, persone):
        self.s = store
        self.persone = persone
        store.cx.executescript(SCHEMA)
        colonne = {r["name"] for r in store.q("PRAGMA table_info(categorie_spesa)")}
        if "tipo" not in colonne:
            store.x("ALTER TABLE categorie_spesa ADD COLUMN tipo TEXT NOT NULL DEFAULT 'uscita'")
        col_imp = {r["name"] for r in store.q("PRAGMA table_info(importazioni)")}
        if "saldo" not in col_imp:
            store.x("ALTER TABLE importazioni ADD COLUMN saldo REAL")
            store.x("ALTER TABLE importazioni ADD COLUMN saldo_data TEXT")
        col_bol = {r["name"] for r in store.q("PRAGMA table_info(bollette)")}
        if "confermata" not in col_bol:
            store.x("ALTER TABLE bollette ADD COLUMN confermata INTEGER NOT NULL DEFAULT 1")
            store.x("ALTER TABLE bollette ADD COLUMN rif TEXT")
        if not store.one("SELECT id FROM categorie_spesa LIMIT 1"):
            for i, (nome, icona, colore, detr, escl) in enumerate(CATEGORIE_DEFAULT):
                store.x("INSERT INTO categorie_spesa(nome, icona, colore, detraibile, esclusa, ordine) VALUES (?,?,?,?,?,?)",
                        (nome, icona, colore, detr, escl, i))
        for i, (nome, icona, colore) in enumerate(CATEGORIE_ENTRATA):
            if not store.one("SELECT id FROM categorie_spesa WHERE nome = ?", (nome,)):
                store.x("INSERT INTO categorie_spesa(nome, icona, colore, tipo, ordine) VALUES (?,?,?,'entrata',?)", (nome, icona, colore, 100 + i))

    # --- categorie --------------------------------------------------------
    def categorie(self):
        return self.s.q("SELECT * FROM categorie_spesa ORDER BY ordine, nome")

    def cat_id(self, nome):
        r = self.s.one("SELECT id FROM categorie_spesa WHERE nome = ?", (nome,))
        return r["id"] if r else None

    def salva_categoria(self, cid, dati):
        campi = [c for c in ("nome", "icona", "colore", "budget", "detraibile", "esclusa") if c in dati]
        if cid:
            self.s.x("UPDATE categorie_spesa SET %s WHERE id = ?" % ",".join(f"{c}=?" for c in campi),
                     tuple(dati[c] for c in campi) + (cid,))
            return cid
        ordine = (self.s.one("SELECT MAX(ordine) m FROM categorie_spesa") or {}).get("m") or 0
        return self.s.x("INSERT INTO categorie_spesa(%s, ordine) VALUES (%s, ?)" % (",".join(campi), ",".join("?" * len(campi))),
                        tuple(dati[c] for c in campi) + (ordine + 1,)).lastrowid

    # --- categorizzazione -------------------------------------------------
    def indovina_categoria(self, descrizione, entrata=False):
        chiave = chiave_esercente(descrizione)
        if chiave:
            r = self.s.one("SELECT categoria_id FROM regole_spesa WHERE chiave = ?", (chiave,))
            if r:
                return r["categoria_id"]
        t = norm(descrizione)
        nomi = [n.lower() for n in self.persone]
        if re.search(r"bonifico|giroconto", t) and any(n in t for n in nomi):
            return self.cat_id("Trasferimenti tra noi")
        if entrata:
            for pattern, cat in REGOLE_ENTRATA:
                if re.search(pattern, t):
                    return self.cat_id(cat)
            return self.cat_id("Entrate extra")
        for pattern, cat in REGOLE_DEFAULT:
            if re.search(pattern, t):
                return self.cat_id(cat)
        return self.cat_id("Da controllare")

    def impara(self, spesa_id, categoria_id):
        sp = self.s.one("SELECT descrizione FROM spese WHERE id = ?", (spesa_id,))
        chiave = chiave_esercente(sp["descrizione"]) if sp else None
        n = 0
        if chiave:
            self.s.x("INSERT OR REPLACE INTO regole_spesa(chiave, categoria_id, creato) VALUES (?,?,?)", (chiave, categoria_id, ora()))
            # applica la regola alle altre spese «Da controllare» con lo stesso esercente
            dc = self.cat_id("Da controllare")
            for r in self.s.q("SELECT id, descrizione FROM spese WHERE categoria_id = ? AND id != ?", (dc, spesa_id)):
                if chiave_esercente(r["descrizione"]) == chiave:
                    self.s.x("UPDATE spese SET categoria_id = ? WHERE id = ?", (categoria_id, r["id"]))
                    n += 1
        return n

    # --- spese ------------------------------------------------------------
    def _esclusa_per_categoria(self, cid):
        r = self.s.one("SELECT esclusa FROM categorie_spesa WHERE id = ?", (cid,))
        return bool(r and r["esclusa"])

    def aggiungi(self, data, importo, descrizione, categoria_id=None, chi=None, fonte="manuale", rif=None,
                 entrata=False, nota=None, allegato=None):
        if rif and self.s.one("SELECT id FROM spese WHERE rif = ?", (rif,)):
            return None
        if categoria_id is None:
            categoria_id = self.indovina_categoria(descrizione, entrata)
        return self.s.x(
            "INSERT INTO spese(data, importo, descrizione, categoria_id, chi, fonte, rif, entrata, nota, allegato, creato) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (data, round(importo, 2), descrizione[:300], categoria_id, chi, fonte, rif, 1 if entrata else 0, nota, allegato, ora()),
        ).lastrowid

    def modifica(self, sid, dati):
        campi = [c for c in ("data", "importo", "descrizione", "categoria_id", "chi", "nota", "esclusa", "detraibile") if c in dati]
        if campi:
            self.s.x("UPDATE spese SET %s WHERE id = ?" % ",".join(f"{c}=?" for c in campi), tuple(dati[c] for c in campi) + (sid,))

    def elimina(self, sid):
        self.s.x("DELETE FROM spese WHERE id = ?", (sid,))

    _SEL = ("SELECT sp.*, c.nome AS categoria, c.icona, c.colore, c.esclusa AS cat_esclusa, c.tipo AS cat_tipo, "
            "COALESCE(sp.detraibile, c.detraibile) AS detraibile_eff FROM spese sp LEFT JOIN categorie_spesa c ON c.id = sp.categoria_id")

    def tra(self, dal, al, chi=None):
        sql, args = self._SEL + " WHERE sp.data >= ? AND sp.data <= ?", [dal, al]
        if chi:
            sql += " AND sp.chi = ?"
            args.append(chi)
        return self.s.q(sql, args)

    def lista(self, mese=None, categoria_id=None, da_controllare=False, limite=500):
        sql, args = self._SEL + " WHERE 1=1", []
        if mese:
            sql += " AND substr(sp.data, 1, 7) = ?"
            args.append(mese)
        if categoria_id:
            sql += " AND sp.categoria_id = ?"
            args.append(categoria_id)
        if da_controllare:
            sql += " AND c.nome = 'Da controllare'"
        return self.s.q(sql + " ORDER BY sp.data DESC, sp.id DESC LIMIT ?", args + [limite])

    @staticmethod
    def entrata_valida(sp):
        return bool(sp["entrata"] and sp.get("cat_tipo") == "entrata" and not sp["doppione_di"] and not sp["esclusa"])

    def conta(self, sp):
        """True se la spesa entra nei totali."""
        return not (sp["entrata"] or sp["esclusa"] or sp["cat_esclusa"] or sp["doppione_di"])

    # --- import estratti --------------------------------------------------
    def chi_da_intestatario(self, intestatario):
        if not intestatario:
            return None
        t = norm(intestatario)
        for p in self.persone:
            if norm(p) in t.split():
                return p
        return intestatario.title()

    def importa(self, estratto, chi=None):
        tipo = estratto["tipo"]
        chi = chi or self.chi_da_intestatario(estratto.get("intestatario"))
        nuovi = doppi = 0
        ids = []
        for m in estratto["movimenti"]:
            rif = hashlib.sha1(f"{tipo}|{chi}|{m['data']}|{m['importo']:.2f}|{m['entrata']}|{norm(m['descrizione'])}".encode()).hexdigest()
            sid = self.aggiungi(m["data"], m["importo"], m["descrizione"], chi=chi, fonte=tipo, rif=rif, entrata=m["entrata"])
            if sid:
                nuovi += 1
                ids.append(sid)
            else:
                doppi += 1
        if tipo == "nexi" and estratto.get("addebito") and estratto.get("totale_spese") is not None:
            bollo = round(estratto["addebito"] - estratto["totale_spese"], 2)
            ultima = max((m["data"] for m in estratto["movimenti"]), default=date.today().isoformat())
            if bollo > 0:
                rif = hashlib.sha1(f"nexi-bollo|{chi}|{ultima[:7]}|{bollo}".encode()).hexdigest()
                sid = self.aggiungi(ultima, bollo, "Imposta di bollo carta Nexi", self.cat_id("Banca e commissioni"), chi, "nexi", rif)
                if sid:
                    ids.append(sid)
        self.collega_carta_e_conto()
        self.collega_trasferimenti()
        for sid in ids:
            self.collega_bollette(sid)
            self.aggiorna_ricorrenti(sid)
        saldo_data = max((m["data"] for m in estratto["movimenti"]), default=None) if estratto.get("saldo_finale") is not None else None
        self.s.x("INSERT INTO importazioni(tipo, intestatario, chi, nuovi, doppi, data, saldo, saldo_data) VALUES (?,?,?,?,?,?,?,?)",
                 (tipo, estratto.get("intestatario"), chi, nuovi, doppi, ora(), estratto.get("saldo_finale"), saldo_data))
        return {"tipo": tipo, "chi": chi, "nuovi": nuovi, "doppi": doppi}

    def collega_carta_e_conto(self):
        """L'addebito Nexi sul conto vale quanto il dettaglio della carta: se il dettaglio c'è, l'addebito non si conta."""
        carta = self.cat_id("Carta di credito")
        for a in self.s.q("SELECT * FROM spese WHERE categoria_id = ? AND esclusa = 0 AND fonte = 'cassa_rurale'", (carta,)):
            m = re.search(r"IMP\. E\s*([\d.]+,\d{2})", a["descrizione"])
            atteso = float(m.group(1).replace(".", "").replace(",", ".")) if m else a["importo"]
            d = date.fromisoformat(a["data"])
            dal, al = (d - timedelta(days=50)).isoformat(), (d - timedelta(days=5)).isoformat()
            tot = self.s.one("SELECT ROUND(SUM(importo), 2) t FROM spese WHERE fonte = 'nexi' AND entrata = 0 AND chi IS ? "
                             "AND data BETWEEN ? AND ?", (a["chi"], dal, al))["t"] or 0
            if abs(tot - atteso) < 0.02:
                self.s.x("UPDATE spese SET esclusa = 1, nota = 'Dettaglio importato dall''estratto Nexi' WHERE id = ?", (a["id"],))

    def collega_trasferimenti(self):
        """Un giroconto tra voi compare su entrambi i conti: si tiene quello in uscita."""
        tr = self.cat_id("Trasferimenti tra noi")
        uscite = self.s.q("SELECT * FROM spese WHERE categoria_id = ? AND entrata = 0 AND doppione_di IS NULL", (tr,))
        for e in self.s.q("SELECT * FROM spese WHERE entrata = 1 AND doppione_di IS NULL AND categoria_id IN "
                          "(SELECT id FROM categorie_spesa WHERE tipo = 'entrata' OR id = ?)", (tr,)):
            for u in uscite:
                if abs(u["importo"] - e["importo"]) < 0.01 and u["chi"] != e["chi"] and \
                        abs((date.fromisoformat(u["data"]) - date.fromisoformat(e["data"])).days) <= 3:
                    self.s.x("UPDATE spese SET doppione_di = ?, categoria_id = ? WHERE id = ?", (u["id"], tr, e["id"]))
                    break

    # --- bollette ---------------------------------------------------------
    BOLLETTE_DA_CONFERMARE = 3

    def da_confermare(self, fornitore):
        """Le prime bollette di un fornitore restano in attesa di conferma, poi vanno in automatico."""
        n = self.s.one("SELECT COUNT(*) n FROM bollette WHERE fornitore = ? AND confermata = 1", (fornitore,))["n"]
        return n < self.BOLLETTE_DA_CONFERMARE

    def registra_bolletta(self, fornitore, importo, scadenza, chi, oggetto, tipo=None, periodo_dal=None, periodo_al=None,
                          kwh=None, smc=None, rif=None, in_attesa=False):
        if in_attesa:
            if rif and (self.s.one("SELECT id FROM bollette WHERE rif = ?", (rif,)) or self.s.one("SELECT id FROM spese WHERE rif = ?", (rif,))):
                return None
            return self.s.x("INSERT INTO bollette(fornitore, tipo, importo, scadenza, periodo_dal, periodo_al, kwh, smc, spesa_id, chi, oggetto, creato, confermata, rif) "
                            "VALUES (?,?,?,?,?,?,?,?,NULL,?,?,?,0,?)",
                            (fornitore, tipo, importo, scadenza, periodo_dal, periodo_al, kwh, smc, chi, oggetto, ora(), rif)).lastrowid
        data = scadenza or date.today().isoformat()
        cat = self.indovina_categoria(fornitore)
        if cat == self.cat_id("Da controllare"):
            cat = self.cat_id("Luce e gas") if tipo in ("luce", "gas") else cat
        sid = self.aggiungi(data, importo, f"Bolletta {fornitore}", cat, chi, "mail", rif)
        if not sid:
            return None
        bid = self.s.x("INSERT INTO bollette(fornitore, tipo, importo, scadenza, periodo_dal, periodo_al, kwh, smc, spesa_id, chi, oggetto, creato) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       (fornitore, tipo, importo, scadenza, periodo_dal, periodo_al, kwh, smc, sid, chi, oggetto, ora())).lastrowid
        self.collega_bollette(sid)
        return bid

    def conferma_bolletta(self, bid, importo=None, scadenza=None):
        b = self.s.one("SELECT * FROM bollette WHERE id = ? AND confermata = 0", (bid,))
        if not b:
            return None
        importo = float(importo) if importo not in (None, "") else b["importo"]
        scadenza = scadenza or b["scadenza"]
        data = scadenza or date.today().isoformat()
        cat = self.indovina_categoria(b["fornitore"])
        if cat == self.cat_id("Da controllare"):
            cat = self.cat_id("Luce e gas") if b["tipo"] in ("luce", "gas") else cat
        sid = self.aggiungi(data, importo, f"Bolletta {b['fornitore']}", cat, b["chi"], "mail", b["rif"])
        self.s.x("UPDATE bollette SET importo = ?, scadenza = ?, spesa_id = ?, confermata = 1 WHERE id = ?", (importo, scadenza, sid, bid))
        if sid:
            self.collega_bollette(sid)
        return bid

    def scarta_bolletta(self, bid):
        self.s.x("DELETE FROM bollette WHERE id = ? AND confermata = 0", (bid,))

    def collega_bollette(self, sid):
        """Bolletta arrivata per mail e lo stesso pagamento in banca o in carta: si conta una volta sola (si tiene la banca)."""
        sp = self.s.one("SELECT * FROM spese WHERE id = ?", (sid,))
        if not sp or sp["entrata"] or sp["doppione_di"]:
            return
        if sp["fonte"] == "mail":
            candidati = self.s.q("SELECT * FROM spese WHERE fonte IN ('cassa_rurale','nexi') AND entrata = 0 AND doppione_di IS NULL "
                                 "AND ABS(importo - ?) < 0.05 AND data BETWEEN ? AND ?",
                                 (sp["importo"], (date.fromisoformat(sp["data"]) - timedelta(days=40)).isoformat(),
                                  (date.fromisoformat(sp["data"]) + timedelta(days=15)).isoformat()))
            if candidati:
                self.s.x("UPDATE spese SET doppione_di = ? WHERE id = ?", (candidati[0]["id"], sid))
        else:
            mail = self.s.q("SELECT * FROM spese WHERE fonte = 'mail' AND doppione_di IS NULL AND ABS(importo - ?) < 0.05 "
                            "AND data BETWEEN ? AND ?", (sp["importo"], (date.fromisoformat(sp["data"]) - timedelta(days=15)).isoformat(),
                                                          (date.fromisoformat(sp["data"]) + timedelta(days=40)).isoformat()))
            if mail:
                self.s.x("UPDATE spese SET doppione_di = ? WHERE id = ?", (sid, mail[0]["id"]))
                self.s.x("UPDATE spese SET categoria_id = ? WHERE id = ?", (mail[0]["categoria_id"], sid))

    def bollette(self):
        return self.s.q("SELECT * FROM bollette ORDER BY COALESCE(periodo_al, scadenza, creato) DESC LIMIT 60")

    def prezzo_kwh(self):
        """€/kWh medio dall'ultima bolletta della luce con i kWh."""
        b = self.s.one("SELECT importo, kwh FROM bollette WHERE tipo = 'luce' AND kwh > 0 ORDER BY COALESCE(periodo_al, scadenza) DESC LIMIT 1")
        return round(b["importo"] / b["kwh"], 4) if b else None

    # --- ricorrenti -------------------------------------------------------
    def ricorrenti(self):
        righe = self.s.q("SELECT r.*, c.nome AS categoria, c.icona FROM ricorrenti r LEFT JOIN categorie_spesa c ON c.id = r.categoria_id "
                         "WHERE r.attivo = 1 ORDER BY r.prossima IS NULL, r.prossima")
        oggi = date.today()
        for r in righe:
            r["giorni"] = (date.fromisoformat(r["prossima"]) - oggi).days if r["prossima"] else None
        return righe

    def salva_ricorrente(self, rid, dati):
        campi = [c for c in ("nome", "importo", "ogni_mesi", "prossima", "categoria_id", "parole", "avviso_giorni", "nota", "attivo") if c in dati]
        if rid:
            self.s.x("UPDATE ricorrenti SET %s WHERE id = ?" % ",".join(f"{c}=?" for c in campi), tuple(dati[c] for c in campi) + (rid,))
            return rid
        return self.s.x("INSERT INTO ricorrenti(%s) VALUES (%s)" % (",".join(campi), ",".join("?" * len(campi))),
                        tuple(dati[c] for c in campi)).lastrowid

    @staticmethod
    def _piu_mesi(d: date, mesi: int):
        m = d.month - 1 + mesi
        a, m = d.year + m // 12, m % 12 + 1
        giorni = [31, 29 if a % 4 == 0 and (a % 100 or a % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
        return date(a, m, min(d.day, giorni))

    def aggiorna_ricorrenti(self, sid):
        sp = self.s.one("SELECT * FROM spese WHERE id = ?", (sid,))
        if not sp or sp["entrata"]:
            return
        t = norm(sp["descrizione"])
        for r in self.s.q("SELECT * FROM ricorrenti WHERE attivo = 1 AND parole IS NOT NULL AND parole != ''"):
            if all(p.strip() and p.strip() in t for p in norm(r["parole"]).split(",")):
                base = date.fromisoformat(sp["data"])
                if not r["prossima"] or base >= date.fromisoformat(r["prossima"]) - timedelta(days=20):
                    self.s.x("UPDATE ricorrenti SET prossima = ?, importo = ? WHERE id = ?",
                             (self._piu_mesi(base, int(r["ogni_mesi"])).isoformat(), sp["importo"], r["id"]))

    def suggerisci_ricorrenti(self):
        """Esercenti addebitati in almeno 2 mesi diversi con importi simili (SDD, abbonamenti)."""
        gruppi = {}
        for sp in self.s.q(self._SEL + " WHERE sp.entrata = 0 AND sp.data >= ?", ((date.today() - timedelta(days=200)).isoformat(),)):
            if sp["cat_esclusa"] or sp["categoria"] not in ("Luce e gas", "Acqua", "Telefono e internet", "Abbonamenti", "Assicurazioni",
                                                              "Tasse e imposte", "Auto e trasporti", "Casa e manutenzione"):
                continue
            k = chiave_esercente(sp["descrizione"])
            if k:
                gruppi.setdefault(k, []).append(sp)
        esistenti = {norm(r["parole"] or "") for r in self.s.q("SELECT parole FROM ricorrenti")}
        out = []
        for k, xs in gruppi.items():
            mesi = {x["data"][:7] for x in xs}
            if len(mesi) < 2 or k in esistenti:
                continue
            importi = [x["importo"] for x in xs]
            if max(importi) > 2.5 * min(importi):
                continue
            ultimo = max(xs, key=lambda x: x["data"])
            out.append({"parole": k, "nome": k.title(), "importo": ultimo["importo"], "categoria_id": ultimo["categoria_id"],
                        "categoria": ultimo["categoria"], "volte": len(xs), "ultima": ultimo["data"]})
        return sorted(out, key=lambda x: -x["volte"])[:10]

    # --- riepiloghi -------------------------------------------------------
    def riepilogo_mese(self, mese):
        righe = [sp for sp in self.lista(mese, limite=5000) if self.conta(sp)]
        per_cat = {}
        for sp in righe:
            c = per_cat.setdefault(sp["categoria_id"], {"categoria_id": sp["categoria_id"], "categoria": sp["categoria"] or "Senza categoria",
                                                         "icona": sp["icona"] or "📎", "colore": sp["colore"] or "#b8b2a7", "totale": 0, "n": 0})
            c["totale"] += sp["importo"]
            c["n"] += 1
        budget = {c["id"]: c["budget"] for c in self.categorie()}
        for c in per_cat.values():
            c["totale"] = round(c["totale"], 2)
            c["budget"] = budget.get(c["categoria_id"])
        per_persona = {}
        for sp in righe:
            per_persona[sp["chi"] or "—"] = round(per_persona.get(sp["chi"] or "—", 0) + sp["importo"], 2)
        entrate = [sp for sp in self.lista(mese, limite=5000) if self.entrata_valida(sp)]
        ent_cat, ent_persona = {}, {}
        for sp in entrate:
            c = ent_cat.setdefault(sp["categoria"], {"categoria_id": sp["categoria_id"], "categoria": sp["categoria"], "icona": sp["icona"],
                                                     "colore": sp["colore"], "totale": 0})
            c["totale"] = round(c["totale"] + sp["importo"], 2)
            ent_persona[sp["chi"] or "—"] = round(ent_persona.get(sp["chi"] or "—", 0) + sp["importo"], 2)
        tot_entrate = round(sum(sp["importo"] for sp in entrate), 2)
        totale = round(sum(sp["importo"] for sp in righe), 2)
        return {"mese": mese, "totale": totale, "entrate": tot_entrate, "risparmio": round(tot_entrate - totale, 2),
                "entrate_categorie": sorted(ent_cat.values(), key=lambda c: -c["totale"]), "entrate_persona": ent_persona,
                "categorie": sorted(per_cat.values(), key=lambda c: -c["totale"]), "per_persona": per_persona,
                "da_controllare": self.s.one("SELECT COUNT(*) n FROM spese sp JOIN categorie_spesa c ON c.id = sp.categoria_id "
                                             "WHERE c.nome = 'Da controllare' AND sp.doppione_di IS NULL")["n"]}

    def andamento(self, mesi=12):
        oggi = date.today().replace(day=1)
        elenco = []
        for i in range(mesi - 1, -1, -1):
            elenco.append(self._piu_mesi(oggi, -i).strftime("%Y-%m"))
        out = []
        for m in elenco:
            r = self.riepilogo_mese(m)
            out.append({"mese": m, "totale": r["totale"], "entrate": r["entrate"], "categorie": {c["categoria"]: c["totale"] for c in r["categorie"]}})
        return out

    def saldo(self, dal=None):
        """Spese comuni divise a metà, più i trasferimenti tra voi. Positivo = la prima persona ha anticipato di più."""
        if len(self.persone) < 2:
            return None
        a, b = self.persone[0], self.persone[1]
        dal = dal or (date.today() - timedelta(days=365)).isoformat()
        pagato = {a: 0.0, b: 0.0}
        for sp in self.s.q(self._SEL + " WHERE sp.data >= ?", (dal,)):
            if sp["chi"] not in pagato:
                continue
            if sp["categoria"] == "Trasferimenti tra noi" and not sp["entrata"] and not sp["doppione_di"]:
                pagato[sp["chi"]] += sp["importo"]
                pagato[b if sp["chi"] == a else a] -= sp["importo"]
            elif self.conta(sp):
                pagato[sp["chi"]] += sp["importo"]
        diff = (pagato[a] - pagato[b]) / 2
        return {"persone": [a, b], "pagato": {k: round(v, 2) for k, v in pagato.items()}, "differenza": round(diff, 2), "dal": dal}

    def detraibili(self, anno):
        return [sp for sp in self.s.q(self._SEL + " WHERE substr(sp.data, 1, 4) = ? ORDER BY sp.data", (str(anno),))
                if sp["detraibile_eff"] and self.conta(sp)]
