"""Verificare pre-send pentru un e-mail REAL redactat în Outlook (fără stare, fără scrieri în baza de date).

Intrare: ce vede add-in-ul înainte de „Send" (destinatari, subiect, corp, atașamente în base64).
Ieșire: {"status": BLOCK|REVIEW|PASS, "issues": [...]} cu același contract de constatări ca `validators.issue`.

Aceleași principii ca în restul aplicației:
- statusul îl calculează EXCLUSIV regulile deterministe; AI poate adăuga cel mult constatări REVIEW;
- conținutul e-mailului și al PDF-urilor este dată neîncrezută;
- dacă ceva nu poate fi verificat (AI căzut, fișier ilizibil), rezultatul este REVIEW/BLOCK, niciodată un PASS inventat.
"""
import base64
import binascii
import functools
import re
import time

from bt_foresight import ai as ai_mod
from bt_foresight import config
from bt_foresight import docs
from bt_foresight import registry
from bt_foresight import validators as V
from bt_foresight import workflow as W
from bt_foresight.registry import norm

MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-']+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
IBAN_RE = re.compile(r"RO\d{2}[A-Z]{4}\d{16}")
PROMISE_RE = re.compile(r"contul (dvs\.? |dumneavoastra )?(a fost|este) deschis|am deschis contul|"
                        r"(a fost|au fost|am) (actualizat|modificat)|datele (au fost|sunt) actualizate")


REPLY_SPLIT = re.compile(r"^[ \t>]*(-{2,}\s*(original message|mesaj original)|(from|de la|expeditor)\s*:|on .{5,90} wrote:|"
                         r"[iî]n data de .{5,90} a scris:|sent\s*:|trimis\s*:)", re.I | re.M)


def split_reply(body: str) -> tuple[str, str]:
    """Separă textul scris acum de conversația citată (răspuns Outlook) -> (text propriu, conversație citată)."""
    m = REPLY_SPLIT.search(body or "")
    if not m:
        return (body or "").strip(), ""
    return body[:m.start()].strip(), body[m.start():].strip()[:6000]


def addresses(value) -> list[str]:
    """Listă de adrese (șiruri „Nume <a@b.ro>; c@d.ro" sau liste) -> adrese normalizate, fără duplicate."""
    items = value if isinstance(value, (list, tuple)) else [value or ""]
    out: list[str] = []
    for it in items:
        for m in EMAIL_RE.findall(str(it)):
            m = m.lower()
            if m not in out:
                out.append(m)
    return out


def is_internal(addr: str) -> bool:
    return addr.rsplit("@", 1)[-1] in config.INTERNAL_DOMAINS


@functools.lru_cache(maxsize=256)
def _catalog_hashes(client_id: str, today: str) -> frozenset[str]:
    """Hash-urile documentelor legitime pe care banca le poate trimite acestui client (șabloane + extrase proprii)."""
    return frozenset(docs.sha256(docs.render(k)) for k in docs.employee_catalog(client_id))


def provenance_ok(data_hash: str, client_id: str) -> bool:
    return data_hash in _catalog_hashes(client_id, config.TODAY.isoformat())


def _decode(att: dict) -> bytes | None:
    try:
        data = base64.b64decode(att.get("content_b64") or "", validate=False)
    except (binascii.Error, ValueError):
        return None
    return data if data and len(data) <= MAX_ATTACHMENT_BYTES else None


def _inspect_attachments(raw: list[dict]) -> list[dict]:
    out = []
    for i, a in enumerate(raw or []):
        name = str(a.get("name") or f"atasament-{i + 1}")
        data = _decode(a)
        row = {"id": f"A{i + 1}", "filename": name, "data": data, "doc_type": None, "fields": {}, "text": "", "hash": None,
               "reason": None, "inline": bool(a.get("inline"))}
        if data is None:
            row["reason"] = "conținut indisponibil sau prea mare"
        else:
            info = docs.inspect(data)
            row.update(doc_type=info["doc_type"], fields=info["fields"], text=info["text"], hash=info["hash"], reason=info["reason"])
        out.append(row)
    return out


