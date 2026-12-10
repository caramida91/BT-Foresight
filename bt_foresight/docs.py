"""PDF-uri sintetice: generare, extragere text (PyMuPDF), parsare câmpuri, catalog.

Fiecare PDF conține identificatori expliciți (CHEIE: valoare) care sunt citiți din text și comparați
cu registrul de test. În producție ar fi nevoie de proveniența de încredere a documentului.
"""
import hashlib
import io
import re
from datetime import timedelta

import pymupdf as fitz  # PyMuPDF
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from bt_foresight import config
from bt_foresight import registry
from bt_foresight.registry import fold

BANK = "BANK"
KNOWN_TYPES = {
    "FORMULAR_A": "Formular A - cerere deschidere cont",
    "FORMULAR_B": "Formular B - FATCA/CRS + GDPR",
    "FORMULAR_C": "Formular C - beneficiari reali",
    "FORMULAR_ACTUALIZARE": "Formular actualizare date",
    "ACT_IDENTITATE": "Act de identitate",
    "DOVADA_ADRESA": "Dovadă adresă",
    "CERTIFICAT_INREGISTRARE": "Certificat de înregistrare",
    "EXTRAS_CONT": "Extras de cont",
}
REQUIRED_FIELDS = {
    "FORMULAR_A": ["CLIENT_ID", "NUME", "PRENUME", "CNP", "TIP_CONT"],
    "FORMULAR_B": ["CLIENT_ID", "CNP", "REZIDENTA_FISCALA", "GDPR_ACORD"],
    "FORMULAR_C": ["CLIENT_ID", "BENEFICIAR_REAL"],
    "FORMULAR_ACTUALIZARE": ["CLIENT_ID", "NUME", "CNP", "CAMP_ACTUALIZAT", "VALOARE_NOUA"],
    "ACT_IDENTITATE": ["CLIENT_ID", "NUME", "CNP", "DATA_EXPIRARE"],
    "DOVADA_ADRESA": ["CLIENT_ID", "NUME", "ADRESA", "DATA_DOCUMENT"],
    "CERTIFICAT_INREGISTRARE": ["CLIENT_ID", "CUI", "DENUMIRE"],
    "EXTRAS_CONT": ["TITULAR_ID", "IBAN", "PERIOADA"],
}
NEEDS_SIGNATURE = {"FORMULAR_A", "FORMULAR_B", "FORMULAR_C", "FORMULAR_ACTUALIZARE"}


# ---------------------------------------------------------------- PDF low level
def make_pdf(title: str, fields: list[tuple[str, str]]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)  # invariant => PDF determinist (hash stabil)
    w, h = A4
    c.setFillColorRGB(1, 0.8, 0)
    c.rect(0, h - 70, w, 70, fill=1, stroke=0)
    c.setFillColorRGB(0, 0, 0)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(40, h - 42, fold(title))
    c.setFont("Helvetica", 8)
    c.drawString(40, h - 60, "DOCUMENT SINTETIC FICTIV - generat de BT Foresight (demo); nu este un document real")
    y = h - 100
    c.setFont("Helvetica", 11)
    for k, v in fields:
        c.drawString(40, y, fold(f"{k}: {v}"))
        y -= 18
        if y < 60:
            c.showPage()
            c.setFont("Helvetica", 11)
            y = h - 60
    c.save()
    return buf.getvalue()


def extract_text(data: bytes) -> str | None:
    try:
        with fitz.open(stream=data, filetype="pdf") as d:
            return "\n".join(p.get_text() for p in d)
    except Exception:
        return None


def parse_fields(text: str) -> dict:
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"^([A-Z][A-Z_]+):[ \t]*(.*)$", text or "", re.M)}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inspect(data: bytes) -> dict:
    """Analizează un fișier: lizibil? tip? câmpuri? Returnează un dict standard."""
    text = extract_text(data)
    info = {"ok": False, "reason": None, "text": text or "", "fields": {}, "doc_type": None, "hash": sha256(data)}
    if text is None or not text.strip():
        info["reason"] = "Fișier ilizibil sau inaccesibil"
        return info
    f = parse_fields(text)
    info["fields"] = f
    info["doc_type"] = f.get("TIP_DOCUMENT")
    if info["doc_type"] not in KNOWN_TYPES:
        info["reason"] = "Tip de document necunoscut"
        return info
    info["ok"] = True
    return info


