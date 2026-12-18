"""Lettura degli estratti conto in PDF (Cassa Rurale FVG / Cassa Centrale e carte Nexi)."""
import re
import subprocess
from datetime import date

IMPORTO = r"-?\d{1,3}(?:\.\d{3})*,\d{2}"


def importo(s: str) -> float:
    return float(s.replace(".", "").replace(",", "."))


def testo_pdf(percorso: str) -> str:
    r = subprocess.run(["pdftotext", "-layout", percorso, "-"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise ValueError("PDF non leggibile")
    return r.stdout


def riconosci(testo: str) -> str | None:
    t = testo.lower()
    if "nexi" in t and "dettaglio dei suoi movimenti" in t:
        return "nexi"
    if "estratto conto al" in t and "movimenti dare" in t:
        return "cassa_rurale"
    return None


# --- Cassa Rurale / Cassa Centrale ------------------------------------------------
RIGA_CR = re.compile(rf"^\s{{0,12}}(\d{{2}}\.\d{{2}}\.\d{{4}})\s+(?:(\d{{2}}\.\d{{2}}\.\d{{4}})\s+)?({IMPORTO})(\s+)(\S.*)$")
FINE_PAGINA = ("Credito Cooperativo", "Sede Legale", "Tel. 0481", "Cod.Fisc.", "Iscrizione al Registro", "Imposta di bollo assolta",
               "oggetto, il presente", "rettificare le risultanze", "Pagina ", "Estratto conto al", "Conto n.", "Gentile cliente")


def leggi_cassa_rurale(testo: str):
    movimenti, cur, attivo = [], None, False
    saldo_iniziale = saldo_finale = None
    for riga in testo.splitlines():
        if "DATA OPERAZIONE" in riga and "DESCRIZIONE" in riga:
            attivo = True
            continue
        if not attivo:
            continue
        if any(x in riga for x in FINE_PAGINA):
            cur = None
            if "Gentile cliente" in riga:
                attivo = False
            continue
        m = RIGA_CR.match(riga)
        if m:
            data_op, _valuta, imp, spazio, desc = m.groups()
            d = date(int(data_op[6:]), int(data_op[3:5]), int(data_op[:2]))
            if desc.strip().startswith("Saldo iniziale"):
                saldo_iniziale = importo(imp)
                cur = None
                continue
            if desc.strip().startswith("Saldo finale"):
                saldo_finale = importo(imp)
                cur = None
                continue
            # la colonna AVERE è attaccata alla descrizione, la colonna DARE è separata da molti spazi
            entrata = len(spazio) <= 2
            cur = {"data": d.isoformat(), "importo": importo(imp), "entrata": entrata, "titolo": desc.strip(), "righe": []}
            movimenti.append(cur)
            continue
        if cur is not None and riga.strip() and len(riga) - len(riga.lstrip()) >= 30:
            cur["righe"].append(" ".join(riga.split()))
    for m in movimenti:
        m["dettaglio"] = " ".join(m.pop("righe"))
        m["descrizione"] = f"{m['titolo']} {m['dettaglio']}".strip()
    return {"tipo": "cassa_rurale", "movimenti": movimenti, "saldo_iniziale": saldo_iniziale, "saldo_finale": saldo_finale}


def controlla_saldi(r):
    if r["saldo_iniziale"] is None or r["saldo_finale"] is None:
        return None
    calcolato = r["saldo_iniziale"] + sum(m["importo"] if m["entrata"] else -m["importo"] for m in r["movimenti"])
    return abs(calcolato - r["saldo_finale"]) < 0.01


# --- Nexi -------------------------------------------------------------------------
RIGA_NEXI = re.compile(rf"^\s{{0,6}}(\d{{2}}/\d{{2}}/\d{{2}})\s+(.+?)\s{{2,}}({IMPORTO})(?:\s|$)")


def leggi_nexi(testo: str):
    movimenti, attivo, totale_spese, addebito = [], False, None, None
    for riga in testo.splitlines():
        if "TOTALE ADDEBITO SUL SUO C/C" in riga:
            m = re.search(IMPORTO, riga.split("C/C", 1)[1])
            addebito = importo(m.group(0)) if m else None
        if "DETTAGLIO DEI SUOI MOVIMENTI" in riga:
            attivo = True
            continue
        if not attivo:
            continue
        if "TOTALE SPESE" in riga:
            m = re.search(IMPORTO, riga)
            totale_spese = importo(m.group(0)) if m else None
            attivo = False
            continue
        m = RIGA_NEXI.match(riga)
        if m:
            d, desc, imp = m.groups()
            gg, mm, aa = d.split("/")
            valore = importo(imp)
            movimenti.append({"data": date(2000 + int(aa), int(mm), int(gg)).isoformat(), "importo": abs(valore),
                              "entrata": valore < 0, "descrizione": " ".join(desc.split()), "titolo": " ".join(desc.split())})
    return {"tipo": "nexi", "movimenti": movimenti, "totale_spese": totale_spese, "addebito": addebito}


def intestatario(testo: str):
    """Nome dell'intestatario (in maiuscolo) letto dall'estratto."""
    m = re.search(r"TITOLARE\s*\n\s*([A-Z][A-Z' ]+?)\s{2,}", testo)
    if m:
        return m.group(1).strip()
    for riga in testo.splitlines()[:40]:
        r = riga.strip()
        if re.fullmatch(r"[A-Z][A-Z']+(?: [A-Z][A-Z']+){1,3}", r) and not re.search(r"CONTI|CORRENTI|FILIALE|EURO|COORDINATE|IBAN|BIC", r):
            return r
    return None


def leggi(percorso: str):
    testo = testo_pdf(percorso)
    tipo = riconosci(testo)
    if tipo == "nexi":
        return {**leggi_nexi(testo), "intestatario": intestatario(testo)}
    if tipo == "cassa_rurale":
        return {**leggi_cassa_rurale(testo), "intestatario": intestatario(testo)}
    raise ValueError("Formato non riconosciuto: per ora leggo gli estratti Cassa Rurale e Nexi")