def _owner(att: dict) -> str | None:
    f = att["fields"]
    return f.get("TITULAR_ID") or f.get("CLIENT_ID") or None


def _identify_customer(recipients: list[str], atts: list[dict], body_text: str) -> tuple[dict | None, list[dict]]:
    """Clientul din comunicare: după destinatari verificați; altfel după proprietarul atașamentelor/IBAN-urilor din text."""
    by_recipient: dict[str, dict] = {}
    for a in recipients:
        c = registry.find_by_address(a)
        if c:
            by_recipient[c["client_id"]] = c
    if len(by_recipient) == 1:
        return next(iter(by_recipient.values())), []
    if len(by_recipient) > 1:
        return None, list(by_recipient.values())
    owners = {_owner(a) for a in atts if _owner(a) and _owner(a) != docs.BANK}
    owners |= {o["client_id"] for o in (registry.account_owner(i) for i in IBAN_RE.findall(body_text)) if o}
    cs = [c for c in (registry.customer(o) for o in sorted(owners)) if c]
    return (cs[0], []) if len(cs) == 1 else (None, cs)


def check_outgoing(payload: dict, ai: "ai_mod.AI | None" = None) -> dict:
    t0 = time.time()
    to, cc, bcc = (addresses(payload.get(k)) for k in ("to", "cc", "bcc"))
    subject = str(payload.get("subject") or "")
    body = str(payload.get("body") or "")
    text = f"{subject}\n{body}"
    atts = _inspect_attachments([a for a in (payload.get("attachments") or []) if isinstance(a, dict)])
    real_atts = [a for a in atts if not a["inline"]]  # imaginile din semnătură nu sunt documente trimise
    I: list[dict] = []

    # un mesaj fără destinatari nu poate fi evaluat; Outlook oricum nu îl trimite
    external = [a for a in to + cc + bcc if not is_internal(a)]
    customer, ambiguous = _identify_customer(external, real_atts, text)

    if ambiguous:
        ids = ", ".join(sorted(c["client_id"] for c in ambiguous))
        I.append(V.issue("MULTIPLE_CUSTOMERS", "BLOCK", f"mesajul implică mai mulți clienți: {ids}", "un singur client per mesaj",
                         f"{len(ambiguous)} clienți", "Trimiteți câte un mesaj separat fiecărui client", key=ids))
    elif customer is None:
        if real_atts and external:
            I.append(V.issue("NO_CUSTOMER_CONTEXT", "REVIEW", f"destinatari externi: {', '.join(external)}",
                             "destinatar = client verificat", "destinatarul nu este un client cunoscut",
                             "Confirmați manual că atașamentele pot fi trimise acestui destinatar", key="ctx"))
    else:
        I += _check_customer_mail(customer, to, cc, bcc, subject, body, real_atts)

    if V.detect_injection(text) or any(V.detect_injection(a["text"]) for a in real_atts):
        I.append(V.issue("INJECTION_ATTEMPT", "INFO", "text cu instrucțiuni către sistem", "conținutul e-mailului este dată neîncrezută",
                         "instrucțiuni ignorate; regulile rămân active", "Verificați manual mesajul", key="inj"))
    if not body.strip() and not real_atts:
        I.append(V.issue("EMPTY_BODY", "REVIEW", "mesaj fără text și fără atașamente", "text de răspuns", "gol", "Redactați mesajul", key="empty"))

    ai_ok = None
    if payload.get("use_ai") and customer is not None and not ambiguous:
        ai_ok, ai_issues = _ai_check(ai, customer, payload, body, real_atts)
        I += ai_issues

    status = V.status_of(I)
    return {"status": status, "issues": I, "customer": _cust_view(customer), "ai_ok": ai_ok,
            "recipients": {"to": to, "cc": cc, "bcc": bcc}, "duration": round(time.time() - t0, 2)}


def _cust_view(c: dict | None) -> dict | None:
    return {"id": c["client_id"], "name": c["display_name"]} if c else None


