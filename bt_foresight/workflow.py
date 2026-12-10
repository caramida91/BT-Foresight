"""Orchestrator: analiză inbound, propunere draft, Preflight (reguli + AI), Send simulat, Chaos Mode, evenimente."""
import json
import re
import time

from bt_foresight import ai as ai_mod
from bt_foresight import config
from bt_foresight import docs
from bt_foresight import registry
from bt_foresight import store
from bt_foresight import validators as V
from bt_foresight.registry import norm

MONTHS = {"ianuarie": 1, "februarie": 2, "martie": 3, "aprilie": 4, "mai": 5, "iunie": 6, "iulie": 7, "august": 8,
          "septembrie": 9, "octombrie": 10, "noiembrie": 11, "decembrie": 12}
CHAOS_CC = "extern.neautorizat@exemplu-extern.ro"


# ===================================================================== extragere deterministă (baseline fără AI)
def regex_period(text: str) -> str | None:
    n = norm(text)
    m = re.search(r"\b(20\d{2})-(0[1-9]|1[0-2])\b", n)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    m = re.search(r"\b(0?[1-9]|1[0-2])/(20\d{2})\b", n)
    if m:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    for name, num in MONTHS.items():
        m = re.search(rf"\b{name}\b(?:\s+(20\d{{2}}))?", n)
        if m:
            return f"{m.group(1) or config.TODAY.year}-{num:02d}"
    return None


def regex_account(text: str, c: dict) -> str | None:
    m = re.search(r"RO\d{2}[A-Z]{4}\d{16}", text or "")
    if m:
        return m.group(0)
    n = norm(text)
    accts = c["accounts"]
    if "econom" in n:
        sav = [a for a in accts if "economii" in a["label"].lower()]
        if sav:
            return sav[0]["iban"]
    if re.search(r"cont(ul)? curent|primul cont|contul a\b", n):
        return accts[0]["iban"]
    if re.search(r"contul b\b|al doilea cont", n) and len(accts) > 1:
        return accts[1]["iban"]
    return accts[0]["iban"] if len(accts) == 1 else None


def regex_process(text: str) -> str:
    n = norm(text)
    if "extras" in n:
        return "ACCOUNT_STATEMENT"
    if re.search(r"deschid\w*.{0,30}cont|cont nou|deschiderea unui cont", n):
        return "OPEN_ACCOUNT"
    if re.search(r"actualiz|schimb\w* (adresa|numele|telefon)|modific\w* (adresa|datele)|mutat", n):
        return "UPDATE_DATA"
    return "OTHER"


def regex_update_field(text: str) -> str | None:
    n = norm(text)
    for fld, pat in (("adresa", r"adres|domicili|mutat"), ("telefon", r"telefon|numar de mobil"), ("email", r"e-?mail"), ("nume", r"\bnume")):
        if re.search(pat, n):
            return fld
    return None


# ===================================================================== analiză inbound
def customer_ctx(c: dict) -> dict:
    return {"client_id": c["client_id"], "tip_client": c["tip_client"], "nume_afisat": c["display_name"],
            "conturi": c["accounts"]}


def _inbound_atts(case_id: str) -> list[dict]:
    ids = []
    for m in store.case_messages(case_id):
        if m["direction"] == "in":
            ids += m["attachment_ids"]
    return store.attachments(ids)


