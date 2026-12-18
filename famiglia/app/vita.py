"""Famiglia: crescita dei bimbi (curve OMS), compleanni e regali, attività dei bimbi."""
import json
import math
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from errori import ApiError

SCHEMA = """
CREATE TABLE IF NOT EXISTS bimbi(nome TEXT PRIMARY KEY, nascita TEXT, sesso TEXT);
CREATE TABLE IF NOT EXISTS misure(
  id INTEGER PRIMARY KEY, bambino TEXT NOT NULL, data TEXT NOT NULL, peso REAL, altezza REAL, nota TEXT
);
CREATE INDEX IF NOT EXISTS ix_misure ON misure(bambino, data);
CREATE TABLE IF NOT EXISTS compleanni(
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, giorno INTEGER NOT NULL, mese INTEGER NOT NULL, anno INTEGER,
  relazione TEXT, idee TEXT, nota TEXT
);
CREATE TABLE IF NOT EXISTS attivita(
  id INTEGER PRIMARY KEY, titolo TEXT NOT NULL, bambini TEXT, ricorrente INTEGER NOT NULL DEFAULT 1,
  giorni TEXT, data TEXT, ora_inizio TEXT, ora_fine TEXT, luogo TEXT, porta TEXT, ritira TEXT,
  dal TEXT, al TEXT, nota TEXT, attiva INTEGER NOT NULL DEFAULT 1
);
"""
GIORNI_BREVI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]
OMS = json.loads((Path(__file__).parent / "oms.json").read_text())


def _cdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def mesi_tra(nascita: date, giorno: date):
    return (giorno - nascita).days / 30.4375


def lms(indicatore, sesso, mesi):
    tab = OMS[indicatore][sesso]
    if mesi < 0 or mesi > len(tab) - 1:
        return None
    i = int(mesi)
    f = mesi - i
    a = tab[i]
    b = tab[min(i + 1, len(tab) - 1)]
    return [a[k] + (b[k] - a[k]) * f for k in range(3)]


def zscore(indicatore, sesso, mesi, valore):
    p = lms(indicatore, sesso, mesi)
    if not p or not valore:
        return None
    L, M, S = p
    return math.log(valore / M) / S if abs(L) < 1e-9 else ((valore / M) ** L - 1) / (L * S)


def valore_al(indicatore, sesso, mesi, z):
    p = lms(indicatore, sesso, mesi)
    if not p:
        return None
    L, M, S = p
    return M * math.exp(S * z) if abs(L) < 1e-9 else M * (1 + L * S * z) ** (1 / L)


def curve(indicatore, sesso, fino_mesi=60):
    """Percentili 3, 15, 50, 85, 97 mese per mese (per il grafico)."""
    zs = {"p3": -1.881, "p15": -1.036, "p50": 0, "p85": 1.036, "p97": 1.881}
    return {k: [round(valore_al(indicatore, sesso, m, z), 2) for m in range(0, min(60, fino_mesi) + 1)] for k, z in zs.items()}