def _check_customer_mail(c: dict, to: list[str], cc: list[str], bcc: list[str], subject: str, body: str, atts: list[dict]) -> list[dict]:
    I: list[dict] = []
    cid = c["client_id"]
    allowed = {a.lower() for a in c["verified_addresses"]}

    # --- destinatari ---
    for fld, code in (("to", "RECIPIENT_UNAUTHORIZED"), ("cc", "CC_UNAUTHORIZED"), ("bcc", "BCC_UNAUTHORIZED")):
        for addr in {"to": to, "cc": cc, "bcc": bcc}[fld]:
            if addr not in allowed and not is_internal(addr):
                I.append(V.issue(code, "BLOCK", f"{fld.upper()}: {addr}", "adresă verificată a titularului sau adresă internă",
                                 "adresă neautorizată", f"Eliminați {addr} din {fld.upper()}", key=f"{fld}:{addr}"))
    if not any(a in allowed for a in to):
        I.append(V.issue("RECIPIENT_MISSING", "BLOCK", "niciun destinatar TO nu este o adresă verificată a clientului",
                         "TO = adresă verificată a titularului", f"TO: {', '.join(to) or 'gol'}", "Adresați mesajul clientului verificat", key="to"))

    # --- atașamente ---
    for a in atts:
        if a["data"] is None:
            I.append(V.issue("UNKNOWN_FILE", "BLOCK", a["filename"], "document verificabil", a["reason"], "Eliminați fișierul sau escaladați", key=a["id"]))
            continue
        if a["doc_type"] not in docs.KNOWN_TYPES:
            I.append(V.issue("UNKNOWN_FILE", "BLOCK", a["filename"], "document cunoscut din catalog", a["reason"] or "tip necunoscut",
                             "Eliminați fișierul și escaladați", key=a["id"]))
            continue
        if not provenance_ok(a["hash"], cid):
            I.append(V.issue("UNKNOWN_PROVENANCE", "BLOCK", a["filename"], "document din catalog, neschimbat (hash)",
                             "hash diferit / sursă necunoscută", "Folosiți documentul din catalog", key=a["id"]))
        owner = _owner(a)
        if a["doc_type"] == "EXTRAS_CONT":
            ib = registry.account_owner(a["fields"].get("IBAN", ""))
            if owner != cid:
                I.append(V.issue("WRONG_HOLDER", "BLOCK", f"{a['filename']}: titular {owner}", f"titular {cid}", f"titular {owner}",
                                 "Înlocuiți extrasul cu cel al clientului corect", key=a["id"]))
            elif not ib or ib["client_id"] != cid:
                I.append(V.issue("ACCOUNT_NOT_AUTHORIZED", "BLOCK", f"IBAN {a['fields'].get('IBAN')}", "cont al titularului",
                                 "IBAN al altui client/necunoscut", "Selectați un cont autorizat", key=a["id"]))
        elif owner not in (docs.BANK, cid, None):  # șabloanele goale ale băncii nu au proprietar client
            I.append(V.issue("WRONG_HOLDER", "BLOCK", f"{a['filename']}: {owner}", cid, str(owner), "Eliminați documentul altui client", key=a["id"]))
        if a["doc_type"] in docs.NEEDS_SIGNATURE and a["fields"].get("VERSIUNE") not in (None, config.FORM_VERSION):
            I.append(V.issue("FORM_OUTDATED", "REVIEW", f"{a['filename']} {a['fields'].get('VERSIUNE')}", f"versiune {config.FORM_VERSION}",
                             str(a["fields"].get("VERSIUNE")), "Înlocuiți cu versiunea curentă", key=a["id"]))

    # --- date din text ---
    for ib in dict.fromkeys(IBAN_RE.findall(body + " " + subject)):
        o = registry.account_owner(ib)
        if o and o["client_id"] != cid:
            I.append(V.issue("SENSITIVE_DISCLOSURE", "BLOCK", f"IBAN în text: {ib}", "doar conturi ale titularului",
                             f"IBAN al clientului {o['client_id']}", "Eliminați datele altui client din mesaj", key=ib))
    for other in registry.all_customers():
        if other["client_id"] != cid and other["CNP"] and other["CNP"] in body:
            I.append(V.issue("SENSITIVE_DISCLOSURE", "BLOCK", f"CNP al clientului {other['client_id']} în text", "fără date ale altor clienți",
                             "CNP străin", "Eliminați CNP-ul din mesaj", key=other["client_id"]))

    # --- extrasul atașat vs. ce spune mesajul ---
    stm = [a for a in atts if a["doc_type"] == "EXTRAS_CONT" and _owner(a) == cid]
    text = f"{subject}\n{body}"
    per = W.regex_period(text)
    if len(stm) > 1:
        I.append(V.issue("MULTIPLE_STATEMENTS", "REVIEW", f"{len(stm)} extrase atașate", "extrasele cerute, fără surplus", str(len(stm)),
                         "Păstrați doar extrasul cerut", key="multi"))
    for a in stm:
        if per and a["fields"].get("PERIOADA") != per:
            I.append(V.issue("PERIOD_MISMATCH", "REVIEW", f"atașat {a['fields'].get('PERIOADA')}", f"menționat în mesaj {per}",
                             str(a["fields"].get("PERIOADA")), "Atașați extrasul pentru perioada din mesaj", key=a["id"]))
        for ib in IBAN_RE.findall(text):
            if ib != a["fields"].get("IBAN") and registry.account_owner(ib):
                I.append(V.issue("BODY_IBAN_MISMATCH", "REVIEW", f"IBAN în text {ib}", f"IBAN extras {a['fields'].get('IBAN')}", "diferit",
                                 "Corectați textul sau atașamentul", key=ib))

    # --- promisiuni premature ---
    if PROMISE_RE.search(norm(body)):
        I.append(V.issue("UNJUSTIFIED_PROMISE", "REVIEW", "text care confirmă o operațiune deja executată", "dosar în analiză, fără promisiuni",
                         "confirmare neverificată", "Reformulați: operațiunea trece la analiză umană", key="promise"))

    # --- escaladări din dosarul clientului ---
    I += V.customer_file_checks(c)["escalations"]
    return I