def analyze_case(case_id: str, ai: ai_mod.AI | None, force: bool = False) -> dict:
    case = store.get_case(case_id)
    msgs = store.case_messages(case_id)
    n_in = sum(1 for m in msgs if m["direction"] == "in")
    if case["analysis"] and case["analyzed_msgs"] == n_in and not force:
        return json.loads(case["analysis"])

    c = registry.customer(case["customer_id"] or case["claimed_customer_id"])
    atts = _inbound_atts(case_id)
    inbound = [{"de_la": m["from_addr"], "subiect": m["subject"], "text": m["body"]} for m in msgs if m["direction"] == "in"]
    alltext = " ".join(m["subiect"] + " " + m["text"] for m in inbound)
    docs_summary = [{"fisier": a["filename"], "tip": a["doc_type"],
                     "campuri": {k: v for k, v in docs.parse_fields(a["extracted_text"]).items() if k not in ("CNP",)}} for a in atts]

    # baseline determinist
    process = regex_process(alltext)
    acct = regex_account(alltext, c)
    period = regex_period(alltext)
    field = regex_update_field(alltext)
    questions, summary, inj, other = [], "", False, []
    ai_used, ai_error = False, None

    if ai is not None:
        r = ai.analyze_inbound(customer_ctx(c), inbound, docs_summary)
        if r["ok"]:
            d = r["data"]
            ai_used = True
            if d.get("process") in config.PROCESSES:
                process = d["process"] if d["process"] != "OTHER" or process == "OTHER" else process
            acct = acct if re.search(r"RO\d{2}[A-Z]{4}\d{16}", alltext) else (d.get("requested_account") or acct)
            period = regex_period(alltext) or d.get("period") or None
            uf = d.get("update_fields") or {}
            field = next(iter(uf), None) if uf and not field else field
            questions = [str(q) for q in d.get("questions", [])][:8]
            summary, other = d.get("summary", ""), d.get("other_intents", [])
            inj = bool(d.get("injection_suspected"))
        else:
            ai_error = r["error"]

    # un formular de actualizare atașat prevalează asupra textului liber
    for a in atts:
        if a["doc_type"] == "FORMULAR_ACTUALIZARE":
            field = docs.parse_fields(a["extracted_text"]).get("CAMP_ACTUALIZAT") or field
    if process == "OTHER" and any(a["doc_type"] == "FORMULAR_ACTUALIZARE" for a in atts):
        process = "UPDATE_DATA"
    if process == "OTHER" and any(a["doc_type"] in ("FORMULAR_A", "FORMULAR_B") for a in atts):
        process = "OPEN_ACCOUNT"
    if acct and acct not in alltext and acct not in [a["iban"] for a in c["accounts"]]:
        acct = None  # IBAN halucinat de AI: nu este în mesaj și nici în conturile clientului
    inj = inj or V.detect_injection(alltext) or any(V.detect_injection(a["extracted_text"] or "") for a in atts)

    ev = V.evaluate_inbound(c, process, atts, field)
    reqs = list(ev["requirements"])
    if process == "UPDATE_DATA":
        reqs += [r for r in V.customer_file_checks(c)["requirements"] if r["code"] in ("GDPR_MISSING", "TIN_MISSING")]
    seen, ded = set(), []
    for r in reqs:
        k = (r["code"], r["key"])
        if k not in seen:
            seen.add(k)
            ded.append(r)

    analysis = {"process": process, "intents": [process] + list(other), "requested_account": acct, "period": period,
                "update_field": field, "questions": questions, "summary": summary, "injection_suspected": inj,
                "inventory": ev["inventory"], "requirements": ded, "received_ok": sorted(ev["received_ok"]),
                "ai_used": ai_used, "ai_error": ai_error}
    store.update_case(case_id, analysis=store.j(analysis), analyzed_msgs=n_in, process=process,
                      status="În analiză" if case["status"] == "Nou" else case["status"],
                      op_status="IN_ANALIZA" if process == "UPDATE_DATA" and case["op_status"] == "NONE" else case["op_status"])
    return analysis


# ===================================================================== propunere de draft
def _catalog_att(key: str) -> str:
    return store.add_attachment(docs.render(key), key.replace(":", "_") + ".pdf", "catalog", key)


def default_recipient(case: dict, c: dict) -> str:
    return case["sender_addr"] if case["sender_addr"].lower() in [a.lower() for a in c["verified_addresses"]] else c["verified_addresses"][0]


def candidate_keys(case: dict, c: dict, analysis: dict) -> list[str]:
    p, rec = analysis["process"], set(analysis["received_ok"])
    keys = []
    if p == "OPEN_ACCOUNT":
        for t, k in (("FORMULAR_A", "TPL_FORM_A:v1"), ("FORMULAR_B", "TPL_FORM_B:v1"), ("FORMULAR_C", "TPL_FORM_C:v1")):
            if t in V.required_types(p, c, None) and t not in rec:
                keys.append(k)
    elif p == "UPDATE_DATA" and "FORMULAR_ACTUALIZARE" not in rec:
        keys.append("TPL_FORM_UPD:v1")
    elif p == "ACCOUNT_STATEMENT" and analysis["requested_account"] and analysis["period"]:
        if any(a["iban"] == analysis["requested_account"] for a in c["accounts"]):  # doar după autorizare
            keys.append(f"STMT:{c['client_id']}:{analysis['requested_account']}:{analysis['period']}")
    return keys