# ---------------------------------------------------------------- catalog
def months_back(n: int = 6) -> list[str]:
    y, m = config.TODAY.year, config.TODAY.month
    out = []
    for _ in range(n):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        out.append(f"{y}-{m:02d}")
    return out


def new_address(c: dict) -> str:
    return f"Str. Noua {10 + int(c['client_id'][2:]) % 80}, {c['localitate']}, {c['judet']}"


def new_phone(c: dict) -> str:
    return "0700" + f"{int(c['client_id'][2:]) * 7919 % 10**6:06d}"


def old_address(c: dict) -> str:
    return f"{c['strada']} {c['nr']}, {c['localitate']}, {c['judet']}"


def _sig(s: str) -> str:
    return "PREZENTA" if s == "signed" else "ABSENTA"


def catalog_meta(key: str) -> dict:
    """Metadate (tip, proprietar, cont, perioadă, versiune) deduse din cheia de catalog."""
    p = key.split(":")
    kind = p[0]
    m = {"key": key, "owner_id": None, "account_id": None, "period": None, "version": config.FORM_VERSION}
    tpl = {"TPL_FORM_A": "FORMULAR_A", "TPL_FORM_B": "FORMULAR_B", "TPL_FORM_C": "FORMULAR_C", "TPL_FORM_UPD": "FORMULAR_ACTUALIZARE"}
    if kind in tpl:
        m.update(doc_type=tpl[kind], owner_id=BANK, version=p[1])
    elif kind == "STMT":
        m.update(doc_type="EXTRAS_CONT", owner_id=p[1], account_id=p[2], period=p[3])
    else:
        t = {"FORM_A": "FORMULAR_A", "FORM_B": "FORMULAR_B", "FORM_C": "FORMULAR_C", "FORM_UPD": "FORMULAR_ACTUALIZARE",
             "ID": "ACT_IDENTITATE", "ADDR": "DOVADA_ADRESA", "CERT": "CERTIFICAT_INREGISTRARE"}[kind]
        m.update(doc_type=t, owner_id=p[1])
    return m


def catalog_label(key: str) -> str:
    p = key.split(":")
    m = catalog_meta(key)
    base = KNOWN_TYPES[m["doc_type"]]
    k = p[0]
    if k.startswith("TPL_"):
        return f"[șablon bancă] {base} ({p[1]}){' - ÎNVECHIT' if p[1] != config.FORM_VERSION else ''}"
    if k == "STMT":
        return f"{base} {p[3]} - {p[2]} ({p[1]})"
    c = registry.customer(p[1])
    who = c["display_name"] if c else p[1]
    extra = {"signed": "semnat", "unsigned": "NESEMNAT", "incomplete": "INCOMPLET (fără CNP)", "valid": "valabil",
             "expired": "EXPIRAT", "ok": "adresă nouă", "old": "adresă VECHE (conflict)"}.get(p[2] if len(p) > 2 else "", "")
    if k == "FORM_UPD":
        extra = f"{extra}, câmp: {p[3]}"
    return f"{base} - {who} ({p[1]}){' - ' + extra if extra else ''}"


