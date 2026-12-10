"""Client Digital Twin și TimeMachine pentru mesajul din Outlook (aceleași prompturi ca în aplicația Streamlit).

Sunt instrumente INFORMATIVE: nu influențează statusul BLOCK/REVIEW/PASS și nu inventează rezultate (fără AI => indisponibil).
Pentru TimeMachine, „prima variantă" a mesajului se păstrează doar în memoria serverului, pe o sesiune anonimă (UUID din
add-in), maximum 24 h; nu se scrie nimic pe disc.
"""
import threading
import time
from collections import OrderedDict

from bt_foresight import docs
from bt_foresight.outlook import check as OC
from bt_foresight import workflow as W

PROFILES = ("începător", "grăbit", "securitate")
NO_AI = "AI neconfigurat: simularea este indisponibilă (nu se inventează rezultate)."
TTL, MAX_SESSIONS = 24 * 3600, 500
_FIRST: "OrderedDict[str, dict]" = OrderedDict()
_LOCK = threading.Lock()


def _valid(session) -> bool:
    return isinstance(session, str) and 8 <= len(session) <= 80


def remember_first(session, payload: dict, result: dict) -> None:
    """Salvează prima verificare dintr-o sesiune (ancora „înainte de corecție" pentru TimeMachine)."""
    if not _valid(session):
        return
    with _LOCK:
        now = time.time()
        for k in [k for k, v in _FIRST.items() if now - v["ts"] > TTL]:
            del _FIRST[k]
        if session not in _FIRST:
            _FIRST[session] = {"ts": now, "body": OC.split_reply(payload.get("body") or "")[0], "issues": result["issues"]}
            while len(_FIRST) > MAX_SESSIONS:
                _FIRST.popitem(last=False)


def get_first(session) -> dict | None:
    with _LOCK:
        return _FIRST.get(session) if _valid(session) else None


def _context(payload: dict) -> tuple[str, list[dict], list[str]]:
    own, quoted = OC.split_reply(str(payload.get("body") or ""))
    inbound = [{"de_la": "conversație citată", "text": quoted}] if quoted else [{"de_la": "subiect", "text": str(payload.get("subject") or "")}]
    atts = [a for a in OC._inspect_attachments([a for a in (payload.get("attachments") or []) if isinstance(a, dict)]) if not a["inline"]]
    labels = [docs.KNOWN_TYPES.get(a["doc_type"]) or a["filename"] for a in atts]
    return own, inbound, labels


def run_twin(ai, payload: dict, profile: str) -> dict:
    if ai is None:
        return {"ok": False, "error": NO_AI}
    own, inbound, labels = _context(payload)
    r = ai.twin(profile if profile in PROFILES else PROFILES[0], inbound, own, labels)
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    d = r["data"]
    steps = [{"step": str(s.get("step", ""))[:300], "blocked": bool(s.get("blocked")), "question": str(s.get("question", ""))[:300]}
             for s in (d.get("steps") or []) if isinstance(s, dict)][:12]
    return {"ok": True, "data": {"steps": steps, "remaining_questions": [str(q)[:300] for q in (d.get("remaining_questions") or [])][:8],
                                 "verdict": str(d.get("verdict", ""))[:400]}}


def run_timemachine(ai, payload: dict, current: dict, twin_blockers: list[str] | None = None) -> dict:
    """current = rezultatul verificării curente (check_outgoing). Compară prima variantă a sesiunii cu cea curentă."""
    if ai is None:
        return {"ok": False, "error": NO_AI}
    own, inbound, _ = _context(payload)
    first = get_first(payload.get("session"))
    sig = lambda issues: {(i["code"], i["key"]) for i in issues if i["severity"] != "INFO"}
    same = first is None or (first["body"].strip() == own.strip() and sig(first["issues"]) == sig(current["issues"]))
    before = {"body": own, "issues": W._tm_issue_view(current["issues"])} if first is None else \
             {"body": first["body"], "issues": W._tm_issue_view(first["issues"])}
    after = None if same else {"body": own, "issues": W._tm_issue_view(current["issues"])}
    process = W.regex_process(f"{payload.get('subject', '')} {own}")
    critical = any(i["severity"] == "BLOCK" for i in (first["issues"] if first else current["issues"]))
    r = ai.timemachine(process, inbound, before, after, [str(b)[:300] for b in (twin_blockers or [])][:8], critical)
    if not r["ok"]:
        return {"ok": False, "error": r["error"]}
    out = W.clean_trajectories(r["data"], same)
    out["critical"] = critical
    return {"ok": True, "data": out, "compared_versions": not same}


def run_rewrite(ai, payload: dict, twin: dict) -> dict:
    """Reformulare asistată după Twin. Doar o PROPUNERE: nu modifică mesajul; arată și verdictul regulilor pentru textul propus."""
    if ai is None:
        return {"ok": False, "error": NO_AI}
    twin = twin if isinstance(twin, dict) else {}
    clean = {"steps": [{"step": str(s.get("step", ""))[:300], "blocked": bool(s.get("blocked")), "question": str(s.get("question", ""))[:300]}
                       for s in (twin.get("steps") or []) if isinstance(s, dict)][:12],
             "remaining_questions": [str(q)[:300] for q in (twin.get("remaining_questions") or [])][:8],
             "verdict": str(twin.get("verdict", ""))[:400]}
    if not W.has_twin_blockers(clean):
        return {"ok": False, "error": "Twin nu a găsit blocaje de rezolvat."}
    own, quoted = OC.split_reply(str(payload.get("body") or ""))
    r = ai.revise_draft(str(payload.get("subject") or ""), own, W.twin_issue(clean))
    new = str((r.get("data") or {}).get("body", "")).strip() if r["ok"] else ""
    if not new:
        return {"ok": False, "error": r.get("error") or "Claude nu a returnat un text."}
    full = new[:8000] + (f"\n\n{quoted}" if quoted else "")
    check = OC.check_outgoing({**payload, "body": full, "use_ai": False})
    return {"ok": True, "data": {"body": new[:8000], "full_body": full, "status": check["status"],
                                 "issues": [{"code": i["code"], "severity": i["severity"], "evidence": i["evidence"]}
                                            for i in check["issues"] if i["severity"] != "INFO"][:6]}}