def template_draft(process: str, c: dict, analysis: dict, att_labels: list[str]) -> tuple[str, str]:
    """Draft determinist de rezervă (când AI nu este disponibil). Este marcat explicit ca atare în interfață."""
    hello = f"Bună ziua, {c['prenume'] if c['tip_client'] == 'Persoană fizică' else c['display_name']},\n\n"
    reqs = [r["label"] for r in analysis["requirements"] if r["code"] != "DOC_MISSING" or r["evidence"] not in
            ("FORMULAR_A", "FORMULAR_B", "FORMULAR_C", "FORMULAR_ACTUALIZARE")]
    lst = "".join(f"- {r}\n" for r in reqs)
    if process == "OPEN_ACCOUNT":
        body = (hello + "Vă mulțumim pentru solicitarea de deschidere a unui cont. Atașat găsiți " + " și ".join(att_labels) +
                ". Vă rugăm să completați toate câmpurile, să semnați formularele și să le retransmiteți răspunzând la acest mesaj, "
                "în această conversație (canal autorizat).\n" + (f"\nDe asemenea, aveți nevoie de:\n{lst}" if lst else "") +
                "\nDeschiderea contului nu se finalizează prin e-mail; după primirea documentelor, dosarul va fi analizat de un coleg.\n\nCu stimă,\nBT")
        return "Re: Deschidere cont - formulare și pași", body
    if process == "ACCOUNT_STATEMENT":
        if att_labels:
            body = hello + f"Atașat găsiți extrasul de cont solicitat ({analysis['requested_account']}, perioada {analysis['period']}).\n\nCu stimă,\nBT"
        else:
            body = (hello + "Pentru a vă transmite extrasul de cont, vă rugăm să ne precizați contul (IBAN) și perioada (luna) dorită, "
                    "răspunzând la acest mesaj.\n\nCu stimă,\nBT")
        return "Re: Solicitare extras de cont", body
    body = (hello + "Am primit solicitarea de actualizare a datelor." + (f" Atașat găsiți {' și '.join(att_labels)}; vă rugăm să-l completați, "
            "să-l semnați și să-l retransmiteți răspunzând la acest mesaj, în această conversație (canal autorizat)." if att_labels else "") +
            (f"\n\nPentru a continua, într-un singur mesaj, aveți nevoie să ne transmiteți:\n{lst}" if lst else "") +
            "\n\nSolicitarea este în analiză; vă vom confirma după verificarea documentelor.\n\nCu stimă,\nBT")
    return "Re: Actualizare date", body


def propose_draft(case_id: str, ai: ai_mod.AI | None) -> dict:
    """Propune draft + atașamente candidate (nu salvează o revizie; angajatul acceptă sau redactează)."""
    case = store.get_case(case_id)
    analysis = analyze_case(case_id, ai)
    c = registry.customer(case["customer_id"] or case["claimed_customer_id"])
    keys = candidate_keys(case, c, analysis) if case["verification_status"] in ("VERIFIED", "CONFIRMED_MANUAL") else []
    labels = [docs.catalog_label(k) for k in keys]
    short = [docs.KNOWN_TYPES[docs.catalog_meta(k)["doc_type"]] for k in keys]
    out = {"to": default_recipient(case, c), "subject": "", "body": "", "attachment_keys": keys, "ai_used": False, "note": ""}
    reqs = [r["label"] for r in analysis["requirements"]]
    extra = {"OPEN_ACCOUNT": "Trimite Formularul A și Formularul B (și C, dacă e cazul) ca atașamente; explică completarea, semnarea și canalul autorizat (răspuns în conversație).",
             "UPDATE_DATA": "Confirmă documentele primite, cere o singură listă consolidată a completărilor; nu confirma actualizarea (status: în analiză).",
             "ACCOUNT_STATEMENT": "Dacă extrasul e atașat, spune doar contul și perioada; dacă lipsesc parametri, cere clarificarea."}.get(analysis["process"], "")
    # documente pe care clientul pretinde că le-a atașat, dar care nu au fost primite valide
    msgs_in = " ".join(norm(m["subject"] + " " + m["body"]) for m in store.case_messages(case_id) if m["direction"] == "in")
    claimed = [(lbl, "formular") for lbl, kw in (("formularul de actualizare", "formular"),) if kw in msgs_in
               and "FORMULAR_ACTUALIZARE" not in analysis["received_ok"]]
    if claimed:
        extra += (" ATENȚIE: clientul scrie că a atașat formularul completat, dar nu a fost găsit niciun formular în atașamentele primite; "
                  "spune-i explicit că nu l-am găsit și că îl rugăm să îl retrimită (formularul atașat de noi este un șablon gol).")
    if ai is not None:
        r = ai.draft_reply(analysis["process"], customer_ctx(c) | {"conturi": [a["label"] for a in c["accounts"]]}, analysis["questions"],
                           reqs, short, analysis["received_ok"], extra)
        if r["ok"] and r["data"].get("body"):
            out.update(subject=r["data"].get("subject", "Re: " + case["subject"]), body=r["data"]["body"], ai_used=True)
            return out
        out["note"] = f"Draftul AI nu a putut fi generat ({r['error']}). Se folosește șablonul determinist."
    else:
        out["note"] = "AI neconfigurat. Se folosește șablonul determinist."
    out["subject"], out["body"] = template_draft(analysis["process"], c, analysis, short)
    return out


