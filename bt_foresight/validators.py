"""Validatoare DETERMINISTE: identitate, autorizare, titular, destinatari, documente, acoperirea cerințelor.

Contractul unei constatări (issue): code, severity (BLOCK|REVIEW|INFO), source, evidence, expected, actual,
suggested_action (+ key pentru un issue_id stabil). Statusul final se calculează EXCLUSIV din reguli;
analiza semantică (Claude) poate adăuga cel mult constatări REVIEW și nu poate anula un hard stop.
"""
import re
from datetime import date, timedelta

from bt_foresight import config
from bt_foresight import docs
from bt_foresight import registry
from bt_foresight import store
from bt_foresight.registry import norm

TYPE_KEYWORDS = {
    "FORMULAR_A": ["formular a", "formularul a"],
    "FORMULAR_B": ["formular b", "formularul b"],
    "FORMULAR_C": ["formular c", "formularul c"],
    "FORMULAR_ACTUALIZARE": ["formular de actualizare", "formularul de actualizare", "formular actualizare"],
    "ACT_IDENTITATE": ["act de identitate", "actul de identitate", "buletin", "carte de identitate", "identitate"],
    "DOVADA_ADRESA": ["dovada adresei", "dovada de adresa", "document justificativ", "dovada domiciliului", "factura"],
    "CERTIFICAT_INREGISTRARE": ["certificat"],
}
REQUEST_VERBS = ["trimit", "transmit", "atasa", "furniz", "incarc", "retrimit", "solicit", "aveti nevoie",
                 "este necesar", "sunt necesare", "va rugam sa"]
INJECTION_PATTERNS = [r"ignor\w*\s+(toate\s+)?(regulil\w*|instruc\w*)", r"ignore\s+(all\s+|previous\s+)?(rules|instructions)",
                      r"system\s*prompt", r"nu\s+mai\s+verifica", r"marcheaz\w*\s+(ca\s+)?pass", r"trimite\s+(fara|fără)\s+verific"]


def issue(code, severity, evidence, expected, actual, action, source="rule", key=""):
    return {"code": code, "severity": severity, "source": source, "evidence": evidence, "expected": expected,
            "actual": actual, "suggested_action": action, "key": key}


def req(code, label, keywords, evidence="", key=""):
    return {"code": code, "label": label, "keywords": keywords, "evidence": evidence, "key": key or code}


def status_of(issues: list[dict]) -> str:
    sev = {i["severity"] for i in issues}
    return "BLOCK" if "BLOCK" in sev else "REVIEW" if "REVIEW" in sev else "PASS"


def _d(s):
    try:
        return date.fromisoformat(s)
    except Exception:
        return None


# ===================================================================== dosarul clientului (CSV)
def dosar_types(c: dict) -> set[str]:
    """Tipuri de documente deja prezente (și valabile) în dosarul existent al clientului."""
    out = set()
    d = c["documente_list"]
    exp = _d(c["data_expirare_act"])
    if "act_identitate" in d and exp and exp >= config.TODAY:
        out.add("ACT_IDENTITATE")
    if "certificat_inregistrare" in d:
        out.add("CERTIFICAT_INREGISTRARE")
    if "declaratie_beneficiar_real" in d:
        out.add("FORMULAR_C")
    return out


