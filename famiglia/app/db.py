"""Archivio SQLite dell'app Famiglia: menu dell'asilo, babysitter, scadenze."""
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import date, datetime, timedelta

GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS menu_cicli(
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, inizio TEXT NOT NULL, settimane INTEGER NOT NULL DEFAULT 4,
  dal TEXT, al TEXT, creato TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS menu_giorni(
  ciclo_id INTEGER NOT NULL REFERENCES menu_cicli(id) ON DELETE CASCADE,
  settimana INTEGER NOT NULL, giorno INTEGER NOT NULL, piatti TEXT, merenda TEXT,
  PRIMARY KEY (ciclo_id, settimana, giorno)
);
CREATE TABLE IF NOT EXISTS menu_eccezioni(
  data TEXT PRIMARY KEY, piatti TEXT, merenda TEXT
);
CREATE TABLE IF NOT EXISTS chiusure(
  id INTEGER PRIMARY KEY, dal TEXT NOT NULL, al TEXT NOT NULL, motivo TEXT
);
CREATE TABLE IF NOT EXISTS avvisi_asilo(
  id INTEGER PRIMARY KEY, data TEXT NOT NULL, testo TEXT NOT NULL, bambino TEXT
);
CREATE TABLE IF NOT EXISTS babysitter(
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, tariffa REAL NOT NULL, colore TEXT, telefono TEXT, attiva INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS turni(
  id INTEGER PRIMARY KEY, babysitter_id INTEGER NOT NULL REFERENCES babysitter(id) ON DELETE CASCADE,
  data TEXT NOT NULL, inizio TEXT, fine TEXT, minuti INTEGER NOT NULL, tariffa REAL NOT NULL, importo REAL NOT NULL,
  nota TEXT, pagamento_id INTEGER REFERENCES pagamenti(id) ON DELETE SET NULL, evento_calendario TEXT, creato TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_turni_data ON turni(data);
CREATE TABLE IF NOT EXISTS pagamenti(
  id INTEGER PRIMARY KEY, babysitter_id INTEGER NOT NULL REFERENCES babysitter(id) ON DELETE CASCADE,
  data TEXT NOT NULL, importo REAL NOT NULL, chi TEXT, nota TEXT, creato TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scadenze(
  id INTEGER PRIMARY KEY, titolo TEXT NOT NULL, icona TEXT NOT NULL DEFAULT '📌', persona TEXT, data TEXT NOT NULL,
  avvisi TEXT NOT NULL DEFAULT '30,7,1', ripeti_mesi INTEGER, nota TEXT, attiva INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS appuntamenti(
  id INTEGER PRIMARY KEY, bambino TEXT NOT NULL, tipo TEXT NOT NULL DEFAULT 'visita', titolo TEXT NOT NULL,
  data TEXT NOT NULL, ora TEXT, luogo TEXT, nota TEXT, fatto INTEGER NOT NULL DEFAULT 0, creato TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS libretto(
  id INTEGER PRIMARY KEY, bambino TEXT NOT NULL, file TEXT NOT NULL, nota TEXT, creato TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS avvisi_inviati(chiave TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS kv(chiave TEXT PRIMARY KEY, valore TEXT);
"""

COLORI_BABYSITTER = ["#c79a9a", "#8fa9c4", "#b48fb0", "#9bb07f", "#d4a373", "#7fa7a0"]


def ora():
    return datetime.now().isoformat(timespec="seconds")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def piu_mesi(d: date, mesi: int):
    m = d.month - 1 + mesi
    a, m = d.year + m // 12, m % 12 + 1
    giorni = [31, 29 if a % 4 == 0 and (a % 100 or a % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(a, m, min(d.day, giorni))


class Store:
    def __init__(self, path):
        self.cx = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.cx.row_factory = sqlite3.Row
        self.cx.execute("PRAGMA foreign_keys = ON")
        self.cx.execute("PRAGMA journal_mode = WAL")
        self.cx.execute("PRAGMA synchronous = NORMAL")
        self.cx.execute("PRAGMA busy_timeout = 5000")
        self.cx.executescript(SCHEMA)


    def copia_di_sicurezza(self, cartella, prefisso, tieni=14):
        """Copia coerente del database (anche con l'app in uso) in una cartella condivisa, tenendo le ultime copie."""
        import sqlite3 as _sq
        from pathlib import Path as _P
        dest = _P(cartella)
        dest.mkdir(parents=True, exist_ok=True)
        f = dest / f"{prefisso}_{date.today().isoformat()}.db"
        tmp = f.with_suffix(".tmp")
        out = _sq.connect(str(tmp))
        try:
            self.cx.backup(out)
        finally:
            out.close()
        tmp.replace(f)
        for vecchia in sorted(dest.glob(f"{prefisso}_*.db"))[:-tieni]:
            vecchia.unlink()
        return str(f)

    def q(self, sql, args=()):
        return [dict(r) for r in self.cx.execute(sql, args)]

    def one(self, sql, args=()):
        r = self.cx.execute(sql, args).fetchone()
        return dict(r) if r else None

    def x(self, sql, args=()):
        return self.cx.execute(sql, args)

    @contextmanager
    def tx(self):
        self.cx.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.cx.execute("COMMIT")
        except Exception:
            self.cx.execute("ROLLBACK")
            raise

    def avviso_inviato(self, k):
        return self.one("SELECT 1 FROM avvisi_inviati WHERE chiave = ?", (k,)) is not None

    def segna_avviso(self, k):
        self.x("INSERT OR REPLACE INTO avvisi_inviati(chiave, data) VALUES (?,?)", (k, ora()))

    # --- menu dell'asilo -------------------------------------------------
    def cicli(self):
        out = self.q("SELECT * FROM menu_cicli ORDER BY inizio DESC")
        for c in out:
            c["giorni"] = self.q("SELECT settimana, giorno, piatti, merenda FROM menu_giorni WHERE ciclo_id = ? ORDER BY settimana, giorno", (c["id"],))
        return out

    def salva_ciclo(self, cid, dati, giorni=None):
        with self.tx():
            if cid:
                self.x("UPDATE menu_cicli SET nome=?, inizio=?, settimane=?, dal=?, al=? WHERE id=?",
                       (dati["nome"], dati["inizio"], dati["settimane"], dati.get("dal"), dati.get("al"), cid))
            else:
                cid = self.x("INSERT INTO menu_cicli(nome, inizio, settimane, dal, al, creato) VALUES (?,?,?,?,?,?)",
                             (dati["nome"], dati["inizio"], dati["settimane"], dati.get("dal"), dati.get("al"), ora())).lastrowid
            if giorni is not None:
                self.x("DELETE FROM menu_giorni WHERE ciclo_id = ?", (cid,))
                for g in giorni:
                    if (g.get("piatti") or "").strip() or (g.get("merenda") or "").strip():
                        self.x("INSERT INTO menu_giorni(ciclo_id, settimana, giorno, piatti, merenda) VALUES (?,?,?,?,?)",
                               (cid, int(g["settimana"]), int(g["giorno"]), (g.get("piatti") or "").strip(), (g.get("merenda") or "").strip() or None))
        return cid

    def elimina_ciclo(self, cid):
        self.x("DELETE FROM menu_cicli WHERE id = ?", (cid,))

    def chiusura(self, d: date):
        return self.one("SELECT * FROM chiusure WHERE ? BETWEEN dal AND al", (d.isoformat(),))

    def menu_del(self, d: date):
        """Menu del giorno: {'stato': 'aperto'|'weekend'|'chiuso'|'manca', ...}."""
        if d.weekday() >= 5:
            return {"data": d.isoformat(), "stato": "weekend"}
        ch = self.chiusura(d)
        if ch:
            return {"data": d.isoformat(), "stato": "chiuso", "motivo": ch["motivo"] or "asilo chiuso"}
        ecc = self.one("SELECT * FROM menu_eccezioni WHERE data = ?", (d.isoformat(),))
        if ecc:
            return {"data": d.isoformat(), "stato": "aperto", "piatti": righe(ecc["piatti"]), "merenda": ecc["merenda"], "eccezione": True}
        iso = d.isoformat()
        c = self.one("SELECT * FROM menu_cicli WHERE inizio <= ? AND (dal IS NULL OR dal <= ?) AND (al IS NULL OR al >= ?) "
                     "ORDER BY inizio DESC LIMIT 1", (iso, iso, iso))
        if not c:
            return {"data": iso, "stato": "manca"}
        inizio = date.fromisoformat(c["inizio"])
        inizio -= timedelta(days=inizio.weekday())
        settimana = ((d - inizio).days // 7) % int(c["settimane"]) + 1
        g = self.one("SELECT * FROM menu_giorni WHERE ciclo_id = ? AND settimana = ? AND giorno = ?", (c["id"], settimana, d.weekday() + 1))
        if not g:
            return {"data": iso, "stato": "manca", "ciclo": c["nome"], "settimana": settimana}
        return {"data": iso, "stato": "aperto", "piatti": righe(g["piatti"]), "merenda": g["merenda"], "ciclo": c["nome"], "settimana": settimana}

    def avvisi_del(self, d: date):
        return self.q("SELECT * FROM avvisi_asilo WHERE data = ? ORDER BY id", (d.isoformat(),))

    # --- babysitter -------------------------------------------------------
    def babysitter(self, solo_attive=False):
        sql = "SELECT * FROM babysitter" + (" WHERE attiva = 1" if solo_attive else "") + " ORDER BY attiva DESC, nome"
        out = self.q(sql)
        for b in out:
            r = self.one("SELECT COALESCE(SUM(importo),0) dovuto, COALESCE(SUM(minuti),0) minuti, COUNT(*) n FROM turni "
                         "WHERE babysitter_id = ? AND pagamento_id IS NULL", (b["id"],))
            b.update({"da_pagare": round(r["dovuto"], 2), "minuti_da_pagare": r["minuti"], "turni_da_pagare": r["n"]})
        return out

    def trova_babysitter(self, testo):
        t = norm(testo)
        bs = self.babysitter(True)
        esatte = [b for b in bs if norm(b["nome"]).split()[0] == t or norm(b["nome"]) == t]
        if esatte:
            return esatte[0]
        parziali = [b for b in bs if norm(b["nome"]).startswith(t) or t.startswith(norm(b["nome"]).split()[0][:4])]
        return parziali[0] if len(parziali) == 1 else None

    def turni(self, mese=None, babysitter_id=None, da_pagare=False):
        sql = ("SELECT t.*, b.nome, b.colore FROM turni t JOIN babysitter b ON b.id = t.babysitter_id WHERE 1=1")
        args = []
        if mese:
            sql += " AND substr(t.data,1,7) = ?"
            args.append(mese)
        if babysitter_id:
            sql += " AND t.babysitter_id = ?"
            args.append(babysitter_id)
        if da_pagare:
            sql += " AND t.pagamento_id IS NULL"
        return self.q(sql + " ORDER BY t.data DESC, t.inizio DESC, t.id DESC", args)

    def aggiungi_turno(self, babysitter_id, data, minuti, inizio=None, fine=None, nota=None):
        b = self.one("SELECT * FROM babysitter WHERE id = ?", (babysitter_id,))
        importo = round(b["tariffa"] * minuti / 60, 2)
        return self.x("INSERT INTO turni(babysitter_id, data, inizio, fine, minuti, tariffa, importo, nota, creato) VALUES (?,?,?,?,?,?,?,?,?)",
                      (babysitter_id, data, inizio, fine, minuti, b["tariffa"], importo, nota, ora())).lastrowid

    def paga(self, babysitter_id, chi, fino_al=None, nota=None):
        fino_al = fino_al or date.today().isoformat()
        with self.tx():
            turni = self.q("SELECT id, importo FROM turni WHERE babysitter_id = ? AND pagamento_id IS NULL AND data <= ?", (babysitter_id, fino_al))
            if not turni:
                return None
            tot = round(sum(t["importo"] for t in turni), 2)
            pid = self.x("INSERT INTO pagamenti(babysitter_id, data, importo, chi, nota, creato) VALUES (?,?,?,?,?,?)",
                         (babysitter_id, date.today().isoformat(), tot, chi, nota, ora())).lastrowid
            self.x("UPDATE turni SET pagamento_id = ? WHERE id IN (%s)" % ",".join("?" * len(turni)), (pid, *[t["id"] for t in turni]))
        return {"id": pid, "importo": tot, "turni": len(turni)}

    def pagamenti(self, babysitter_id=None):
        sql = "SELECT p.*, b.nome FROM pagamenti p JOIN babysitter b ON b.id = p.babysitter_id"
        args = ()
        if babysitter_id:
            sql += " WHERE p.babysitter_id = ?"
            args = (babysitter_id,)
        return self.q(sql + " ORDER BY p.data DESC, p.id DESC LIMIT 50", args)

    def riepilogo_babysitter(self, mese):
        out = []
        for b in self.babysitter():
            r = self.one("SELECT COALESCE(SUM(minuti),0) minuti, COALESCE(SUM(importo),0) importo, COUNT(*) n FROM turni "
                         "WHERE babysitter_id = ? AND substr(data,1,7) = ?", (b["id"], mese))
            if r["n"] or b["da_pagare"]:
                out.append({**b, "mese_minuti": r["minuti"], "mese_importo": round(r["importo"], 2), "mese_turni": r["n"]})
        return out

    # --- scadenze ---------------------------------------------------------
    def scadenze(self):
        out = self.q("SELECT * FROM scadenze WHERE attiva = 1 ORDER BY data")
        oggi = date.today()
        for s in out:
            s["giorni"] = (date.fromisoformat(s["data"]) - oggi).days
        return out

    def rinnova_scadenza(self, sid, nuova=None):
        s = self.one("SELECT * FROM scadenze WHERE id = ?", (sid,))
        if not s:
            return None
        if nuova:
            self.x("UPDATE scadenze SET data = ? WHERE id = ?", (nuova, sid))
        elif s["ripeti_mesi"]:
            base = max(date.fromisoformat(s["data"]), date.today())
            self.x("UPDATE scadenze SET data = ? WHERE id = ?", (piu_mesi(base, int(s["ripeti_mesi"])).isoformat(), sid))
        else:
            self.x("UPDATE scadenze SET attiva = 0 WHERE id = ?", (sid,))
        return self.one("SELECT * FROM scadenze WHERE id = ?", (sid,))


TIPI_APPUNTAMENTO = {"bilancio": "🩺", "vaccino": "💉", "visita": "👩‍⚕️", "altro": "📋"}


def appuntamenti(store, bambino=None, anche_fatti=True):
    sql, args = "SELECT * FROM appuntamenti WHERE 1=1", []
    if bambino:
        sql += " AND bambino = ?"
        args.append(bambino)
    if not anche_fatti:
        sql += " AND fatto = 0"
    righe = store.q(sql + " ORDER BY fatto, data, ora", args)
    oggi = date.today()
    for r in righe:
        r["giorni"] = (date.fromisoformat(r["data"]) - oggi).days
        r["icona"] = TIPI_APPUNTAMENTO.get(r["tipo"], "📋")
    return righe


def righe(testo):
    return [r.strip(" -•\t") for r in (testo or "").splitlines() if r.strip(" -•\t")]


def lista_parlata(xs):
    xs = [x for x in xs if x]
    if not xs:
        return ""
    if len(xs) == 1:
        return xs[0]
    return ", ".join(xs[:-1]) + " e " + xs[-1]


def durata_testo(minuti):
    h, m = divmod(int(minuti), 60)
    if not h:
        return f"{m} min"
    return f"{h} h" + (f" {m:02d}" if m else "")


# --- inserimento veloce: «oggi anna 3h30» ----------------------------
NUMERI = {"una": 1, "un": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9, "dieci": 10}


def leggi_frase_turno(testo, oggi: date | None = None):
    """Restituisce dict con data, minuti, inizio, fine e il resto del testo (nome della babysitter)."""
    oggi = oggi or date.today()
    t = " " + norm(testo).replace(",", ".").replace("'", " ").replace("’", " ") + " "
    for parola, n in NUMERI.items():
        t = re.sub(rf"\s{parola}\s(?=or|ora|ore|h\b|e mezz)", f" {n} ", t)
    data = None
    if re.search(r"\bierlaltro\b|\bl ?altro ieri\b", t):
        data, t = oggi - timedelta(days=2), re.sub(r"\bl ?altro ieri\b", " ", t)
    elif re.search(r"\bieri\b", t):
        data, t = oggi - timedelta(days=1), re.sub(r"\bieri\b", " ", t)
    elif re.search(r"\boggi\b|\bstasera\b|\bstamattina\b|\bstamani\b", t):
        data, t = oggi, re.sub(r"\boggi\b|\bstasera\b|\bstamattina\b|\bstamani\b", " ", t)
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", t)
    if m and not data:
        g, me, a = int(m.group(1)), int(m.group(2)), m.group(3)
        anno = (int(a) + 2000 if len(a) == 2 else int(a)) if a else oggi.year
        try:
            data = date(anno, me, g)
            if not a and data > oggi + timedelta(days=30):
                data = date(anno - 1, me, g)
        except ValueError:
            data = None
        t = t[:m.start()] + " " + t[m.end():]
    if not data:
        for i, gnome in enumerate(GIORNI):
            if re.search(rf"\b{gnome[:-1]}", t):
                diff = (oggi.weekday() - i) % 7
                data = oggi - timedelta(days=diff)
                t = re.sub(rf"\b{gnome[:-1]}\S*", " ", t)
                break
    data = data or oggi
    inizio = fine = None
    minuti = None
    m = re.search(r"\b(?:dalle\s*)?(\d{1,2})(?:[:.](\d{2}))?\s*(?:-|alle|a)\s*(\d{1,2})(?:[:.](\d{2}))?\b(?!\s*(?:h|ore|or))", t)
    if m and (":" in m.group(0) or "alle" in m.group(0) or "-" in m.group(0)):
        h1, m1, h2, m2 = int(m.group(1)), int(m.group(2) or 0), int(m.group(3)), int(m.group(4) or 0)
        if h2 < h1 and h2 < 12:
            h2 += 12 if h1 < 12 else 24
        if 0 <= h1 <= 23 and h2 <= 36:
            inizio, fine = f"{h1:02d}:{m1:02d}", f"{h2 % 24:02d}:{m2:02d}"
            minuti = (h2 * 60 + m2) - (h1 * 60 + m1)
            t = t[:m.start()] + " " + t[m.end():]
    if minuti is None:
        m = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:h|ore|ora|or)\s*(?:e\s*)?(\d{1,2})?\s*(?:min|minuti|m\b)?", t)
        if m:
            minuti = round(float(m.group(1)) * 60) + int(m.group(2) or 0)
            t = t[:m.start()] + " " + t[m.end():]
            if re.search(r"\b(?:e\s*)?mezz[ao]\b", t):
                minuti += 30
                t = re.sub(r"\b(?:e\s*)?mezz[ao]\b", " ", t)
            elif re.search(r"\b(?:e\s*)?un\s*quarto\b", t):
                minuti += 15
                t = re.sub(r"\b(?:e\s*)?un\s*quarto\b", " ", t)
        else:
            m = re.search(r"\b(\d+)\s*(?:min|minuti)\b", t)
            if m:
                minuti = int(m.group(1))
                t = t[:m.start()] + " " + t[m.end():]
            else:
                m = re.search(r"\b(\d+(?:\.\d+)?)\b", t)
                if m and float(m.group(1)) <= 16:
                    minuti = round(float(m.group(1)) * 60)
                    t = t[:m.start()] + " " + t[m.end():]
    nome = re.sub(r"\b(la|con|babysitter|baby sitter|ha fatto|fatto|per|di|e|h|ore)\b", " ", t)
    nome = " ".join(nome.split())
    return {"data": data.isoformat(), "minuti": minuti, "inizio": inizio, "fine": fine, "nome": nome}