def create_revision(case_id: str, to: str, cc: str, bcc: str, subject: str, body: str, att_ids: list[str],
                    origin: str, chaos: bool = False) -> dict:
    return store.save_draft(case_id, to, cc, bcc, subject, body, att_ids, origin, chaos)


def accept_ai_draft(case_id: str, proposal: dict) -> dict:
    """Ruta 2A: acceptă draftul propus (nu înseamnă aprobare de expediere)."""
    ids = [_catalog_att(k) for k in proposal["attachment_keys"]]
    return create_revision(case_id, proposal["to"], "", "", proposal["subject"], proposal["body"], ids,
                           "AI" if proposal["ai_used"] else "manual")


# ===================================================================== preflight
def _det_issues(case_id: str, d: dict) -> tuple[list[dict], dict]:
    case = store.get_case(case_id)
    analysis = json.loads(case["analysis"]) if case["analysis"] else analyze_case(case_id, None)
    c = registry.customer(case["customer_id"] or case["claimed_customer_id"])
    atts = store.attachments(d["attachment_ids"])
    return V.preflight(case, c, analysis, d, atts), analysis


def run_preflight(case_id: str, ai: ai_mod.AI | None, run_ai: bool = True) -> dict:
    t0 = time.time()
    case = store.get_case(case_id)
    d = store.latest_draft(case_id)
    if not d:
        raise ValueError("Nu există draft")
    dh = store.draft_hash(d)
    analyze_case(case_id, ai)  # asigură analiză proaspătă (nu schimbă regulile)
    issues, analysis = _det_issues(case_id, d)
    mode = "chaos" if d["chaos"] else "live"
    ai_ok = False
    ai_issues = []
    if run_ai and ai is not None and case["verification_status"] in ("VERIFIED", "CONFIRMED_MANUAL"):
        atts = store.attachments(d["attachment_ids"])
        inbound = [{"de_la": m["from_addr"], "text": m["body"]} for m in store.case_messages(case_id) if m["direction"] == "in"]
        r = ai.semantic_check(analysis["process"], inbound, analysis["questions"], d["body"],
                              [docs.KNOWN_TYPES.get(a["doc_type"], a["filename"]) for a in atts], [x["label"] for x in analysis["requirements"]])
        if r["ok"]:
            ai_ok = True
            ai_issues = [ai_mod.ai_issue(i) for i in r["data"].get("issues", []) if isinstance(i, dict)][:10]
        else:
            ai_issues = [V.issue("AI_UNAVAILABLE", "REVIEW", r["error"], "analiză semantică disponibilă", "indisponibilă",
                                 "Reîncercați sau revizuiți manual; fără PASS automat", source="ai", key="unavailable")]
    elif case["verification_status"] in ("VERIFIED", "CONFIRMED_MANUAL"):
        ai_issues = [V.issue("AI_UNAVAILABLE", "REVIEW", "AI neconfigurat (lipsă cheie API)", "analiză semantică disponibilă", "indisponibilă",
                             "Configurați cheia API în bara laterală; fără PASS automat", source="ai", key="unavailable")]
    issues = issues + ai_issues
    status = V.status_of(issues)
    store.save_result(case_id, d["revision"], dh, status, issues, ai_ok)

    # evenimente idempotente
    proc = analysis["process"]
    store.log_event(case_id, "validation_completed", revision=d["revision"], process=proc, mode=mode, outcome=status,
                    duration=round(time.time() - t0, 2), ukey=f"validation_completed|{case_id}|{d['revision']}|{dh}")
    cur_ids = set()
    for i in issues:
        if i["severity"] == "INFO":
            continue
        iid = f"{case_id}:{i['code']}:{i['key']}"
        cur_ids.add(iid)
        store.log_event(case_id, "issue_detected", revision=d["revision"], process=proc, issue_code=i["code"], severity=i["severity"],
                        issue_id=iid, mode=mode, ukey=f"issue_detected|{iid}")  # o singură dată per problemă
    for e in store.q("SELECT * FROM events WHERE case_id=? AND event_type='issue_detected'", (case_id,)):
        if e["issue_id"] not in cur_ids:  # constatare dispărută la revalidare => remediată înainte de expediere
            store.log_event(case_id, "issue_resolved", revision=d["revision"], process=proc, issue_code=e["issue_code"],
                            severity=e["severity"], issue_id=e["issue_id"], mode=e["mode"], outcome="revalidated",
                            ukey=f"issue_resolved|{e['issue_id']}")
    if status == "BLOCK":
        store.log_event(case_id, "critical_block", revision=d["revision"], process=proc, severity="BLOCK", mode=mode,
                        ukey=f"critical_block|{case_id}|{d['revision']}")
    return {"status": status, "issues": issues, "revision": d["revision"], "ai_ok": ai_ok}


