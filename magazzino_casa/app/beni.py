"""Garanzie e manuali degli oggetti di casa; patrimonio (conti, debiti, straordinari)."""
import base64
import re
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from errori import ApiError

SCHEMA = """
CREATE TABLE IF NOT EXISTS garanzie(
  id INTEGER PRIMARY KEY, oggetto TEXT NOT NULL, marca TEXT, modello TEXT, negozio TEXT, acquisto TEXT NOT NULL,
  mesi INTEGER NOT NULL DEFAULT 24, prezzo REAL, scontrino TEXT, manuale TEXT, nota TEXT, spesa_id INTEGER,
  archiviata INTEGER NOT NULL DEFAULT 0, creata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS debiti(
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, residuo REAL NOT NULL, rata REAL, fine TEXT, aggiornato TEXT NOT NULL, nota TEXT
);
CREATE TABLE IF NOT EXISTS patrimonio_storico(mese TEXT PRIMARY KEY, conti REAL, debiti REAL, netto REAL, straordinari REAL);
"""
TIPI_FILE = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf"}


def piu_mesi(d: date, mesi: int):
    m = d.month - 1 + mesi
    anno, mese = d.year + m // 12, m % 12 + 1
    for g in (d.day, 30, 29, 28):
        try:
            return date(anno, mese, g)
        except ValueError:
            continue