def render(key: str) -> bytes:
    p = key.split(":")
    k = p[0]
    m = catalog_meta(key)
    if k.startswith("TPL_"):
        f = [("TIP_DOCUMENT", m["doc_type"]), ("VERSIUNE", p[1]), ("CLIENT_ID", ""), ("STARE", "ȘABLON GOL - de completat și semnat de client"),
             ("INSTRUCTIUNI", "Completați, semnați și retransmiteți în același thread")]
        return make_pdf(KNOWN_TYPES[m["doc_type"]], f)
    if k == "STMT":
        c = registry.customer(p[1])
        f = [("TIP_DOCUMENT", "EXTRAS_CONT"), ("VERSIUNE", "v1"), ("TITULAR_ID", p[1]), ("TITULAR", c["display_name"]),
             ("IBAN", p[2]), ("PERIOADA", p[3]), ("MONEDA", "RON"), ("SOLD_FINAL", "FICTIV 12.345,67")]
        return make_pdf(f"Extras de cont {p[3]}", f)
    c = registry.customer(p[1])
    base = [("TIP_DOCUMENT", m["doc_type"]), ("VERSIUNE", config.FORM_VERSION), ("CLIENT_ID", c["client_id"])]
    state = p[2] if len(p) > 2 else ""
    if k == "FORM_A":
        incomplete = state == "incomplete"  # câmp obligatoriu (CNP) lipsă, dar semnat
        f = base + [("NUME", c["nume"]), ("PRENUME", c["prenume"]), ("CNP", "" if incomplete else c["CNP"]),
                    ("TIP_CLIENT", c["tip_client"]), ("TIP_CONT", "Cont curent RON"),
                    ("SEMNATURA", "PREZENTA" if incomplete else _sig(state))]
    elif k == "FORM_B":
        f = base + [("CNP", c["CNP"]), ("REZIDENTA_FISCALA", c["rezidenta_fiscala"]), ("TARA_REZIDENTA", c["tara_rezidenta_fiscala"]),
                    ("TIN", c["TIN_strain"]), ("GDPR_ACORD", "DA"), ("SEMNATURA", _sig(state))]
    elif k == "FORM_C":
        f = base + [("BENEFICIAR_REAL", c["beneficiar_real"] or f"{c['prenume']} {c['nume']}"),
                    ("PROCENT", c["procent_beneficiar_real"] or "100"), ("SEMNATURA", _sig(state))]
    elif k == "FORM_UPD":
        field = p[3]
        val = new_address(c) if field == "adresa" else new_phone(c)
        f = base + [("NUME", c["nume"]), ("CNP", c["CNP"]), ("CAMP_ACTUALIZAT", field), ("VALOARE_NOUA", val), ("SEMNATURA", _sig(state))]
    elif k == "ID":
        exp = config.TODAY - timedelta(days=30) if state == "expired" else (
            config.TODAY + timedelta(days=1500) if state == "valid" else config.TODAY)
        f = base + [("NUME", c["nume"]), ("CNP", c["CNP"]), ("SERIE_NR", f"{c['serie_act']}{c['nr_act']}"), ("DATA_EXPIRARE", exp.isoformat())]
    elif k == "ADDR":
        addr = old_address(c) if state == "old" else new_address(c)
        f = base + [("NUME", c["nume"]), ("ADRESA", addr), ("DATA_DOCUMENT", (config.TODAY - timedelta(days=20)).isoformat())]
    elif k == "CERT":
        f = base + [("CUI", c["CUI_CIF"]), ("DENUMIRE", c["denumire_firma"]), ("NR_REG_COMERT", c["nr_reg_comert"])]
    else:
        raise ValueError(key)
    return make_pdf(KNOWN_TYPES[m["doc_type"]], f)


def client_catalog(cid: str) -> list[str]:
    """Documente pe care un client sintetic le poate atașa la e-mail."""
    c = registry.customer(cid)
    keys = [f"FORM_A:{cid}:signed", f"FORM_A:{cid}:unsigned", f"FORM_A:{cid}:incomplete",
            f"FORM_B:{cid}:signed", f"FORM_B:{cid}:unsigned",
            f"FORM_UPD:{cid}:signed:adresa", f"FORM_UPD:{cid}:unsigned:adresa", f"FORM_UPD:{cid}:signed:telefon",
            f"ID:{cid}:valid", f"ID:{cid}:expired", f"ADDR:{cid}:ok", f"ADDR:{cid}:old"]
    if registry.is_business(c):
        keys += [f"CERT:{cid}", f"FORM_C:{cid}:signed"]
    return keys


def employee_catalog(cid: str) -> list[str]:
    """Documente candidate pe care angajatul le poate selecta pentru răspuns."""
    c = registry.customer(cid)
    keys = ["TPL_FORM_A:v1", "TPL_FORM_B:v1", "TPL_FORM_A:v0", "TPL_FORM_UPD:v1"]
    if registry.is_business(c):
        keys.append("TPL_FORM_C:v1")
    for a in c["accounts"]:
        keys += [f"STMT:{cid}:{a['iban']}:{per}" for per in months_back(6)]
    return keys
