"""Archivio SQLite del Magazzino Casa (v2)."""
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta

MAGAZZINI_DEFAULT = [
    ("Frigo", "🥛", "#7fa7a0", 1),
    ("Congelatore", "❄️", "#8fa9c4", 1),
    ("Dispensa", "🥫", "#c9a26b", 0),
    ("Casa", "🧽", "#9bb07f", 0),
    ("Bagno", "🧴", "#c79a9a", 0),
    ("Gatti", "🐱", "#b48fb0", 0),
    ("Giardino", "🌱", "#7f9f6a", 0),
]

PROMEMORIA_DEFAULT = [
    ("Cambiare la lettiera", "🐾", 7, "Gatti"),
    ("Pulire la lavatrice", "🧺", 30, None),
    ("Cambiare il filtro dell'acqua", "💧", 90, None),
    ("Sale dell'addolcitore", "🧂", 30, None),
    ("Pulire il filtro della cappa", "🍳", 60, None),
    ("Antiparassitario gatti", "🐱", 30, "Gatti"),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS magazzini(
  id INTEGER PRIMARY KEY,
  nome TEXT UNIQUE NOT NULL,
  icona TEXT NOT NULL DEFAULT '📦',
  colore TEXT NOT NULL DEFAULT '#9bb07f',
  deperibile INTEGER NOT NULL DEFAULT 0,
  ordine INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS prodotti(
  id INTEGER PRIMARY KEY,
  nome TEXT NOT NULL,
  marca TEXT,
  magazzino_id INTEGER REFERENCES magazzini(id) ON DELETE SET NULL,
  unita TEXT NOT NULL DEFAULT 'pz',
  scorta_min REAL NOT NULL DEFAULT 0,
  barcode TEXT,
  asin TEXT,
  link_amazon TEXT,
  prezzo_target REAL,
  foto TEXT,
  nome_lista TEXT,
  note TEXT,
  attivo INTEGER NOT NULL DEFAULT 1,
  creato TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_prodotti_barcode ON prodotti(barcode) WHERE barcode IS NOT NULL AND attivo = 1;
CREATE INDEX IF NOT EXISTS ix_prodotti_asin ON prodotti(asin);
CREATE TABLE IF NOT EXISTS lotti(
  id INTEGER PRIMARY KEY,
  prodotto_id INTEGER NOT NULL REFERENCES prodotti(id) ON DELETE CASCADE,
  quantita REAL NOT NULL,
  scadenza TEXT,
  creato TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_lotti_prodotto ON lotti(prodotto_id);
CREATE TABLE IF NOT EXISTS movimenti(
  id INTEGER PRIMARY KEY,
  prodotto_id INTEGER NOT NULL REFERENCES prodotti(id) ON DELETE CASCADE,
  tipo TEXT NOT NULL,
  quantita REAL NOT NULL,
  origine TEXT,
  prezzo_unit REAL,
  data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_movimenti_prodotto ON movimenti(prodotto_id, data);
CREATE TABLE IF NOT EXISTS prezzi(
  id INTEGER PRIMARY KEY,
  prodotto_id INTEGER NOT NULL REFERENCES prodotti(id) ON DELETE CASCADE,
  prezzo REAL NOT NULL,
  fonte TEXT NOT NULL,
  nota TEXT,
  data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_prezzi_prodotto ON prezzi(prodotto_id, data);
CREATE TABLE IF NOT EXISTS offerte(
  id INTEGER PRIMARY KEY,
  prodotto_id INTEGER REFERENCES prodotti(id) ON DELETE SET NULL,
  asin TEXT,
  titolo TEXT,
  prezzo REAL,
  link TEXT,
  data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS promemoria(
  id INTEGER PRIMARY KEY,
  nome TEXT NOT NULL,
  icona TEXT NOT NULL DEFAULT '🔔',
  ogni_giorni INTEGER NOT NULL,
  ultimo TEXT,
  prossimo TEXT NOT NULL,
  prodotto_id INTEGER REFERENCES prodotti(id) ON DELETE SET NULL,
  quantita_prodotto REAL NOT NULL DEFAULT 1,
  magazzino_id INTEGER REFERENCES magazzini(id) ON DELETE SET NULL,
  note TEXT,
  attivo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS storico_promemoria(
  id INTEGER PRIMARY KEY,
  promemoria_id INTEGER NOT NULL REFERENCES promemoria(id) ON DELETE CASCADE,
  data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS domande(
  id INTEGER PRIMARY KEY,
  prodotto_id INTEGER NOT NULL REFERENCES prodotti(id) ON DELETE CASCADE,
  testo TEXT,
  creato TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS avvisi_inviati(
  chiave TEXT PRIMARY KEY,
  data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv(
  chiave TEXT PRIMARY KEY,
  valore TEXT,
  data TEXT NOT NULL
);
"""

CAMPI_PRODOTTO = [
    "nome", "marca", "magazzino_id", "unita", "scorta_min", "barcode",
    "asin", "link_amazon", "prezzo_target", "foto", "nome_lista", "note",
]
CAMPI_PROMEMORIA = ["nome", "icona", "ogni_giorni", "prossimo", "prodotto_id", "quantita_prodotto", "magazzino_id", "note"]
ORIGINI_CONSUMO = ("manuale", "scanner", "rettifica", "promemoria", "consumo")

FINESTRA_CONSUMO = 90      # giorni di storico usati per la previsione
MIN_GIORNI_STORICO = 10    # storico minimo prima di fare previsioni
MIN_SCARICHI = 2


def ora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def arrotonda(v):
    if v is None:
        return None
    r = round(float(v), 3)
    return int(r) if r == int(r) else r


class Store:
    def __init__(self, path: str):
        self.cx = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.cx.row_factory = sqlite3.Row
        self.cx.execute("PRAGMA foreign_keys = ON")
        self.cx.execute("PRAGMA journal_mode = WAL")
        self.cx.execute("PRAGMA synchronous = NORMAL")
        self.cx.execute("PRAGMA busy_timeout = 5000")
        self.cx.executescript(SCHEMA)
        if not self.one("SELECT id FROM magazzini LIMIT 1"):
            for i, (nome, icona, colore, dep) in enumerate(MAGAZZINI_DEFAULT):
                self.x("INSERT INTO magazzini(nome, icona, colore, deperibile, ordine) VALUES (?,?,?,?,?)",
                       (nome, icona, colore, dep, i))
        if not self.one("SELECT valore FROM kv WHERE chiave = 'promemoria_iniziali'"):
            for nome, icona, giorni, mag in PROMEMORIA_DEFAULT:
                mid = (self.one("SELECT id FROM magazzini WHERE nome = ?", (mag,)) or {}).get("id") if mag else None
                self.x("INSERT INTO promemoria(nome, icona, ogni_giorni, prossimo, magazzino_id) VALUES (?,?,?,?,?)",
                       (nome, icona, giorni, (date.today() + timedelta(days=giorni)).isoformat(), mid))
            self.kv_set("promemoria_iniziali", "1")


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

    # --- utilità -------------------------------------------------------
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

    def kv_get(self, chiave):
        r = self.one("SELECT valore, data FROM kv WHERE chiave = ?", (chiave,))
        return r

    def kv_set(self, chiave, valore):
        self.x("INSERT OR REPLACE INTO kv(chiave, valore, data) VALUES (?,?,?)", (chiave, valore, ora()))

    # --- magazzini -----------------------------------------------------
    def magazzini(self):
        return self.q("SELECT * FROM magazzini ORDER BY ordine, nome")

    def magazzino(self, mid):
        return self.one("SELECT * FROM magazzini WHERE id = ?", (mid,))

    def salva_magazzino(self, mid, dati):
        campi = [c for c in ("nome", "icona", "colore", "deperibile", "ordine") if c in dati]
        if mid:
            self.x("UPDATE magazzini SET %s WHERE id = ?" % ",".join(f"{c} = ?" for c in campi),
                   tuple(dati[c] for c in campi) + (mid,))
            return mid
        ordine = (self.one("SELECT MAX(ordine) m FROM magazzini") or {}).get("m") or 0
        dati.setdefault("ordine", ordine + 1)
        campi = [c for c in ("nome", "icona", "colore", "deperibile", "ordine") if c in dati]
        return self.x("INSERT INTO magazzini(%s) VALUES (%s)" % (",".join(campi), ",".join("?" * len(campi))),
                      tuple(dati[c] for c in campi)).lastrowid

    def elimina_magazzino(self, mid):
        self.x("DELETE FROM magazzini WHERE id = ?", (mid,))

    def riordina_magazzini(self, ids):
        with self.tx():
            for i, mid in enumerate(ids):
                self.x("UPDATE magazzini SET ordine = ? WHERE id = ?", (i, mid))

    # --- prodotti ------------------------------------------------------
    _SELECT = """
      SELECT p.*, m.nome AS magazzino, m.icona AS magazzino_icona, m.colore AS magazzino_colore,
        COALESCE(m.deperibile, 0) AS deperibile,
        COALESCE((SELECT SUM(quantita) FROM lotti l WHERE l.prodotto_id = p.id AND l.quantita > 0), 0) AS giacenza,
        (SELECT MIN(scadenza) FROM lotti l WHERE l.prodotto_id = p.id AND l.quantita > 0 AND l.scadenza IS NOT NULL) AS prossima_scadenza,
        (SELECT prezzo FROM prezzi pr WHERE pr.prodotto_id = p.id ORDER BY pr.data DESC, pr.id DESC LIMIT 1) AS ultimo_prezzo,
        (SELECT MIN(prezzo) FROM prezzi pr WHERE pr.prodotto_id = p.id) AS prezzo_minimo,
        (SELECT COUNT(*) FROM prezzi pr WHERE pr.prodotto_id = p.id) AS n_prezzi
      FROM prodotti p LEFT JOIN magazzini m ON m.id = p.magazzino_id
    """

    def _consumi(self, ids=None):
        """Consumo medio giornaliero per prodotto, dagli scarichi degli ultimi FINESTRA_CONSUMO giorni."""
        dal = (datetime.now() - timedelta(days=FINESTRA_CONSUMO)).isoformat(timespec="seconds")
        sql = ("SELECT prodotto_id, SUM(quantita) tot, COUNT(*) n, MIN(data) primo FROM movimenti "
               "WHERE tipo = 'scarico' AND data >= ? AND origine IN (%s)" % ",".join("?" * len(ORIGINI_CONSUMO)))
        args = [dal, *ORIGINI_CONSUMO]
        if ids:
            sql += " AND prodotto_id IN (%s)" % ",".join("?" * len(ids))
            args += list(ids)
        sql += " GROUP BY prodotto_id"
        primi = {r["prodotto_id"]: r["primo"] for r in self.q(
            "SELECT prodotto_id, MIN(data) primo FROM movimenti GROUP BY prodotto_id")}
        out = {}
        for r in self.q(sql, args):
            inizio = max(datetime.fromisoformat(primi.get(r["prodotto_id"]) or r["primo"]),
                         datetime.now() - timedelta(days=FINESTRA_CONSUMO))
            giorni = (datetime.now() - inizio).total_seconds() / 86400
            if r["n"] >= MIN_SCARICHI and giorni >= MIN_GIORNI_STORICO and r["tot"] > 0:
                out[r["prodotto_id"]] = r["tot"] / giorni
        return out

    def _arricchisci(self, righe, consumi):
        for p in righe:
            p["giacenza"] = arrotonda(p["giacenza"])
            p["scorta_min"] = arrotonda(p["scorta_min"])
            p["sotto_scorta"] = bool(p["scorta_min"] and p["giacenza"] <= p["scorta_min"])
            c = consumi.get(p["id"])
            p["consumo_giorno"] = round(c, 4) if c else None
            p["giorni_rimasti"] = int(p["giacenza"] / c) if c else None
            p["buon_prezzo"] = bool(p["ultimo_prezzo"] and p["n_prezzi"] >= 3
                                    and p["ultimo_prezzo"] <= p["prezzo_minimo"] * 1.05)
        return righe

    def prodotti(self, ids=None, magazzino_id=None):
        sql = self._SELECT + " WHERE p.attivo = 1"
        args = []
        if ids:
            sql += " AND p.id IN (%s)" % ",".join("?" * len(ids))
            args += list(ids)
        if magazzino_id:
            sql += " AND p.magazzino_id = ?"
            args.append(magazzino_id)
        sql += " ORDER BY p.nome COLLATE NOCASE"
        return self._arricchisci(self.q(sql, args), self._consumi(ids))

    def prodotto(self, pid):
        r = self.prodotti([pid])
        return r[0] if r else None

    def prodotto_da_barcode(self, code):
        r = self.one("SELECT id FROM prodotti WHERE barcode = ? AND attivo = 1", (code,))
        return self.prodotto(r["id"]) if r else None

    def prodotto_da_asin(self, asin):
        r = self.one("SELECT id FROM prodotti WHERE asin = ? AND attivo = 1", (asin,))
        return self.prodotto(r["id"]) if r else None

    def crea_prodotto(self, dati):
        campi = [c for c in CAMPI_PRODOTTO if c in dati]
        return self.x(
            "INSERT INTO prodotti(%s, creato) VALUES (%s, ?)" % (",".join(campi), ",".join("?" * len(campi))),
            tuple(dati[c] for c in campi) + (ora(),),
        ).lastrowid

    def aggiorna_prodotto(self, pid, dati):
        campi = [c for c in CAMPI_PRODOTTO if c in dati]
        if campi:
            self.x("UPDATE prodotti SET %s WHERE id = ?" % ",".join(f"{c} = ?" for c in campi),
                   tuple(dati[c] for c in campi) + (pid,))

    def archivia_prodotto(self, pid):
        self.x("UPDATE prodotti SET attivo = 0, barcode = NULL WHERE id = ?", (pid,))
        self.x("UPDATE promemoria SET prodotto_id = NULL WHERE prodotto_id = ?", (pid,))

    def dettaglio(self, pid):
        p = self.prodotto(pid)
        if not p:
            return None
        p["lotti"] = [{**l, "quantita": arrotonda(l["quantita"])} for l in self.q(
            "SELECT id, quantita, scadenza, creato FROM lotti WHERE prodotto_id = ? AND quantita > 0 "
            "ORDER BY scadenza IS NULL, scadenza, id", (pid,))]
        p["movimenti"] = [{**m, "quantita": arrotonda(m["quantita"])} for m in self.q(
            "SELECT tipo, quantita, origine, prezzo_unit, data FROM movimenti WHERE prodotto_id = ? ORDER BY id DESC LIMIT 20",
            (pid,))]
        p["prezzi"] = self.q(
            "SELECT prezzo, fonte, nota, data FROM prezzi WHERE prodotto_id = ? ORDER BY data, id", (pid,))
        return p

    # --- movimenti -----------------------------------------------------
    def _giacenza(self, pid):
        return self.one("SELECT COALESCE(SUM(quantita), 0) g FROM lotti WHERE prodotto_id = ? AND quantita > 0", (pid,))["g"]

    def carica(self, pid, quantita, scadenza=None, origine="manuale", prezzo_unit=None):
        with self.tx():
            self.x("INSERT INTO lotti(prodotto_id, quantita, scadenza, creato) VALUES (?,?,?,?)",
                   (pid, quantita, scadenza, ora()))
            self.x("INSERT INTO movimenti(prodotto_id, tipo, quantita, origine, prezzo_unit, data) VALUES (?, 'carico', ?,?,?,?)",
                   (pid, quantita, origine, prezzo_unit, ora()))
            if prezzo_unit:
                self.x("INSERT INTO prezzi(prodotto_id, prezzo, fonte, nota, data) VALUES (?,?,?,?,?)",
                       (pid, prezzo_unit, "acquisto", None, ora()))

    def scarica(self, pid, quantita, origine="manuale"):
        """Scarica prima i lotti che scadono prima. Restituisce la quantità scaricata."""
        resto = quantita
        with self.tx():
            for l in self.q("SELECT id, quantita FROM lotti WHERE prodotto_id = ? AND quantita > 0 "
                            "ORDER BY scadenza IS NULL, scadenza, id", (pid,)):
                if resto <= 1e-9:
                    break
                prendi = min(resto, l["quantita"])
                self.x("UPDATE lotti SET quantita = quantita - ? WHERE id = ?", (prendi, l["id"]))
                resto -= prendi
            fatto = quantita - max(resto, 0)
            if fatto > 0:
                self.x("INSERT INTO movimenti(prodotto_id, tipo, quantita, origine, data) VALUES (?, 'scarico', ?,?,?)",
                       (pid, fatto, origine, ora()))
            self.x("DELETE FROM lotti WHERE prodotto_id = ? AND quantita <= 0.0000001", (pid,))
        return fatto

    def imposta(self, pid, nuova, scadenza=None):
        diff = nuova - self._giacenza(pid)
        if diff > 1e-9:
            self.carica(pid, diff, scadenza, "rettifica")
        elif diff < -1e-9:
            self.scarica(pid, -diff, "rettifica")

    def elimina_lotto(self, lid):
        l = self.one("SELECT * FROM lotti WHERE id = ?", (lid,))
        if not l:
            return None
        with self.tx():
            self.x("DELETE FROM lotti WHERE id = ?", (lid,))
            self.x("INSERT INTO movimenti(prodotto_id, tipo, quantita, origine, data) VALUES (?, 'scarico', ?, 'buttato', ?)",
                   (l["prodotto_id"], l["quantita"], ora()))
        return l["prodotto_id"]

    def lotti_in_scadenza(self, entro: date, solo_deperibili=False):
        sql = ("SELECT l.id, l.quantita, l.scadenza, p.id AS prodotto_id, p.nome, p.unita, "
               "m.nome AS magazzino, m.icona AS magazzino_icona, COALESCE(m.deperibile,0) AS deperibile "
               "FROM lotti l JOIN prodotti p ON p.id = l.prodotto_id LEFT JOIN magazzini m ON m.id = p.magazzino_id "
               "WHERE p.attivo = 1 AND l.quantita > 0 AND l.scadenza IS NOT NULL AND l.scadenza <= ?")
        if solo_deperibili:
            sql += " AND m.deperibile = 1"
        return self.q(sql + " ORDER BY l.scadenza", (entro.isoformat(),))

    # --- prezzi, offerte, spesa ---------------------------------------
    def aggiungi_prezzo(self, pid, prezzo, fonte="manuale", nota=None):
        self.x("INSERT INTO prezzi(prodotto_id, prezzo, fonte, nota, data) VALUES (?,?,?,?,?)",
               (pid, prezzo, fonte, nota, ora()))

    def registra_offerta(self, pid, asin, titolo, prezzo, link):
        self.x("INSERT INTO offerte(prodotto_id, asin, titolo, prezzo, link, data) VALUES (?,?,?,?,?,?)",
               (pid, asin, titolo, prezzo, link, ora()))

    def offerte_recenti(self, giorni=30):
        dal = (datetime.now() - timedelta(days=giorni)).isoformat(timespec="seconds")
        return self.q("SELECT o.*, p.nome AS prodotto FROM offerte o LEFT JOIN prodotti p ON p.id = o.prodotto_id "
                      "WHERE o.data >= ? ORDER BY o.data DESC LIMIT 50", (dal,))

    def spesa_mensile(self, mesi=12):
        """Spesa per mese e magazzino: carichi da acquisto × prezzo pagato (o, se manca, ultimo prezzo noto)."""
        dal = (date.today().replace(day=1) - timedelta(days=31 * (mesi - 1))).replace(day=1).isoformat()
        righe = self.q("""
          SELECT substr(mv.data, 1, 7) AS mese, COALESCE(m.nome, 'Senza magazzino') AS magazzino,
                 COALESCE(m.colore, '#b8b2a7') AS colore, COALESCE(m.icona, '📦') AS icona,
                 SUM(mv.quantita * COALESCE(mv.prezzo_unit,
                     (SELECT pr.prezzo FROM prezzi pr WHERE pr.prodotto_id = mv.prodotto_id AND pr.data <= mv.data
                      ORDER BY pr.data DESC LIMIT 1),
                     (SELECT pr.prezzo FROM prezzi pr WHERE pr.prodotto_id = mv.prodotto_id ORDER BY pr.data LIMIT 1))) AS totale,
                 SUM(CASE WHEN mv.prezzo_unit IS NULL THEN 1 ELSE 0 END) AS stimati,
                 COUNT(*) AS acquisti
          FROM movimenti mv JOIN prodotti p ON p.id = mv.prodotto_id LEFT JOIN magazzini m ON m.id = p.magazzino_id
          WHERE mv.tipo = 'carico' AND mv.origine IN ('manuale', 'scanner', 'spesa') AND mv.data >= ?
          GROUP BY mese, magazzino ORDER BY mese, m.ordine
        """, (dal,))
        for r in righe:
            r["totale"] = round(r["totale"] or 0, 2)
        return righe

    # --- promemoria ----------------------------------------------------
    def promemoria(self, solo_attivi=True):
        sql = ("SELECT r.*, p.nome AS prodotto, p.unita AS prodotto_unita, m.nome AS magazzino, m.colore AS magazzino_colore "
               "FROM promemoria r LEFT JOIN prodotti p ON p.id = r.prodotto_id AND p.attivo = 1 "
               "LEFT JOIN magazzini m ON m.id = r.magazzino_id")
        if solo_attivi:
            sql += " WHERE r.attivo = 1"
        righe = self.q(sql + " ORDER BY r.prossimo, r.nome")
        oggi = date.today()
        for r in righe:
            r["giorni"] = (date.fromisoformat(r["prossimo"]) - oggi).days
        return righe

    def promemoria_uno(self, rid):
        r = [x for x in self.promemoria(False) if x["id"] == rid]
        return r[0] if r else None

    def salva_promemoria(self, rid, dati):
        campi = [c for c in CAMPI_PROMEMORIA if c in dati]
        if rid:
            self.x("UPDATE promemoria SET %s WHERE id = ?" % ",".join(f"{c} = ?" for c in campi),
                   tuple(dati[c] for c in campi) + (rid,))
            return rid
        return self.x("INSERT INTO promemoria(%s) VALUES (%s)" % (",".join(campi), ",".join("?" * len(campi))),
                      tuple(dati[c] for c in campi)).lastrowid

    def elimina_promemoria(self, rid):
        self.x("DELETE FROM promemoria WHERE id = ?", (rid,))

    def promemoria_fatto(self, rid, quando: date | None = None):
        r = self.one("SELECT * FROM promemoria WHERE id = ?", (rid,))
        if not r:
            return None
        quando = quando or date.today()
        prossimo = (quando + timedelta(days=int(r["ogni_giorni"]))).isoformat()
        self.x("UPDATE promemoria SET ultimo = ?, prossimo = ? WHERE id = ?", (quando.isoformat(), prossimo, rid))
        self.x("INSERT INTO storico_promemoria(promemoria_id, data) VALUES (?, ?)", (rid, ora()))
        scaricato = 0
        if r["prodotto_id"] and r["quantita_prodotto"]:
            scaricato = self.scarica(r["prodotto_id"], r["quantita_prodotto"], "promemoria")
        return {"prodotto_id": r["prodotto_id"], "scaricato": scaricato}

    def rimanda_promemoria(self, rid, giorni=1):
        nuovo = (date.today() + timedelta(days=giorni)).isoformat()
        self.x("UPDATE promemoria SET prossimo = ? WHERE id = ?", (nuovo, rid))

    # --- domande di quantità (notifiche) -------------------------------
    def nuova_domanda(self, pid, testo):
        return self.x("INSERT INTO domande(prodotto_id, testo, creato) VALUES (?,?,?)", (pid, testo, ora())).lastrowid

    def domanda(self, did):
        return self.one("SELECT * FROM domande WHERE id = ?", (did,))

    def ultima_domanda(self):
        return self.one("SELECT * FROM domande ORDER BY id DESC LIMIT 1")

    def elimina_domanda(self, did):
        self.x("DELETE FROM domande WHERE id = ?", (did,))

    # --- avvisi già inviati --------------------------------------------
    def avviso_inviato(self, chiave):
        return self.one("SELECT chiave FROM avvisi_inviati WHERE chiave = ?", (chiave,)) is not None

    def segna_avviso(self, chiave):
        self.x("INSERT OR REPLACE INTO avvisi_inviati(chiave, data) VALUES (?,?)", (chiave, ora()))

    def cancella_avviso(self, chiave):
        self.x("DELETE FROM avvisi_inviati WHERE chiave = ?", (chiave,))

    def pulizia(self):
        self.x("DELETE FROM domande WHERE creato < ?", ((datetime.now() - timedelta(days=3)).isoformat(timespec="seconds"),))
        vecchi = (datetime.now() - timedelta(days=60)).isoformat(timespec="seconds")
        self.x("DELETE FROM avvisi_inviati WHERE (chiave LIKE 'giro:%' OR chiave LIKE 'keepa:%' OR chiave LIKE 'prom:%' "
               "OR chiave LIKE 'ricette:%') AND data < ?", (vecchi,))
        self.x("DELETE FROM avvisi_inviati WHERE chiave LIKE 'scad:%' AND CAST(substr(chiave, 6) AS INTEGER) NOT IN (SELECT id FROM lotti)")