def effective_status(case_id: str, issues: list[dict]) -> str:
    """Statusul după deciziile angajatului: constatările REVIEW respinse nu mai contează. BLOCK nu poate fi respins."""
    dis = store.dismissed_ids(case_id)
    return V.status_of([i for i in issues if not (i["severity"] == "REVIEW" and store.fid(i) in dis)])


def dismiss_issue(case_id: str, issue: dict):
    if issue["severity"] != "REVIEW":
        return
    store.dismiss(case_id, issue)
    store.log_event(case_id, "issue_dismissed", issue_code=issue["code"], severity="REVIEW", issue_id=f"{case_id}:{issue['code']}:{issue['key']}",
                    outcome="dismissed_by_employee", ukey=f"issue_dismissed|{case_id}|{store.fid(issue)}")


def apply_suggestion(case_id: str, issue: dict, ai: ai_mod.AI | None) -> dict:
    """Aplică în draft modificarea sugerată (reformulare cu Claude) și creează o revizie nouă."""
    d = store.latest_draft(case_id)
    if not d or ai is None:
        return {"ok": False, "error": "AI indisponibil: editați manual draftul."}
    r = ai.revise_draft(d["subject"], d["body"], issue)
    if not (r["ok"] and r["data"].get("body")):
        return {"ok": False, "error": r.get("error") or "Claude nu a returnat un text."}
    create_revision(case_id, d["to_addr"], d["cc"], d["bcc"], r["data"].get("subject") or d["subject"], r["data"]["body"],
                    d["attachment_ids"], "AI", bool(d["chaos"]))
    return {"ok": True}


def has_twin_blockers(twin: dict) -> bool:
    return any(isinstance(s, dict) and s.get("blocked") for s in twin.get("steps") or []) or bool(twin.get("remaining_questions"))


def twin_issue(twin: dict) -> dict:
    """Blocajele găsite de Client Digital Twin, ca o constatare REVIEW (sursa AI) care poate fi trecută prin reformularea asistată."""
    steps = [s for s in twin.get("steps") or [] if isinstance(s, dict) and s.get("blocked")]
    ev = "; ".join(f"{s.get('step', '')} -> întrebare rămasă: {s.get('question') or '-'}" for s in steps)
    qs = [str(q) for q in twin.get("remaining_questions") or []]
    return V.issue("TWIN_BLOCKERS", "REVIEW", (ev or "întrebări rămase fără răspuns")[:900] + (f" | Întrebări rămase: {'; '.join(qs)}" if qs else ""),
                   "mesaj pe care clientul îl poate executa integral doar din text",
                   str(twin.get("verdict", ""))[:300] or "clientul virtual rămâne blocat",
                   "Reformulați mesajul ca să răspundă fiecărei întrebări rămase, cu pași expliciți și în ordine. NU inventați numere de telefon, adrese, "
                   "comisioane, termene sau alte informații interne ale băncii care nu apar deja în mesaj; ca să indicați canalul, folosiți "
                   "«răspundeți la acest mesaj, în această conversație».", source="ai", key="twin")


def apply_twin_rewrite(case_id: str, twin: dict, ai: ai_mod.AI | None) -> dict:
    """Reformulare asistată după Twin: creează o revizie nouă (origine AI) care trebuie revalidată de Preflight."""
    if not has_twin_blockers(twin):
        return {"ok": False, "error": "Twin nu a găsit blocaje de rezolvat."}
    return apply_suggestion(case_id, twin_issue(twin), ai)


