"""Eccezioni e utilità condivise tra i moduli."""
import json
import re


class ApiError(Exception):
    def __init__(self, status, messaggio):
        super().__init__(messaggio)
        self.status = status
        self.messaggio = messaggio


def estrai_json(testo):
    if isinstance(testo, (dict, list)):
        return testo
    testo = re.sub(r"^```(?:json)?|```$", "", (testo or "").strip(), flags=re.M).strip()
    for apri, chiudi in (("{", "}"), ("[", "]")):
        i, j = testo.find(apri), testo.rfind(chiudi)
        if i != -1 and j > i:
            try:
                return json.loads(testo[i:j + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("risposta non in formato JSON")