class Vita:
    def __init__(self, fam):
        self.fam = fam
        self.db = fam.db
        self.db.cx.executescript(SCHEMA)
        col = {r["name"] for r in self.db.q("PRAGMA table_info(scadenze)")}
        if "km" not in col:
            self.db.x("ALTER TABLE scadenze ADD COLUMN km INTEGER")
        for b in fam.bambini:
            self.db.x("INSERT OR IGNORE INTO bimbi(nome) VALUES (?)", (b,))

    # ---------------- crescita ----------------
    def bimbi(self):
        out = []
        for b in self.db.q("SELECT * FROM bimbi ORDER BY nascita IS NULL, nascita"):
            misure = self.db.q("SELECT * FROM misure WHERE bambino = ? ORDER BY data", (b["nome"],))
            nasc = date.fromisoformat(b["nascita"]) if b["nascita"] else None
            for m in misure:
                if nasc and b["sesso"] in ("m", "f"):
                    mesi = mesi_tra(nasc, date.fromisoformat(m["data"]))
                    m["mesi"] = round(mesi, 2)
                    for ind, campo in (("wfa", "peso"), ("lhfa", "altezza")):
                        z = zscore(ind, b["sesso"], mesi, m[campo]) if m[campo] else None
                        m[f"perc_{campo}"] = round(_cdf(z) * 100) if z is not None else None
            ultimo_peso = next((m for m in reversed(misure) if m["peso"]), None)
            ultima_alt = next((m for m in reversed(misure) if m["altezza"]), None)
            eta_mesi = mesi_tra(nasc, date.today()) if nasc else None
            out.append({**b, "misure": misure, "eta_mesi": round(eta_mesi, 1) if eta_mesi is not None else None,
                        "peso": ultimo_peso, "altezza": ultima_alt,
                        "curve": {"peso": curve("wfa", b["sesso"]), "altezza": curve("lhfa", b["sesso"])} if b["sesso"] in ("m", "f") else None})
        return out

    def salva_bimbo(self, nome, nascita, sesso):
        if sesso not in ("m", "f", None, ""):
            raise ApiError(400, "Sesso non valido")
        self.db.x("INSERT INTO bimbi(nome, nascita, sesso) VALUES (?,?,?) ON CONFLICT(nome) DO UPDATE SET nascita = excluded.nascita, sesso = excluded.sesso",
                  (nome, nascita or None, sesso or None))

    def aggiungi_misura(self, d):
        bambino = (d.get("bambino") or "").strip()
        giorno = d.get("data") or date.today().isoformat()
        try:
            date.fromisoformat(giorno)
        except ValueError:
            raise ApiError(400, "Data non valida")
        peso = _num(d.get("peso"))
        alt = _num(d.get("altezza"))
        if not bambino or (peso is None and alt is None):
            raise ApiError(400, "Scrivi peso o altezza")
        if peso is not None and not 0.5 <= peso <= 120:
            raise ApiError(400, "Peso non valido (kg)")
        if alt is not None and not 30 <= alt <= 200:
            raise ApiError(400, "Altezza non valida (cm)")
        self.db.x("INSERT INTO misure(bambino, data, peso, altezza, nota) VALUES (?,?,?,?,?)",
                  (bambino, giorno, peso, alt, (d.get("nota") or "").strip()[:120] or None))
        return peso

    # ---------------- compleanni ----------------
    def compleanni(self):
        oggi = date.today()
        out = []
        for c in self.db.q("SELECT * FROM compleanni"):
            try:
                prossimo = date(oggi.year, c["mese"], c["giorno"])
            except ValueError:  # 29 febbraio
                prossimo = date(oggi.year, 3, 1)
            if prossimo < oggi:
                try:
                    prossimo = date(oggi.year + 1, c["mese"], c["giorno"])
                except ValueError:
                    prossimo = date(oggi.year + 1, 3, 1)
            c["prossimo"] = prossimo.isoformat()
            c["giorni"] = (prossimo - oggi).days
            c["anni"] = prossimo.year - c["anno"] if c["anno"] else None
            out.append(c)
        return sorted(out, key=lambda c: c["giorni"])

    def salva_compleanno(self, cid, d):
        nome = (d.get("nome") or "").strip()[:60]
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(d.get("data") or ""))
        if not nome or not m:
            raise ApiError(400, "Scrivi nome e data")
        anno = int(m.group(1)) if d.get("anno_noto", True) not in (False, "0", 0, "false") else None
        vals = (nome, int(m.group(3)), int(m.group(2)), anno, (d.get("relazione") or "").strip()[:40] or None,
                (d.get("idee") or "").strip()[:500] or None, (d.get("nota") or "").strip()[:200] or None)
        if cid:
            self.db.x("UPDATE compleanni SET nome=?, giorno=?, mese=?, anno=?, relazione=?, idee=?, nota=? WHERE id = ?", vals + (cid,))
        else:
            self.db.x("INSERT INTO compleanni(nome, giorno, mese, anno, relazione, idee, nota) VALUES (?,?,?,?,?,?,?)", vals)

    # ---------------- attività ----------------
    def attivita(self, tutte=False):
        righe = self.db.q("SELECT * FROM attivita %s ORDER BY ricorrente DESC, ora_inizio" % ("" if tutte else "WHERE attiva = 1"))
        for a in righe:
            a["giorni_lista"] = [int(x) for x in (a["giorni"] or "").split(",") if x.strip().isdigit()]
        return righe

    def attivita_del(self, giorno: date):
        out = []
        for a in self.attivita():
            if a["ricorrente"]:
                if giorno.weekday() not in a["giorni_lista"]:
                    continue
                if (a["dal"] and giorno.isoformat() < a["dal"]) or (a["al"] and giorno.isoformat() > a["al"]):
                    continue
                if self.fam.db.menu_del(giorno).get("stato") == "chiuso" and re.search(r"asilo|scuola", a["titolo"], re.I):
                    continue
            elif a["data"] != giorno.isoformat():
                continue
            out.append(a)
        return sorted(out, key=lambda a: a["ora_inizio"] or "")

    def salva_attivita(self, aid, d, ora_hhmm):
        titolo = (d.get("titolo") or "").strip()[:60]
        if not titolo:
            raise ApiError(400, "Scrivi l'attività")
        ricorrente = 1 if d.get("ricorrente") in (True, 1, "1", "true") else 0
        giorni = ",".join(str(int(x)) for x in (d.get("giorni") or []) if str(x).isdigit() and 0 <= int(x) <= 6)
        data = d.get("data") or None
        if ricorrente and not giorni:
            raise ApiError(400, "Scegli i giorni della settimana")
        if not ricorrente and not data:
            raise ApiError(400, "Scegli la data")
        bambini = ", ".join(x for x in (d.get("bambini") or []) if x)[:120] or None
        vals = (titolo, bambini, ricorrente, giorni or None, None if ricorrente else data, ora_hhmm(d.get("ora_inizio")),
                ora_hhmm(d.get("ora_fine")), (d.get("luogo") or "").strip()[:80] or None, (d.get("porta") or "").strip()[:40] or None,
                (d.get("ritira") or "").strip()[:40] or None, d.get("dal") or None, d.get("al") or None,
                (d.get("nota") or "").strip()[:200] or None)
        if aid:
            self.db.x("UPDATE attivita SET titolo=?, bambini=?, ricorrente=?, giorni=?, data=?, ora_inizio=?, ora_fine=?, luogo=?, porta=?, "
                      "ritira=?, dal=?, al=?, nota=? WHERE id = ?", vals + (aid,))
        else:
            self.db.x("INSERT INTO attivita(titolo, bambini, ricorrente, giorni, data, ora_inizio, ora_fine, luogo, porta, ritira, dal, al, nota) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", vals)

    @staticmethod
    def frase_attivita(a):
        s = a["titolo"] + (f" ({a['bambini']})" if a["bambini"] else "")
        if a["ora_inizio"]:
            s += f" alle {a['ora_inizio']}"
        chi = []
        if a["porta"]:
            chi.append(f"porta {a['porta']}")
        if a["ritira"]:
            chi.append(f"ritira {a['ritira']}")
        return s + (f", {' e '.join(chi)}" if chi else "")


def _num(v):
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        raise ApiError(400, f"Numero non valido: {v}")