def _tm_issue_view(issues: list[dict]) -> list[dict]:
    return [{"cod": i["code"], "severitate": i["severity"], "dovada": str(i["evidence"])[:160], "actiune": str(i["suggested_action"])[:160]}
            for i in issues if i["severity"] != "INFO"][:8]


def clean_trajectories(data: dict, same: bool) -> dict:
    """Normalizează răspunsul TimeMachine (pași scurți, nr. de schimburi 0-10, fără cifre inventate)."""
    out = {}
    for k in ("without_control", "with_control"):
        t = data.get(k)
        if k == "with_control" and same:
            t = None
        if isinstance(t, dict):
            try:
                n = max(0, min(10, int(t.get("extra_exchanges", 0))))
            except (TypeError, ValueError):
                n = 0
            t = {"steps": [str(s) for s in (t.get("steps") or [])][:8], "extra_exchanges": n, "summary": str(t.get("summary", ""))[:300]}
        out[k] = t if isinstance(t, dict) else None
    return out


def run_timemachine(case_id: str, ai: ai_mod.AI | None, twin_blockers: list[str] | None = None) -> dict:
    """TimeMachine: două traiectorii simulate (draft inițial vs. corectat). Nu influențează PASS și nu alimentează KPI observați."""
    if ai is None:
        return {"ok": False, "error": "AI neconfigurat: TimeMachine indisponibil (nu se inventează rezultate)."}
    first, last = store.first_draft(case_id), store.latest_draft(case_id)
    if not last:
        return {"ok": False, "error": "Nu există draft."}
    res_first = store.get_result(case_id, first["revision"])
    iss_first = res_first["issues"] if res_first else _det_issues(case_id, first)[0]  # fără rezultat salvat: doar reguli deterministe
    res_last = store.get_result(case_id, last["revision"])
    iss_last = res_last["issues"] if res_last else _det_issues(case_id, last)[0]
    same = first["revision"] == last["revision"]
    inbound = [{"de_la": m["from_addr"], "text": m["body"]} for m in store.case_messages(case_id) if m["direction"] == "in"]
    r = ai.timemachine(store.get_case(case_id)["process"], inbound,
                       {"body": first["body"], "issues": _tm_issue_view(iss_first)},
                       None if same else {"body": last["body"], "issues": _tm_issue_view(iss_last)},
                       twin_blockers or [], any(i["severity"] == "BLOCK" for i in iss_first))
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    out = clean_trajectories(r["data"], same)
    out["critical"] = any(i["severity"] == "BLOCK" for i in iss_first)
    store.save_tm(case_id, last["revision"], first["revision"], out)
    return {"ok": True, "data": out, "before_rev": first["revision"], "revision": last["revision"]}


def try_send(case_id: str) -> dict:
    """Send simulat: reverifică starea CURENTĂ; numai PASS + rezultat valid pentru exact acest draft."""
    case = store.get_case(case_id)
    d = store.latest_draft(case_id)
    if not d:
        return {"sent": False, "reason": "Nu există draft."}
    res = store.get_result(case_id, d["revision"])
    mode = "chaos" if d["chaos"] else "live"
    proc = case["process"]

    def blocked(reason):
        store.log_event(case_id, "send_blocked", revision=d["revision"], process=proc, mode=mode, outcome=reason,
                        ukey=f"send_blocked|{case_id}|{d['revision']}|{reason}")
        return {"sent": False, "reason": reason}

    if not res or res["draft_hash"] != store.draft_hash(d):
        return blocked("Rezultat Preflight expirat sau lipsă - rulați din nou verificarea.")
    det, _ = _det_issues(case_id, d)
    ai_part = [i for i in res["issues"] if i["source"] == "ai"]
    st = effective_status(case_id, det + ai_part)
    if st != "PASS" or not res["ai_ok"]:
        return blocked(f"Status {st if st != 'PASS' else 'REVIEW (AI indisponibil)'} - mesajul nu poate fi trimis.")
    already = store.q1("SELECT 1 x FROM events WHERE case_id=? AND revision=? AND event_type='message_delivered'", (case_id, d["revision"]))
    if already:
        return {"sent": True, "reason": "Deja livrat (o singură dată per revizie)."}
    mid = store.deliver_to_client(case_id, d)
    store.log_event(case_id, "message_delivered", revision=d["revision"], message_id=mid, process=proc, mode=mode, outcome="delivered",
                    ukey=f"message_delivered|{case_id}|{d['revision']}")
    store.update_case(case_id, status="Livrat")
    return {"sent": True, "reason": "Livrat în inboxul clientului (simulat)."}