class Beni:
    def __init__(self, mag, cartella: Path):
        self.mag = mag
        self.db = mag.db
        self.cartella = cartella
        cartella.mkdir(parents=True, exist_ok=True)
        self.db.cx.executescript(SCHEMA)

    # ================= garanzie =================
    def garanzie(self):
        oggi = date.today()
        out = self.db.q("SELECT * FROM garanzie ORDER BY archiviata, acquisto DESC")
        for g in out:
            fine = piu_mesi(date.fromisoformat(g["acquisto"]), g["mesi"])
            g["scade"] = fine.isoformat()
            g["giorni"] = (fine - oggi).days
        return out

    def salva_garanzia(self, gid, d):
        oggetto = (d.get("oggetto") or "").strip()[:80]
        try:
            acquisto = date.fromisoformat(str(d.get("acquisto"))[:10]).isoformat()
        except ValueError:
            raise ApiError(400, "Data d'acquisto non valida")
        if not oggetto:
            raise ApiError(400, "Scrivi cos'è")
        try:
            mesi = int(d.get("mesi") or 24)
            prezzo = float(str(d["prezzo"]).replace(",", ".")) if d.get("prezzo") not in (None, "") else None
        except ValueError:
            raise ApiError(400, "Controlla mesi e prezzo")
        if not 1 <= mesi <= 240:
            raise ApiError(400, "Durata tra 1 e 240 mesi")
        vals = (oggetto, (d.get("marca") or "").strip()[:40] or None, (d.get("modello") or "").strip()[:60] or None,
                (d.get("negozio") or "").strip()[:60] or None, acquisto, mesi, prezzo, (d.get("nota") or "").strip()[:300] or None,
                1 if d.get("archiviata") in (True, 1, "1", "true") else 0)
        if gid:
            self.db.x("UPDATE garanzie SET oggetto=?, marca=?, modello=?, negozio=?, acquisto=?, mesi=?, prezzo=?, nota=?, archiviata=? WHERE id = ?",
                      vals + (gid,))
            return gid
        return self.db.x("INSERT INTO garanzie(oggetto, marca, modello, negozio, acquisto, mesi, prezzo, nota, archiviata, spesa_id, creata) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?)", vals + (d.get("spesa_id"), datetime.now().isoformat(timespec="seconds"))).lastrowid

    def allega(self, gid, campo, dati_url):
        if campo not in ("scontrino", "manuale"):
            raise ApiError(400, "Allegato non valido")
        g = self.db.one("SELECT * FROM garanzie WHERE id = ?", (gid,))
        if not g:
            raise ApiError(404, "Garanzia non trovata")
        m = re.match(r"data:([\w/+.-]+);base64,(.+)", dati_url or "", re.S)
        if not m or m.group(1) not in TIPI_FILE:
            raise ApiError(400, "Serve una foto o un PDF")
        contenuto = base64.b64decode(m.group(2))
        if len(contenuto) > 15_000_000:
            raise ApiError(413, "File troppo grande (max 15 MB)")
        nome = f"{uuid.uuid4().hex}.{TIPI_FILE[m.group(1)]}"
        (self.cartella / nome).write_bytes(contenuto)
        if g[campo]:
            (self.cartella / g[campo]).unlink(missing_ok=True)
        self.db.x(f"UPDATE garanzie SET {campo} = ? WHERE id = ?", (nome, gid))

    def elimina_garanzia(self, gid):
        g = self.db.one("SELECT * FROM garanzie WHERE id = ?", (gid,))
        if g:
            for campo in ("scontrino", "manuale"):
                if g[campo]:
                    (self.cartella / g[campo]).unlink(missing_ok=True)
            self.db.x("DELETE FROM garanzie WHERE id = ?", (gid,))

    def file(self, nome):
        f = self.cartella / nome
        if not re.fullmatch(r"[0-9a-f]{32}\.(jpg|png|webp|pdf)", nome) or not f.exists():
            return None
        return f

    async def avvisi(self):
        for g in self.garanzie():
            if g["archiviata"]:
                continue
            for soglia in (60, 0):
                k = f"gar:{g['id']}:{g['scade']}:{soglia}"
                if 0 <= g["giorni"] <= soglia and not self.db.avviso_inviato(k):
                    self.db.segna_avviso(f"gar:{g['id']}:{g['scade']}:60")
                    self.db.segna_avviso(k)
                    quando = "oggi" if g["giorni"] == 0 else f"tra {g['giorni']} giorni"
                    await self.mag.notifica(f"🧾 Garanzia in scadenza: {g['oggetto']}",
                                            f"Scade {quando} ({date.fromisoformat(g['scade']).strftime('%d/%m/%Y')}). "
                                            "Se ha qualche difetto, è il momento di farlo vedere.", tag=f"mag_gar_{g['id']}", gruppo="garanzie")
                    break

    # ================= patrimonio =================
    def debiti(self):
        return self.db.q("SELECT * FROM debiti ORDER BY residuo DESC")

    def salva_debito(self, did, d):
        nome = (d.get("nome") or "").strip()[:60]
        try:
            residuo = float(str(d.get("residuo")).replace(",", "."))
            rata = float(str(d["rata"]).replace(",", ".")) if d.get("rata") not in (None, "") else None
        except (TypeError, ValueError):
            raise ApiError(400, "Scrivi il debito residuo")
        if not nome or residuo < 0:
            raise ApiError(400, "Nome e residuo sono obbligatori")
        vals = (nome, residuo, rata, d.get("fine") or None, datetime.now().date().isoformat(), (d.get("nota") or "").strip()[:200] or None)
        if did:
            self.db.x("UPDATE debiti SET nome=?, residuo=?, rata=?, fine=?, aggiornato=?, nota=? WHERE id = ?", vals + (did,))
        else:
            self.db.x("INSERT INTO debiti(nome, residuo, rata, fine, aggiornato, nota) VALUES (?,?,?,?,?,?)", vals)

    def patrimonio(self):
        sp = self.mag.conti.sp
        oggi = date.today()
        conti = self.db.q("SELECT i.chi, i.saldo, i.saldo_data FROM importazioni i JOIN (SELECT chi, MAX(saldo_data) AS d FROM importazioni "
                          "WHERE tipo = 'cassa_rurale' AND saldo IS NOT NULL GROUP BY chi) u ON u.chi = i.chi AND u.d = i.saldo_data "
                          "WHERE i.tipo = 'cassa_rurale' AND i.saldo IS NOT NULL GROUP BY i.chi")
        debiti = self.debiti()
        anno = f"{oggi.year}-01-01"
        stra = [s for s in sp.tra(anno, oggi.isoformat()) if sp.entrata_valida(s) and (s.get("categoria") or "").lower().startswith("straordinar")]
        per_mese = {}
        for s in stra:
            per_mese[s["data"][:7]] = per_mese.get(s["data"][:7], 0) + s["importo"]
        tot_conti = round(sum(c["saldo"] for c in conti), 2)
        tot_debiti = round(sum(d["residuo"] for d in debiti), 2)
        netto = round(tot_conti - tot_debiti, 2)
        tot_stra = round(sum(s["importo"] for s in stra), 2)
        if conti or debiti:
            self.db.x("INSERT OR REPLACE INTO patrimonio_storico(mese, conti, debiti, netto, straordinari) VALUES (?,?,?,?,?)",
                      (oggi.strftime("%Y-%m"), tot_conti, tot_debiti, netto, tot_stra))
        return {"conti": conti, "debiti": debiti, "totale_conti": tot_conti, "totale_debiti": tot_debiti, "netto": netto,
                "rate_mese": round(sum(d["rata"] or 0 for d in debiti), 2),
                "straordinari": {"anno": tot_stra, "per_mese": dict(sorted(per_mese.items())),
                                 "per_persona": {chi: round(sum(s["importo"] for s in stra if s["chi"] == chi), 2) for chi in {s["chi"] for s in stra}}},
                "storico": self.db.q("SELECT * FROM patrimonio_storico ORDER BY mese DESC LIMIT 24")[::-1]}
