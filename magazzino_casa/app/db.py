"""Archivio SQLite del Magazzino Casa."""
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta

CATEGORIE = ["Alimentari", "Casa", "Persona"]
POSIZIONI_DEFAULT = ["Dispensa", "Frigo", "Congelatore", "Bagno", "Lavanderia", "Ripostiglio"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS posizioni(
  id INTEGER PRIMARY KEY,
  nome TEXT UNIQUE NOT NULL,
  ordine INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS prodotti(
  id INTEGER PRIMARY KEY,
  nome TEXT NOT NULL,
  marca TEXT,
  categoria TEXT NOT NULL DEFAULT 'Alimentari',
  posizione_id INTEGER REFERENCES posizioni(id) ON DELETE SET NULL,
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
  data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_movimenti_prodotto ON movimenti(prodotto_id);
CREATE TABLE IF NOT EXISTS prezzi(
  id INTEGER PRIMARY KEY,
  prodotto_id INTEGER NOT NULL REFERENCES prodotti(id) ON DELETE CASCADE,
  prezzo REAL NOT NULL,
  fonte TEXT NOT NULL,
  nota TEXT,
  data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS offerte(
  id INTEGER PRIMARY KEY,
  prodotto_id INTEGER REFERENCES prodotti(id) ON DELETE SET NULL,
  asin TEXT,
  titolo TEXT,
  prezzo REAL,
  link TEXT,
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
"""

CAMPI_PRODOTTO = [
    "nome", "marca", "categoria", "posizione_id", "unita", "scorta_min", "barcode",
    "asin", "link_amazon", "prezzo_target", "foto", "nome_lista", "note",
]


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
        self.cx.executescript(SCHEMA)
        if not self.one("SELECT id FROM posizioni LIMIT 1"):
            for i, nome in enumerate(POSIZIONI_DEFAULT):
                self.x("INSERT INTO posizioni(nome, ordine) VALUES (?, ?)", (nome, i))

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

    # --- posizioni -----------------------------------------------------
    def posizioni(self):
        return self.q("SELECT id, nome FROM posizioni ORDER BY ordine, nome")

    def aggiungi_posizione(self, nome):
        ordine = (self.one("SELECT MAX(ordine) m FROM posizioni") or {}).get("m") or 0
        cur = self.x("INSERT INTO posizioni(nome, ordine) VALUES (?, ?)", (nome, ordine + 1))
        return cur.lastrowid

    def elimina_posizione(self, pid):
        self.x("DELETE FROM posizioni WHERE id = ?", (pid,))

    # --- prodotti ------------------------------------------------------
    _SELECT = """
      SELECT p.*, pos.nome AS posizione,
        COALESCE((SELECT SUM(quantita) FROM lotti l WHERE l.prodotto_id = p.id AND l.quantita > 0), 0) AS giacenza,
        (SELECT MIN(scadenza) FROM lotti l WHERE l.prodotto_id = p.id AND l.quantita > 0 AND l.scadenza IS NOT NULL) AS prossima_scadenza,
        (SELECT prezzo FROM prezzi pr WHERE pr.prodotto_id = p.id ORDER BY pr.data DESC, pr.id DESC LIMIT 1) AS ultimo_prezzo
      FROM prodotti p LEFT JOIN posizioni pos ON pos.id = p.posizione_id
    """

    @staticmethod
    def _arricchisci(p):
        p["giacenza"] = arrotonda(p["giacenza"])
        p["scorta_min"] = arrotonda(p["scorta_min"])
        p["sotto_scorta"] = bool(p["scorta_min"] and p["giacenza"] <= p["scorta_min"])
        return p

    def prodotti(self, ids=None):
        sql = self._SELECT + " WHERE p.attivo = 1"
        args = ()
        if ids:
            sql += " AND p.id IN (%s)" % ",".join("?" * len(ids))
            args = tuple(ids)
        sql += " ORDER BY p.nome COLLATE NOCASE"
        return [self._arricchisci(p) for p in self.q(sql, args)]

    def prodotto(self, pid):
        p = self.one(self._SELECT + " WHERE p.id = ? AND p.attivo = 1", (pid,))
        return self._arricchisci(p) if p else None

    def prodotto_da_barcode(self, code):
        r = self.one("SELECT id FROM prodotti WHERE barcode = ? AND attivo = 1", (code,))
        return self.prodotto(r["id"]) if r else None

    def prodotto_da_asin(self, asin):
        r = self.one("SELECT id FROM prodotti WHERE asin = ? AND attivo = 1", (asin,))
        return self.prodotto(r["id"]) if r else None

    def crea_prodotto(self, dati):
        campi = [c for c in CAMPI_PRODOTTO if c in dati]
        cur = self.x(
            "INSERT INTO prodotti(%s, creato) VALUES (%s, ?)" % (",".join(campi), ",".join("?" * len(campi))),
            tuple(dati[c] for c in campi) + (ora(),),
        )
        return cur.lastrowid

    def aggiorna_prodotto(self, pid, dati):
        campi = [c for c in CAMPI_PRODOTTO if c in dati]
        if not campi:
            return
        self.x(
            "UPDATE prodotti SET %s WHERE id = ?" % ",".join(f"{c} = ?" for c in campi),
            tuple(dati[c] for c in campi) + (pid,),
        )

    def archivia_prodotto(self, pid):
        self.x("UPDATE prodotti SET attivo = 0, barcode = NULL WHERE id = ?", (pid,))

    def dettaglio(self, pid):
        p = self.prodotto(pid)
        if not p:
            return None
        p["lotti"] = [
            {**l, "quantita": arrotonda(l["quantita"])}
            for l in self.q(
                "SELECT id, quantita, scadenza, creato FROM lotti WHERE prodotto_id = ? AND quantita > 0 "
                "ORDER BY scadenza IS NULL, scadenza, id",
                (pid,),
            )
        ]
        p["movimenti"] = [
            {**m, "quantita": arrotonda(m["quantita"])}
            for m in self.q(
                "SELECT tipo, quantita, origine, data FROM movimenti WHERE prodotto_id = ? ORDER BY id DESC LIMIT 20",
                (pid,),
            )
        ]
        p["prezzi"] = self.q(
            "SELECT prezzo, fonte, nota, data FROM prezzi WHERE prodotto_id = ? ORDER BY data DESC, id DESC LIMIT 20",
            (pid,),
        )
        return p

    # --- movimenti -----------------------------------------------------
    def _giacenza(self, pid):
        return (self.one("SELECT COALESCE(SUM(quantita), 0) g FROM lotti WHERE prodotto_id = ? AND quantita > 0", (pid,)) or {"g": 0})["g"]

    def carica(self, pid, quantita, scadenza=None, origine="manuale"):
        with self.tx():
            self.x("INSERT INTO lotti(prodotto_id, quantita, scadenza, creato) VALUES (?, ?, ?, ?)",
                   (pid, quantita, scadenza, ora()))
            self.x("INSERT INTO movimenti(prodotto_id, tipo, quantita, origine, data) VALUES (?, 'carico', ?, ?, ?)",
                   (pid, quantita, origine, ora()))

    def scarica(self, pid, quantita, origine="manuale"):
        """Scarica in ordine di scadenza (prima i lotti che scadono prima). Restituisce la quantità scaricata."""
        resto = quantita
        with self.tx():
            lotti = self.q(
                "SELECT id, quantita FROM lotti WHERE prodotto_id = ? AND quantita > 0 "
                "ORDER BY scadenza IS NULL, scadenza, id",
                (pid,),
            )
            for l in lotti:
                if resto <= 1e-9:
                    break
                prendi = min(resto, l["quantita"])
                self.x("UPDATE lotti SET quantita = quantita - ? WHERE id = ?", (prendi, l["id"]))
                resto -= prendi
            fatto = quantita - max(resto, 0)
            if fatto > 0:
                self.x("INSERT INTO movimenti(prodotto_id, tipo, quantita, origine, data) VALUES (?, 'scarico', ?, ?, ?)",
                       (pid, fatto, origine, ora()))
            self.x("DELETE FROM lotti WHERE prodotto_id = ? AND quantita <= 0.0000001", (pid,))
        return fatto

    def imposta(self, pid, nuova, scadenza=None):
        attuale = self._giacenza(pid)
        diff = nuova - attuale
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

    def lotti_in_scadenza(self, entro: date):
        return self.q(
            "SELECT l.id, l.quantita, l.scadenza, p.id AS prodotto_id, p.nome, p.unita, pos.nome AS posizione "
            "FROM lotti l JOIN prodotti p ON p.id = l.prodotto_id LEFT JOIN posizioni pos ON pos.id = p.posizione_id "
            "WHERE p.attivo = 1 AND l.quantita > 0 AND l.scadenza IS NOT NULL AND l.scadenza <= ? "
            "ORDER BY l.scadenza",
            (entro.isoformat(),),
        )

    # --- prezzi e offerte ----------------------------------------------
    def aggiungi_prezzo(self, pid, prezzo, fonte="manuale", nota=None):
        self.x("INSERT INTO prezzi(prodotto_id, prezzo, fonte, nota, data) VALUES (?, ?, ?, ?, ?)",
               (pid, prezzo, fonte, nota, ora()))

    def registra_offerta(self, pid, asin, titolo, prezzo, link):
        self.x("INSERT INTO offerte(prodotto_id, asin, titolo, prezzo, link, data) VALUES (?, ?, ?, ?, ?, ?)",
               (pid, asin, titolo, prezzo, link, ora()))

    def offerte_recenti(self, giorni=30):
        dal = (datetime.now() - timedelta(days=giorni)).isoformat(timespec="seconds")
        return self.q(
            "SELECT o.*, p.nome AS prodotto FROM offerte o LEFT JOIN prodotti p ON p.id = o.prodotto_id "
            "WHERE o.data >= ? ORDER BY o.data DESC LIMIT 50",
            (dal,),
        )

    # --- domande di quantità (notifiche) -------------------------------
    def nuova_domanda(self, pid, testo):
        return self.x("INSERT INTO domande(prodotto_id, testo, creato) VALUES (?, ?, ?)", (pid, testo, ora())).lastrowid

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
        self.x("INSERT OR REPLACE INTO avvisi_inviati(chiave, data) VALUES (?, ?)", (chiave, ora()))

    def cancella_avviso(self, chiave):
        self.x("DELETE FROM avvisi_inviati WHERE chiave = ?", (chiave,))

    def pulizia(self):
        limite = (datetime.now() - timedelta(days=3)).isoformat(timespec="seconds")
        self.x("DELETE FROM domande WHERE creato < ?", (limite,))
        vecchi = (datetime.now() - timedelta(days=60)).isoformat(timespec="seconds")
        self.x("DELETE FROM avvisi_inviati WHERE (chiave LIKE 'giro:%' OR chiave LIKE 'keepa:%') AND data < ?", (vecchi,))
        self.x("DELETE FROM avvisi_inviati WHERE chiave LIKE 'scad:%' AND CAST(substr(chiave, 6) AS INTEGER) NOT IN (SELECT id FROM lotti)")