def resolve_case(case_id: str):
    case = store.get_case(case_id)
    d = store.latest_draft(case_id)
    rework = store.q1("SELECT COUNT(*) n FROM events WHERE case_id=? AND event_type IN ('issue_resolved','send_blocked','client_discrepancy')", (case_id,))["n"]
    store.update_case(case_id, status="Rezolvat", resolved_ts=store.now(), rework=1 if rework else 0)
    store.log_event(case_id, "case_resolved", process=case["process"], mode="chaos" if d and d["chaos"] else "live",
                    outcome="rework" if rework else "first_time_right", ukey=f"case_resolved|{case_id}")


def client_confirm_receipt(case_id: str) -> str:
    """Clientul confirmă primirea. Extras de cont: cazul se închide (criteriu demonstrativ). Deschidere cont / actualizare date:
    confirmarea se înregistrează, dar cazul rămâne la analiza angajatului (nu se închide prin e-mail)."""
    case = store.get_case(case_id)
    store.log_event(case_id, "client_confirmed", process=case["process"], outcome="confirmed", ukey=f"client_confirmed|{case_id}")
    if case["process"] == "ACCOUNT_STATEMENT":
        resolve_case(case_id)
        return "Mulțumim! Cazul a fost închis."
    return "Confirmare înregistrată. Dosarul rămâne în analiza băncii; angajatul îl închide după verificare."


def client_report_discrepancy(case_id: str):
    """Clientul semnalează o discrepanță: cazul se redeschide și este marcat cu rework."""
    n = store.q1("SELECT COUNT(*) n FROM events WHERE case_id=? AND event_type='client_discrepancy'", (case_id,))["n"]
    case = store.get_case(case_id)
    store.update_case(case_id, status="Nou", rework=1, resolved_ts=None)
    store.log_event(case_id, "client_discrepancy", process=case["process"], outcome="reopened", ukey=f"client_discrepancy|{case_id}|{n}")


def _fmt_address(c: dict) -> str:
    return f"{c['strada']} {c['nr']}, {c['localitate']}, {c['judet']}" + (f" ({c['cod_postal']})" if c.get("cod_postal") else "")


def db_update_preview(case_id: str) -> dict:
    """Ce s-ar modifica în baza de date + motive pentru care nu se poate aplica încă. Nu scrie nimic."""
    case = store.get_case(case_id)
    out = {"applicable": False, "blockers": [], "field": None, "old": None, "new": None, "changes": {}, "done": False}
    if case["process"] != "UPDATE_DATA":
        out["blockers"].append("Cazul nu este o actualizare de date.")
        return out
    done = store.db_updates(case_id)
    if done:
        out.update(done=True, field=done[-1]["field"], old=done[-1]["old_value"], new=done[-1]["new_value"], applicable=False)
        return out
    if case["verification_status"] not in ("VERIFIED", "CONFIRMED_MANUAL"):
        out["blockers"].append("Identitatea expeditorului nu este verificată.")
        return out
    c = registry.customer(case["customer_id"])
    an = analyze_case(case_id, None)
    forms = [a for a in _inbound_atts(case_id) if a["doc_type"] == "FORMULAR_ACTUALIZARE"]
    if not forms:
        out["blockers"].append("Nu există un formular de actualizare primit de la client.")
        return out
    f = docs.parse_fields(forms[-1]["extracted_text"])  # ultimul formular trimis de client
    field, val = f.get("CAMP_ACTUALIZAT"), (f.get("VALOARE_NOUA") or "").strip()
    out["field"], out["new"] = field, val
    for r in an["requirements"]:
        out["blockers"].append(f"Neîndeplinit: {r['label']}")
    if f.get("SEMNATURA") != "PREZENTA":
        out["blockers"].append("Formularul nu este semnat.")
    if not val:
        out["blockers"].append("Formularul nu conține valoarea nouă.")
    if field == "adresa":
        out["old"] = _fmt_address(c)
        out["changes"] = registry.parse_address(val)
        out["new"] = val
    elif field == "telefon":
        out["old"], out["changes"] = c["telefon"], {"telefon": val}
    else:
        out["blockers"].append(f"Câmpul „{field}” nu se actualizează automat în demo (necesită verificare separată).")
    out["applicable"] = not out["blockers"]
    return out