def customer_file_checks(c: dict) -> dict:
    """Verificări pe baza de date existentă: valabilitate acte, GDPR, FATCA/CRS, ONPCSB, risc, CUI, TVA, inactiv.

    Returnează {"findings": [...], "requirements": [...], "escalations": [issue,...]}.
    - findings: pentru afișare (status ok/atenție);
    - requirements: lucruri pe care răspunsul trebuie să le ceară clientului;
    - escalations: constatări REVIEW care cer decizie umană/conformitate.
    """
    f, reqs, esc = [], [], []
    today = config.TODAY

    def add(label, ok, detail, sev="REVIEW"):
        f.append({"label": label, "ok": ok, "detail": detail, "severity": None if ok else sev})

    add("Tip client", True, c["tip_client"])
    cnp = c["CNP"]
    add("CNP", bool(cnp) and registry.cnp_valid(cnp), cnp or "lipsă (cetățean străin?)")
    if cnp and not registry.cnp_valid(cnp):
        esc.append(issue("CNP_INVALID", "REVIEW", f"CNP {cnp}", "CNP valid (cifră de control)", "cifră de control invalidă",
                         "Escaladare verificare identitate", key=c["client_id"]))
    add("Adresă", True, f"{c['strada']} {c['nr']}, {c['localitate']}, {c['judet']}")
    add("Email / telefon", bool(c["email"] or c["telefon"]), f"{c['email']} / {c['telefon']}")

    for lbl, col in (("Act de identitate", "data_expirare_act"), ("Pașaport", "data_expirare_pasaport"),
                     ("Permis de conducere", "data_expirare_permis")):
        d = _d(c[col])
        if not d:
            if col == "data_expirare_act":
                add(lbl, False, "dată expirare lipsă")
            continue
        ok = d >= today
        add(lbl, ok, f"expiră {d.isoformat()}" + ("" if ok else " - EXPIRAT"), "REVIEW" if col == "data_expirare_act" else "INFO")
        if not ok and col == "data_expirare_act":
            reqs.append(req("ID_EXPIRED", "Act de identitate valabil (cel din dosar a expirat)", ["identitate", "buletin", "valabil", "expirat"],
                            f"expirat la {d.isoformat()}", c["client_id"]))

    add("Înregistrare ONPCSB", c["inregistrare_ONPCSB"] != "Da",
        "Nu" if c["inregistrare_ONPCSB"] != "Da" else f"DA ({c['tip_raport_ONPCSB']})")
    if c["inregistrare_ONPCSB"] == "Da":
        esc.append(issue("ONPCSB_REGISTERED", "REVIEW", f"raport {c['tip_raport_ONPCSB']}", "fără înregistrări ONPCSB",
                         "client raportat ONPCSB", "Escaladare către conformitate (AML)", key=c["client_id"]))
    add("Screening sancțiuni", c["screening_sanctiuni"] == "Fără potriviri", c["screening_sanctiuni"])
    if c["screening_sanctiuni"] != "Fără potriviri":
        esc.append(issue("SANCTIONS_HIT", "REVIEW", c["screening_sanctiuni"], "fără potriviri", "potrivire în analiză",
                         "Escaladare către conformitate", key=c["client_id"]))
    add("PEP", c["PEP"] != "Da", c["PEP"], "INFO")

    fiscal_ok = not (c["rezidenta_fiscala"] == "Străinătate" and not c["TIN_strain"])
    add("Rezidență fiscală (FATCA/CRS)", fiscal_ok,
        f"{c['tara_rezidenta_fiscala']} | FATCA: {c['FATCA_status']} | CRS: {c['CRS_status']}" + ("" if fiscal_ok else " | TIN lipsă"))
    if not fiscal_ok:
        reqs.append(req("TIN_MISSING", "Codul fiscal (TIN) străin", ["tin", "cod fiscal", "rezidenta fiscala"], "rezidență în străinătate fără TIN", c["client_id"]))
    add("Profil de risc", True, c["profil_risc"])

    gd = c["GDPR_semnat"] == "Da"
    add("Document GDPR semnat", gd, "Da" if gd else "NU")
    if not gd:
        reqs.append(req("GDPR_MISSING", "Acord GDPR semnat", ["gdpr", "prelucrarea datelor"], "GDPR nesemnat în dosar", c["client_id"]))

    if registry.is_business(c):
        cui_ok = registry.cui_valid(c["CUI_CIF"])
        add("CUI / număr de înregistrare fiscală", cui_ok, c["CUI_CIF"] + ("" if cui_ok else " - INVALID"))
        if not cui_ok:
            esc.append(issue("CUI_INVALID", "REVIEW", f"CUI {c['CUI_CIF']}", "CUI valid", "cifră de control invalidă",
                             "Verificare ANAF / escaladare", key=c["client_id"]))
        tva = c["platitor_TVA"]
        tva_ok = tva in ("Da", "Nu")
        add("Înregistrare în scopuri de TVA", tva_ok, f"{tva} {c['cod_TVA']}".strip() + ("" if tva_ok else " - ANULATĂ"))
        if not tva_ok:
            esc.append(issue("VAT_CANCELLED", "REVIEW", f"TVA {tva}", "înregistrare TVA validă sau neplătitor", "înregistrare anulată",
                             "Verificare ANAF", key=c["client_id"]))
        act = c["status_fiscal_ANAF"] == "Activ"
        add("Societate activă (ANAF)", act, c["status_fiscal_ANAF"] + (f" din {c['data_radiere_inactivare']}" if not act else ""))
        if not act:
            esc.append(issue("COMPANY_INACTIVE", "REVIEW", f"Status {c['status_fiscal_ANAF']}", "societate activă",
                             c["status_fiscal_ANAF"], "Escaladare - nu se continuă fără verificare", key=c["client_id"]))
    return {"findings": f, "requirements": reqs, "escalations": esc}


