"""Registrul sintetic: clienți (din CSV), adrese verificate, conturi."""
import csv
import hashlib
import re
import unicodedata
from functools import lru_cache

from bt_foresight import config


def fold(s: str) -> str:
    """Elimină diacriticele (păstrează majusculele)."""
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c))


def norm(s: str) -> str:
    """Minuscule, fără diacritice - pentru potriviri de cuvinte-cheie."""
    return fold(s).lower()


def make_iban(seed: str) -> str:
    digits = f"{int(hashlib.sha256(seed.encode()).hexdigest(), 16) % 10**16:016d}"
    bban = "BTRL" + digits
    n = "".join(str(int(c, 36)) for c in bban + "RO00")
    return f"RO{98 - int(n) % 97:02d}{bban}"


def cnp_valid(cnp: str) -> bool:
    if not cnp or len(cnp) != 13 or not cnp.isdigit():
        return False
    r = sum(int(a) * int(b) for a, b in zip(cnp[:12], "279146358279")) % 11
    return int(cnp[12]) == (1 if r == 10 else r)


def cui_valid(cui: str) -> bool:
    cui = (cui or "").upper().replace("RO", "")
    if not cui.isdigit() or not 2 <= len(cui) <= 10:
        return False
    body, ctrl = cui[:-1], int(cui[-1])
    key = [7, 5, 3, 2, 1, 7, 5, 3, 2][-len(body):]
    s = sum(int(a) * b for a, b in zip(body, key)) * 10 % 11
    return ctrl == (0 if s == 10 else s)


@lru_cache(maxsize=1)
def _load() -> dict:
    out = {}
    with open(config.CSV_PATH, encoding="utf-8-sig", newline="") as f:
        for idx, row in enumerate(csv.DictReader(f, delimiter=";")):
            cid = row["client_id"]
            local, dom = row["email"].split("@")
            row["verified_addresses"] = [row["email"]] + ([f"{local}.alt@{dom}"] if idx % 2 == 0 else [])
            accts = [{"iban": make_iban(cid + "-1"), "label": "Cont curent RON"}]
            if idx % 2 == 1 or row["scop_relatie"] == "Economii":
                accts.append({"iban": make_iban(cid + "-2"), "label": "Cont economii RON"})
            row["accounts"] = accts
            row["display_name"] = (row["denumire_firma"] if row["tip_client"] in
                                   ("Persoană juridică", "PFA", "Întreprindere individuală") and row["denumire_firma"]
                                   else f"{row['prenume']} {row['nume']}")
            row["documente_list"] = [d for d in row["documente_in_dosar"].split("|") if d]
            out[cid] = row
    return out


overlay_provider = None  # setat de store: {client_id: {câmp: valoare}} cu actualizările aprobate (baza de date demo)


def _merged(row: dict) -> dict:
    ov = overlay_provider(row["client_id"]) if overlay_provider else None
    return {**row, **ov} if ov else row


def all_customers() -> list[dict]:
    return [_merged(r) for r in _load().values()]


def customer(cid: str) -> dict | None:
    r = _load().get(cid)
    return _merged(r) if r else None


def parse_address(val: str) -> dict:
    """„Str. Noua 63, Constanta, Constanta” -> câmpurile CSV (strada, nr, localitate, judet)."""
    parts = [p.strip() for p in (val or "").split(",")]
    m = None
    if parts and parts[0]:
        m = re.match(r"^(.*?)\s+(\S+)$", parts[0])
    out = {"strada": m.group(1) if m else (parts[0] if parts else ""), "nr": m.group(2) if m else ""}
    out["localitate"] = parts[1] if len(parts) > 1 else ""
    out["judet"] = parts[2] if len(parts) > 2 else out["localitate"]
    out["cod_postal"] = ""  # necunoscut din formular; de completat de angajat
    return out


def find_by_address(addr: str) -> dict | None:
    addr = (addr or "").strip().lower()
    for c in all_customers():
        if addr in [a.lower() for a in c["verified_addresses"]]:
            return c
    return None


def account_owner(iban: str) -> dict | None:
    for c in all_customers():
        if any(a["iban"] == iban for a in c["accounts"]):
            return c
    return None


def is_business(c: dict) -> bool:
    return c["tip_client"] != "Persoană fizică"