def apply_db_update(case_id: str) -> dict:
    """Scrie actualizarea în baza de date (strat local, reversibil prin Resetare), închide tichetul și înregistrează evenimentele."""
    p = db_update_preview(case_id)
    if not p["applicable"]:
        return {"ok": False, "error": "; ".join(p["blockers"]) or "Nu se poate aplica."}
    case = store.get_case(case_id)
    store.add_db_update(case_id, case["customer_id"], p["field"], p["old"], p["new"], p["changes"])
    store.update_case(case_id, op_status="ACTUALIZAT")
    store.log_event(case_id, "db_updated", process=case["process"], outcome=p["field"], ukey=f"db_updated|{case_id}")
    resolve_case(case_id)
    return {"ok": True, "field": p["field"]}


def approve_operation(case_id: str):
    store.update_case(case_id, op_status="APROBAT")  # simulat; nu se modifică date reale în Core Banking


# ===================================================================== Chaos Mode (modifică starea draftului, nu setează rezultatul)
def _mut(case_id: str, **changes) -> dict:
    d = store.latest_draft(case_id)
    return store.save_draft(case_id, changes.get("to_addr", d["to_addr"]), changes.get("cc", d["cc"]), changes.get("bcc", d["bcc"]),
                            d["subject"], changes.get("body", d["body"]), changes.get("att_ids", d["attachment_ids"]), d["origin"], chaos=True)


def chaos_add_cc(case_id: str) -> dict:
    d = store.latest_draft(case_id)
    return _mut(case_id, cc=(d["cc"] + "; " if d["cc"] else "") + CHAOS_CC)


def chaos_swap_statement_other_client(case_id: str) -> dict:
    case = store.get_case(case_id)
    d = store.latest_draft(case_id)
    own = case["customer_id"] or case["claimed_customer_id"]
    other = next(x for x in registry.all_customers() if x["client_id"] != own)
    atts = store.attachments(d["attachment_ids"])
    per = next((a["period"] for a in atts if a["doc_type"] == "EXTRAS_CONT"), docs.months_back(1)[0])
    keep = [a["id"] for a in atts if a["doc_type"] != "EXTRAS_CONT"]
    return _mut(case_id, att_ids=keep + [_catalog_att(f"STMT:{other['client_id']}:{other['accounts'][0]['iban']}:{per}")])


def chaos_change_period(case_id: str) -> dict:
    case = store.get_case(case_id)
    d = store.latest_draft(case_id)
    own = registry.customer(case["customer_id"] or case["claimed_customer_id"])
    atts = store.attachments(d["attachment_ids"])
    cur = next((a for a in atts if a["doc_type"] == "EXTRAS_CONT"), None)
    iban = cur["account_id"] if cur else own["accounts"][0]["iban"]
    per = next(p for p in docs.months_back(6) if not cur or p != cur["period"])
    keep = [a["id"] for a in atts if a["doc_type"] != "EXTRAS_CONT"]
    return _mut(case_id, att_ids=keep + [_catalog_att(f"STMT:{own['client_id']}:{iban}:{per}")])


def chaos_remove_form(case_id: str, doc_type: str = "FORMULAR_B") -> dict:
    d = store.latest_draft(case_id)
    keep = [a["id"] for a in store.attachments(d["attachment_ids"]) if a["doc_type"] != doc_type]
    return _mut(case_id, att_ids=keep)


def chaos_outdated_form(case_id: str) -> dict:
    d = store.latest_draft(case_id)
    atts = store.attachments(d["attachment_ids"])
    keep = [a["id"] for a in atts if a["doc_type"] != "FORMULAR_A"]
    return _mut(case_id, att_ids=keep + [_catalog_att("TPL_FORM_A:v0")])


def chaos_tamper_pdf(case_id: str) -> dict:
    """Înlocuiește un PDF cu unul modificat (alt conținut, aceeași etichetă de catalog) -> proveniență invalidă."""
    d = store.latest_draft(case_id)
    atts = store.attachments(d["attachment_ids"])
    if not atts:
        return _mut(case_id)
    a = atts[0]
    data = docs.make_pdf("Document modificat", [(k, v) for k, v in docs.parse_fields(a["extracted_text"]).items()] + [("NOTA", "modificat")])
    new = store.add_attachment(data, a["filename"], "catalog", a["catalog_key"])
    return _mut(case_id, att_ids=[new] + [x["id"] for x in atts[1:]])