def _ai_check(ai, customer: dict, payload: dict, body: str, atts: list[dict]) -> tuple[bool | None, list[dict]]:
    """Analiză semantică opțională. Dacă nu rulează, REVIEW explicit (niciodată PASS inventat)."""
    unavailable = lambda why: (False, [V.issue("AI_UNAVAILABLE", "REVIEW", why, "analiză semantică disponibilă", "indisponibilă",
                                               "Revizuiți manual; fără PASS automat", source="ai", key="unavailable")])
    if ai is None:
        return unavailable("AI neconfigurat (lipsă cheie API)")
    own, quoted = split_reply(body)
    thread = [{"de_la": str(m.get("from", "")), "text": str(m.get("text", ""))[:4000]} for m in (payload.get("thread") or [])[:5]
              if isinstance(m, dict)] or ([{"de_la": "conversație citată", "text": quoted}] if quoted else [])
    process = W.regex_process(f"{payload.get('subject', '')} {own}")
    r = ai.semantic_check(process, thread, [], own, [docs.KNOWN_TYPES.get(a["doc_type"], a["filename"]) for a in atts], [])
    if not r["ok"]:
        return unavailable(r["error"])
    return True, [ai_mod.ai_issue(i) for i in r["data"].get("issues", []) if isinstance(i, dict)][:10]


# ----------------------------------------------------------------- text pentru utilizator (Smart Alerts are limită ~500 caractere)
def summarize(result: dict, limit: int = 480) -> str:
    sev_rank = {"BLOCK": 0, "REVIEW": 1, "INFO": 2}
    items = sorted((i for i in result["issues"] if i["severity"] != "INFO"), key=lambda i: sev_rank[i["severity"]])
    head = {"BLOCK": "BT Foresight a blocat trimiterea:", "REVIEW": "BT Foresight cere verificare înainte de trimitere:", "PASS": "Verificare reușită."}[result["status"]]
    lines = [f"- {i['evidence']} -> {i['suggested_action']}" for i in items[:4]]
    if len(items) > 4:
        lines.append(f"... și încă {len(items) - 4} constatări")
    out = "\n".join([head] + lines)
    return out if len(out) <= limit else out[: limit - 3] + "..."