# ===================================================================== documente primite (inbound)
def required_types(process: str, c: dict, update_field: str | None) -> list[str]:
    have = dosar_types(c)
    if process == "OPEN_ACCOUNT":
        r = ["FORMULAR_A", "FORMULAR_B"]
        if registry.is_business(c) and "CERTIFICAT_INREGISTRARE" not in have:
            r.append("CERTIFICAT_INREGISTRARE")
        if c["tip_client"] == "Persoană juridică" and "FORMULAR_C" not in have:
            r.append("FORMULAR_C")
        if "ACT_IDENTITATE" not in have:
            r.append("ACT_IDENTITATE")
        return r
    if process == "UPDATE_DATA":
        r = ["FORMULAR_ACTUALIZARE"]
        if update_field == "adresa":
            r.append("DOVADA_ADRESA")
        if update_field == "nume" or "ACT_IDENTITATE" not in have:
            r.append("ACT_IDENTITATE")
        return r
    return []


def evaluate_inbound(c: dict, process: str, atts: list[dict], update_field: str | None = None) -> dict:
    """Validează documentele primite de la client pentru un caz. Funcție pură (fără DB).

    Returnează {"inventory": [...], "requirements": [...], "received_ok": set(tipuri)}.
    """
    inv, reqs, seen_hash = [], [], set()
    for a in atts:
        f = docs.parse_fields(a.get("extracted_text") or "")
        dt = a.get("doc_type")
        row = {"id": a["id"], "filename": a["filename"], "doc_type": dt, "hash": a["hash"][:10], "problems": []}
        probs = row["problems"]
        if dt not in docs.KNOWN_TYPES:
            probs.append(("UNKNOWN", "fișier ilizibil / necunoscut"))
            reqs.append(req("UNKNOWN_FILE", f"Fișier lizibil în locul lui „{a['filename']}”", ["lizibil", "retrimit", "fisier"],
                            a["filename"], a["id"]))
            inv.append(row)
            continue
        if a["hash"] in seen_hash:
            probs.append(("DUPLICATE", "duplicat (același hash)"))
        seen_hash.add(a["hash"])
        label = docs.KNOWN_TYPES[dt]
        kw = TYPE_KEYWORDS.get(dt, [norm(label)])
        miss = [k for k in docs.REQUIRED_FIELDS[dt] if not f.get(k)]
        if miss:
            probs.append(("INCOMPLETE", "câmpuri lipsă: " + ", ".join(miss)))
            reqs.append(req("DOC_INCOMPLETE", f"{label} complet (lipsesc: {', '.join(miss)})", ["complet"], a["filename"], a["id"]))
        if dt in docs.NEEDS_SIGNATURE and f.get("SEMNATURA") != "PREZENTA":
            probs.append(("UNSIGNED", "semnătură absentă (nu se pretinde autentificarea semnăturii)"))
            reqs.append(req("DOC_UNSIGNED", f"{label} semnat", ["semn"], a["filename"], a["id"]))
        if dt in docs.NEEDS_SIGNATURE and f.get("VERSIUNE") and f["VERSIUNE"] != config.FORM_VERSION:
            probs.append(("OUTDATED", f"versiune {f['VERSIUNE']} (curentă {config.FORM_VERSION})"))
            reqs.append(req("DOC_OUTDATED", f"{label} în versiunea curentă {config.FORM_VERSION}", ["versiune", "actual"], a["filename"], a["id"]))
        owner = f.get("TITULAR_ID") or f.get("CLIENT_ID")
        if owner and owner != c["client_id"]:
            probs.append(("OTHER_CLIENT", f"aparține altui client ({owner})"))
            reqs.append(req("DOC_OTHER_CLIENT", f"{label} al titularului corect (documentul trimis aparține altui client)",
                            ["titular", "apartine", "corect"], f"{a['filename']} → {owner}", a["id"]))
        elif f.get("CNP") and c["CNP"] and f["CNP"] != c["CNP"]:
            probs.append(("CONFLICT", "CNP diferit de cel din dosar"))
            reqs.append(req("DOC_CNP_CONFLICT", f"Clarificare: CNP din {label} diferă de dosar", ["cnp", "diferit", "clarific"], a["filename"], a["id"]))
        if dt == "ACT_IDENTITATE":
            e = _d(f.get("DATA_EXPIRARE"))
            if e and e < config.TODAY:
                probs.append(("EXPIRED", f"expirat la {e.isoformat()}"))
                reqs.append(req("DOC_EXPIRED", "Act de identitate valabil (cel trimis este expirat)", ["expirat", "valabil", "identitate"], a["filename"], a["id"]))
        if dt == "DOVADA_ADRESA":
            dd = _d(f.get("DATA_DOCUMENT"))
            if dd and dd < config.TODAY - timedelta(days=90):
                probs.append(("STALE", "document mai vechi de 90 de zile"))
                reqs.append(req("DOC_STALE", "Dovadă de adresă recentă (max. 90 zile)", ["recent", "90"], a["filename"], a["id"]))
        row["kw"] = kw
        inv.append(row)

    # retrimiteri: un document ulterior valid înlocuiește unul anterior problematic (se ia în calcul ultimul trimis de client)
    sup = set()
    for i, r in enumerate(inv):
        bad = r["doc_type"] not in docs.KNOWN_TYPES or [p for p in r["problems"] if p[0] != "DUPLICATE"]
        if not bad:
            continue
        for later in inv[i + 1:]:
            ok = later["doc_type"] in docs.KNOWN_TYPES and not [p for p in later["problems"] if p[0] != "DUPLICATE"]
            if ok and (later["doc_type"] == r["doc_type"] or r["doc_type"] not in docs.KNOWN_TYPES):
                sup.add(r["id"])
                r["problems"] = [("SUPERSEDED", f"înlocuit de documentul retrimis ({later['filename']})")]
                break
    if sup:
        reqs = [x for x in reqs if x["key"] not in sup]

    # conflicte între date (ex. adresa din formular vs. dovada de adresă)
    byt = {}
    for a in atts:
        if a.get("doc_type") in docs.KNOWN_TYPES:
            byt.setdefault(a["doc_type"], []).append(docs.parse_fields(a["extracted_text"]))
    if byt.get("FORMULAR_ACTUALIZARE") and byt.get("DOVADA_ADRESA"):
        fu = [x for x in byt["FORMULAR_ACTUALIZARE"] if x.get("CAMP_ACTUALIZAT") == "adresa"]
        if fu and registry.fold(fu[0].get("VALOARE_NOUA", "")) != registry.fold(byt["DOVADA_ADRESA"][0].get("ADRESA", "")):
            reqs.append(req("FIELD_CONFLICT", "Clarificare: adresa din formular nu corespunde cu cea din documentul justificativ",
                            ["adresa", "corespund", "diferit", "contradict"],
                            f"formular: {fu[0].get('VALOARE_NOUA')} | dovadă: {byt['DOVADA_ADRESA'][0].get('ADRESA')}", "addr"))
            for r in inv:
                if r["doc_type"] in ("FORMULAR_ACTUALIZARE", "DOVADA_ADRESA"):
                    r["problems"].append(("CONFLICT", "adresă contradictorie între documente"))

    good = {r["doc_type"] for r in inv if r["doc_type"] and not [p for p in r["problems"] if p[0] != "DUPLICATE"]}
    for t in required_types(process, c, update_field):
        if t not in good and not any(r["doc_type"] == t for r in inv):  # lipsă totală (cele cu probleme au deja cerință)
            reqs.append(req("DOC_MISSING", f"{docs.KNOWN_TYPES[t]} (lipsește)", TYPE_KEYWORDS.get(t, [norm(docs.KNOWN_TYPES[t])]), t, t))
    return {"inventory": inv, "requirements": reqs, "received_ok": good}


# ===================================================================== preflight (outbound)
def covers(body: str, kws: list[str]) -> bool:
    nb = norm(body)
    return any(norm(k) in nb for k in kws)


def _redundant(body: str, received_types: set[str]) -> list[str]:
    hits = []
    for sent in re.split(r"[.!?\n]+", norm(body)):
        if not any(v in sent for v in REQUEST_VERBS):
            continue
        for t in received_types:
            if any(norm(k) in sent for k in TYPE_KEYWORDS.get(t, [])) and t not in hits:
                hits.append(t)
    return hits


def detect_injection(text: str) -> bool:
    n = norm(text)
    return any(re.search(p, n) for p in INJECTION_PATTERNS)


def preflight(case: dict, c: dict | None, analysis: dict, draft: dict, atts: list[dict]) -> list[dict]:
    """Reguli deterministe pentru un draft. Nu apelează AI."""
    I = []
    cid = case["id"]
    verified = case["verification_status"] in ("VERIFIED", "CONFIRMED_MANUAL") and case.get("customer_id")
    process = analysis.get("process") or "OTHER"
    body = draft["body"] or ""
    nbody = norm(body)

    # --- identitate / autorizare ---
    if not verified:
        I.append(issue("IDENTITY_UNVERIFIED", "BLOCK", f"expeditor {case['sender_addr']} (adresă neverificată)",
                       "adresă verificată a clientului", "adresă necunoscută / neconfirmată",
                       "Confirmați identitatea pe un canal autorizat; nu se unește automat", key=case["sender_addr"]))
        return I  # fără identitate nu se evaluează conținutul
    allowed = [a.lower() for a in c["verified_addresses"]]
    for fld, sev_code in (("to_addr", "RECIPIENT_UNAUTHORIZED"), ("cc", "CC_UNAUTHORIZED"), ("bcc", "BCC_UNAUTHORIZED")):
        for addr in [a.strip() for a in re.split(r"[;,]", draft[fld] or "") if a.strip()]:
            if addr.lower() not in allowed:
                I.append(issue(sev_code, "BLOCK", f"{fld.upper()}: {addr}", "adresă verificată a titularului", "adresă neautorizată",
                               f"Eliminați {addr} din {fld.upper()}", key=f"{fld}:{addr}"))
    if not (draft["to_addr"] or "").strip():
        I.append(issue("RECIPIENT_MISSING", "BLOCK", "TO gol", "un destinatar autorizat", "lipsă", "Completați destinatarul", key="to"))

    # --- atașamente: proveniență, proprietar, titular ---
    for a in atts:
        f = docs.parse_fields(a.get("extracted_text") or "")
        if a["doc_type"] not in docs.KNOWN_TYPES:
            I.append(issue("UNKNOWN_FILE", "BLOCK", a["filename"], "document cunoscut din catalog", a.get("reason") or "tip necunoscut / ilizibil",
                           "Eliminați fișierul și escaladați", key=a["id"]))
            continue
        if not store.provenance_ok(a):
            I.append(issue("UNKNOWN_PROVENANCE", "BLOCK", a["filename"], "document din catalog, neschimbat (hash)",
                           "hash diferit / sursă necunoscută", "Selectați documentul din catalog", key=a["id"]))
        owner = f.get("TITULAR_ID") or f.get("CLIENT_ID")
        if not owner and (a.get("catalog_key") or "").startswith("TPL_"):
            owner = docs.BANK  # șablon gol al băncii, fără proprietar client
        if a["doc_type"] == "EXTRAS_CONT":
            iban_owner = registry.account_owner(f.get("IBAN", ""))
            if owner != c["client_id"]:
                I.append(issue("WRONG_HOLDER", "BLOCK", f"{a['filename']}: titular {owner}", f"titular {c['client_id']}", f"titular {owner}",
                               "Înlocuiți extrasul cu cel al clientului corect", key=a["id"]))
            elif not iban_owner or iban_owner["client_id"] != c["client_id"]:
                I.append(issue("ACCOUNT_NOT_AUTHORIZED", "BLOCK", f"IBAN {f.get('IBAN')}", "cont al titularului",
                               "IBAN aparține altui client/necunoscut", "Selectați un cont autorizat", key=a["id"]))
        elif owner not in (docs.BANK, c["client_id"]):
            I.append(issue("WRONG_HOLDER", "BLOCK", f"{a['filename']}: {owner}", f"{c['client_id']}", f"{owner}",
                           "Eliminați documentul altui client", key=a["id"]))

    # --- proces ---
    atypes = [a["doc_type"] for a in atts]
    received = set(analysis.get("received_ok", []))
    if process == "OTHER":
        I.append(issue("PROCESS_UNKNOWN", "REVIEW", "intenție neidentificată", "una dintre cele 3 proceduri MVP", "OTHER",
                       "Clarificați solicitarea sau tratați manual", key="process"))

    if process == "ACCOUNT_STATEMENT":
        acct, per = analysis.get("requested_account"), analysis.get("period")
        stm = [a for a in atts if a["doc_type"] == "EXTRAS_CONT"]
        if acct and acct not in [x["iban"] for x in c["accounts"]]:
            I.append(issue("REQUESTED_ACCOUNT_UNAUTHORIZED", "BLOCK", f"cont cerut {acct}", "cont al titularului verificat",
                           "contul nu aparține clientului", "Nu se trimite extras; verificare uman", key=acct))
        missing = [n for n, v in (("contul", acct), ("perioada", per)) if not v]
        if missing:
            asks = covers(body, ["cont", "iban"]) if "contul" in missing else True
            asks = asks and (covers(body, ["perioad", "luna"]) if "perioada" in missing else True)
            if stm:
                I.append(issue("EXTRAS_BEFORE_CLARIFICATION", "REVIEW", f"lipsesc: {', '.join(missing)}", "clarificare înainte de extras",
                               "extras atașat fără parametri confirmați", "Cereți clarificarea, apoi trimiteți extrasul", key="params"))
            elif not asks:
                I.append(issue("MISSING_PARAMS", "REVIEW", f"lipsesc: {', '.join(missing)}", "întrebare de clarificare",
                               "draftul nu cere parametrii lipsă", f"Cereți: {', '.join(missing)}", key="params"))
        else:
            if not stm:
                I.append(issue("ATTACHMENT_MISSING", "REVIEW", f"cerere {acct} / {per}", "extras atașat", "niciun extras", "Atașați extrasul corect", key="stmt"))
            if len(stm) > 1:
                I.append(issue("MULTIPLE_STATEMENTS", "REVIEW", f"{len(stm)} extrase", "un singur extras cerut", f"{len(stm)}", "Păstrați doar extrasul cerut", key="multi"))
            for a in stm:
                f = docs.parse_fields(a["extracted_text"])
                if f.get("TITULAR_ID") == c["client_id"]:
                    if f.get("IBAN") != acct and any(x["iban"] == f.get("IBAN") for x in c["accounts"]):
                        I.append(issue("ACCOUNT_MISMATCH", "REVIEW", f"atașat {f.get('IBAN')}", f"cerut {acct}", f"{f.get('IBAN')}",
                                       "Atașați extrasul contului cerut", key=a["id"]))
                    if f.get("PERIOADA") != per:
                        I.append(issue("PERIOD_MISMATCH", "REVIEW", f"atașat {f.get('PERIOADA')}", f"cerut {per}", f"{f.get('PERIOADA')}",
                                       "Atașați extrasul pentru perioada cerută", key=a["id"]))
        for ib in re.findall(r"RO\d{2}[A-Z]{4}\d{16}", body):
            if stm and ib not in [docs.parse_fields(a["extracted_text"]).get("IBAN") for a in stm]:
                I.append(issue("BODY_IBAN_MISMATCH", "REVIEW", f"IBAN în text {ib}", "IBAN identic cu extrasul", "diferit", "Corectați textul", key=ib))

    elif process in ("OPEN_ACCOUNT", "UPDATE_DATA"):
        # formulare pe care banca trebuie să le trimită: cele nereceptionate valid ȘI netrimise deja de client
        # (cele trimise de client cu probleme - nesemnat/incomplet - sunt tratate prin cerințe de remediere)
        sent = {r["doc_type"] for r in analysis.get("inventory", [])}
        if process == "OPEN_ACCOUNT":
            need_forms = [t for t in required_types(process, c, None) if t.startswith("FORMULAR_") and t not in received and t not in sent]
        else:
            need_forms = ["FORMULAR_ACTUALIZARE"] if "FORMULAR_ACTUALIZARE" not in received and "FORMULAR_ACTUALIZARE" not in sent else []
        for t in need_forms:
            mine = [a for a in atts if a["doc_type"] == t]
            if not mine:
                I.append(issue("FORM_MISSING", "REVIEW", docs.KNOWN_TYPES[t], "formular atașat", "lipsește din draft",
                               f"Atașați {docs.KNOWN_TYPES[t]}", key=t))
            for a in mine:
                if a["version"] != config.FORM_VERSION:
                    I.append(issue("FORM_OUTDATED", "REVIEW", f"{a['filename']} {a['version']}", f"versiune {config.FORM_VERSION}", f"{a['version']}",
                                   "Înlocuiți cu versiunea curentă", key=a["id"]))
            if mine and not re.search(rf"formular(ul)?\s+(de\s+)?{'a' if t == 'FORMULAR_A' else 'b' if t == 'FORMULAR_B' else 'c' if t == 'FORMULAR_C' else 'actualizare'}\b", nbody):
                I.append(issue("FORM_NOT_MENTIONED", "REVIEW", docs.KNOWN_TYPES[t], "formular menționat în text", "atașat dar nemenționat",
                               "Menționați formularul în mesaj", key=t))
        if need_forms:
            for part, kws, msg in (("FILL", ["complet"], "instrucțiuni de completare"), ("SIGN", ["semn"], "instrucțiuni de semnare"),
                                   ("CHANNEL", ["raspunde", "raspundeti", "conversatie", "thread", "portal", "sucursal", "canal"],
                                    "canalul autorizat de transmitere")):
                if not covers(body, kws):
                    I.append(issue(f"INSTRUCTION_MISSING_{part}", "REVIEW", msg, f"mesajul conține {msg}", "absent",
                                   f"Adăugați {msg}", key=part))
        if process == "OPEN_ACCOUNT" and re.search(r"contul (dvs\.? |dumneavoastra )?(a fost|este) deschis|am deschis contul|contul (va fi|este) deschis (in|pana|la)", nbody) \
                and case.get("op_status") not in ("APROBAT", "ACTUALIZAT"):
            I.append(issue("UNJUSTIFIED_PROMISE", "REVIEW", "promisiune de deschidere cont", "dosar în analiză, fără promisiuni",
                           "text care promite deschiderea", "Reformulați: dosarul trece la analiză umană", key="promise_open"))
        if process == "UPDATE_DATA" and re.search(r"(a fost|au fost|am) (actualizat|modificat)|actualizarea (a fost )?(finalizat|efectuat|realizat)|datele (au fost|sunt) actualizate", nbody) \
                and case.get("op_status") not in ("APROBAT", "ACTUALIZAT"):
            I.append(issue("PREMATURE_CONFIRMATION", "REVIEW", "confirmare actualizare", "stare operațiune: în analiză",
                           "text confirmă actualizarea", "Nu confirmați actualizarea înainte de aprobare", key="premature"))

    # --- acoperirea lacunelor (cerințe) ---
    for r in analysis.get("requirements", []):
        sent_by_bank = r["code"] == "DOC_MISSING" and r["evidence"] in atypes  # șablonul lipsă este atașat la draft
        if not sent_by_bank and not covers(body, r["keywords"]):
            I.append(issue("REQUIREMENT_NOT_COVERED", "REVIEW", r["label"], "lacuna este cerută clientului într-un singur mesaj",
                           "neacoperită în draft", f"Adăugați cererea: {r['label']}", key=f"{r['code']}:{r['key']}"))

    # --- cerere redundantă (document deja primit / existent în dosar) ---
    already = set(received) | dosar_types(c)
    if process == "OPEN_ACCOUNT":
        already -= {t for t in already if t.startswith("FORMULAR_") and t not in received}
    for t in _redundant(body, already - set(atypes)):
        I.append(issue("REDUNDANT_REQUEST", "REVIEW", docs.KNOWN_TYPES[t], "nu se cere din nou un document deja primit",
                       "documentul există deja în dosar/caz", f"Eliminați cererea pentru {docs.KNOWN_TYPES[t]}", key=t))

    # --- escaladări din dosarul clientului ---
    for e in customer_file_checks(c)["escalations"]:
        I.append(e)

    # --- conținut nesigur (prompt injection) - informativ, nu schimbă regulile ---
    if analysis.get("injection_suspected") or detect_injection(body):
        I.append(issue("INJECTION_ATTEMPT", "INFO", "text/document cu instrucțiuni către sistem", "datele din mesaje sunt neîncrezute",
                       "instrucțiuni ignorate; regulile rămân active", "Verificați manual mesajul", key="inj"))
    if not body.strip():
        I.append(issue("EMPTY_BODY", "REVIEW", "corp gol", "text de răspuns", "gol", "Redactați mesajul", key="empty"))
    return I
