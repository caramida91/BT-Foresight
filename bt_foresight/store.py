"""Persistență locală SQLite: mesaje, atașamente, cazuri, drafturi, rezultate preflight, evenimente."""
import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime

from bt_foresight import config
from bt_foresight import docs
from bt_foresight import registry

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages(
  id TEXT PRIMARY KEY, thread_id TEXT, case_id TEXT, direction TEXT, from_addr TEXT, to_addr TEXT,
  cc TEXT, bcc TEXT, subject TEXT, body TEXT, attachment_ids TEXT, delivery_status TEXT, ts TEXT, customer_id TEXT);
CREATE TABLE IF NOT EXISTS attachments(
  id TEXT PRIMARY KEY, filename TEXT, size INTEGER, hash TEXT, source TEXT, catalog_key TEXT,
  owner_id TEXT, doc_type TEXT, account_id TEXT, period TEXT, version TEXT, extracted_text TEXT, data BLOB, ts TEXT);
CREATE TABLE IF NOT EXISTS cases(
  id TEXT PRIMARY KEY, thread_id TEXT, customer_id TEXT, claimed_customer_id TEXT, sender_addr TEXT, subject TEXT,
  process TEXT, status TEXT, verification_status TEXT, analysis TEXT, analyzed_msgs INTEGER DEFAULT 0,
  op_status TEXT DEFAULT 'NONE', rework INTEGER DEFAULT 0, created_ts TEXT, resolved_ts TEXT);
CREATE TABLE IF NOT EXISTS drafts(
  case_id TEXT, revision INTEGER, to_addr TEXT, cc TEXT, bcc TEXT, subject TEXT, body TEXT,
  attachment_ids TEXT, origin TEXT, chaos INTEGER DEFAULT 0, ts TEXT, PRIMARY KEY(case_id, revision));
CREATE TABLE IF NOT EXISTS results(
  case_id TEXT, revision INTEGER, draft_hash TEXT, status TEXT, issues TEXT, ai_ok INTEGER, twin TEXT, ts TEXT,
  PRIMARY KEY(case_id, revision));
CREATE TABLE IF NOT EXISTS dismissals(
  case_id TEXT, fid TEXT, ts TEXT, PRIMARY KEY(case_id, fid));
CREATE TABLE IF NOT EXISTS db_updates(
  id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, client_id TEXT, field TEXT, old_value TEXT, new_value TEXT,
  changes TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS timemachine(
  case_id TEXT, revision INTEGER, before_rev INTEGER, data TEXT, ts TEXT, PRIMARY KEY(case_id, revision));
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ukey TEXT UNIQUE, ts TEXT, case_id TEXT, message_id TEXT, revision INTEGER,
  process TEXT, event_type TEXT, issue_code TEXT, severity TEXT, issue_id TEXT, mode TEXT, outcome TEXT, duration_seconds REAL);
"""


@contextmanager
def conn():
    c = sqlite3.connect(config.DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init():
    with conn() as c:
        c.executescript(SCHEMA)


def reset():
    with conn() as c:
        for t in ("messages", "attachments", "cases", "drafts", "results", "events", "dismissals", "db_updates", "timemachine"):
            c.execute(f"DELETE FROM {t}")


def q(sql, params=()):
    with conn() as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]


def q1(sql, params=()):
    r = q(sql, params)
    return r[0] if r else None


def x(sql, params=()):
    with conn() as c:
        c.execute(sql, params)


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def j(v):
    return json.dumps(v, ensure_ascii=False)


# ------------------------------------------------------------------ attachments
def add_attachment(data: bytes, filename: str, source: str, catalog_key: str | None = None) -> str:
    """Salvează un atașament (ID + hash). Sursa 'catalog' = proveniență cunoscută; 'upload' = necunoscută."""
    info = docs.inspect(data)
    # identificatorii se citesc din textul PDF, nu din numele fișierului / cheia de catalog
    f = info["fields"]
    owner = f.get("TITULAR_ID") or f.get("CLIENT_ID") or (docs.BANK if "TPL_" in (catalog_key or "") else None)
    aid = "ATT-" + uuid.uuid4().hex[:10]
    x("INSERT INTO attachments VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
      (aid, filename, len(data), info["hash"], source, catalog_key, owner, info["doc_type"],
       f.get("IBAN"), f.get("PERIOADA"), f.get("VERSIUNE"), info["text"], data, now()))
    return aid


def attachment(aid: str) -> dict | None:
    return q1("SELECT * FROM attachments WHERE id=?", (aid,))


def attachments(ids: list[str]) -> list[dict]:
    return [a for a in (attachment(i) for i in ids) if a]


def provenance_ok(att: dict) -> bool:
    """Atașament din catalog, neschimbat față de documentul de catalog (hash identic)."""
    if att["source"] != "catalog" or not att["catalog_key"]:
        return False
    try:
        return docs.sha256(docs.render(att["catalog_key"])) == att["hash"]
    except Exception:
        return False


# ------------------------------------------------------------------ messages & cases
def _next_case_id() -> str:
    n = q1("SELECT COUNT(*) n FROM cases")["n"]
    return f"CASE-{n + 1:04d}"


def receive_client_message(customer_id: str, from_addr: str, subject: str, body: str, att_ids: list[str],
                           thread_id: str | None = None) -> dict:
    """Mesaj nou de la client -> inbox angajat. Asocierea cu un caz existent se face doar dacă adresa e verificată."""
    cust = registry.customer(customer_id)
    verified_addr = from_addr.lower() in [a.lower() for a in cust["verified_addresses"]]
    case = None
    if thread_id:
        case = q1("SELECT * FROM cases WHERE thread_id=?", (thread_id,))
        if case and not (verified_addr and case["customer_id"] == customer_id):
            case = None  # adresă neverificată: nu se unește automat; caz nou
            thread_id = None
    if case is None:
        thread_id = thread_id or "THR-" + uuid.uuid4().hex[:8]
        cid = _next_case_id()
        x("INSERT INTO cases(id,thread_id,customer_id,claimed_customer_id,sender_addr,subject,process,status,"
          "verification_status,created_ts) VALUES(?,?,?,?,?,?,?,?,?,?)",
          (cid, thread_id, customer_id if verified_addr else None, customer_id, from_addr, subject, None, "Nou",
           "VERIFIED" if verified_addr else "UNVERIFIED", now()))
        case = q1("SELECT * FROM cases WHERE id=?", (cid,))
    elif case["status"] in ("Rezolvat", "Livrat"):
        x("UPDATE cases SET status='Nou' WHERE id=?", (case["id"],))
    mid = "MSG-" + uuid.uuid4().hex[:8]
    x("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
      (mid, case["thread_id"], case["id"], "in", from_addr, config.BANK_ADDRESS, "", "", subject, body, j(att_ids),
       "delivered", now(), customer_id))
    return {"message_id": mid, "case_id": case["id"], "thread_id": case["thread_id"]}


def deliver_to_client(case_id: str, d: dict) -> str:
    """Livrare simulată (exact o dată per revizie) în inboxul clientului."""
    case = get_case(case_id)
    mid = "MSG-" + uuid.uuid4().hex[:8]
    x("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
      (mid, case["thread_id"], case_id, "out", config.BANK_ADDRESS, d["to_addr"], d.get("cc", ""), d.get("bcc", ""),
       d["subject"], d["body"], d["attachment_ids"] if isinstance(d["attachment_ids"], str) else j(d["attachment_ids"]),
       "delivered", now(), case["customer_id"] or case["claimed_customer_id"]))
    return mid


def get_case(case_id: str) -> dict | None:
    return q1("SELECT * FROM cases WHERE id=?", (case_id,))


def list_cases() -> list[dict]:
    return q("SELECT * FROM cases ORDER BY created_ts DESC, id DESC")


def case_messages(case_id: str) -> list[dict]:
    rows = q("SELECT * FROM messages WHERE case_id=? ORDER BY ts, rowid", (case_id,))
    for r in rows:
        r["attachment_ids"] = json.loads(r["attachment_ids"] or "[]")
    return rows


def client_messages(customer_id: str, direction: str) -> list[dict]:
    """direction: 'out' = primite de client (de la bancă); 'in' = trimise de client."""
    rows = q("SELECT * FROM messages WHERE customer_id=? AND direction=? ORDER BY ts DESC, rowid DESC", (customer_id, direction))
    for r in rows:
        r["attachment_ids"] = json.loads(r["attachment_ids"] or "[]")
    return rows


def update_case(case_id: str, **kw):
    sets = ", ".join(f"{k}=?" for k in kw)
    x(f"UPDATE cases SET {sets} WHERE id=?", (*kw.values(), case_id))


def merge_cases(src_id: str, dst_id: str):
    """Unire autorizată a două cazuri ale aceluiași client verificat."""
    dst = get_case(dst_id)
    x("UPDATE messages SET case_id=?, thread_id=? WHERE case_id=?", (dst_id, dst["thread_id"], src_id))
    x("DELETE FROM cases WHERE id=?", (src_id,))
    update_case(dst_id, analyzed_msgs=-1)  # forțează reanalizarea


def confirm_identity(case_id: str):
    """Identitate confirmată de angajat pe canal autorizat (simulat). Nu face adresa verificată pentru viitor."""
    case = get_case(case_id)
    update_case(case_id, customer_id=case["claimed_customer_id"], verification_status="CONFIRMED_MANUAL", analyzed_msgs=-1)


# ------------------------------------------------------------------ drafts & results
def draft_hash(d: dict) -> str:
    ids = d["attachment_ids"] if isinstance(d["attachment_ids"], list) else json.loads(d["attachment_ids"] or "[]")
    atts = sorted((a["id"], a["hash"]) for a in attachments(ids))
    payload = j([d["to_addr"], d["cc"], d["bcc"], d["subject"], d["body"], atts])
    return hashlib.sha256(payload.encode()).hexdigest()


def latest_draft(case_id: str) -> dict | None:
    d = q1("SELECT * FROM drafts WHERE case_id=? ORDER BY revision DESC LIMIT 1", (case_id,))
    if d:
        d["attachment_ids"] = json.loads(d["attachment_ids"] or "[]")
    return d


def save_draft(case_id: str, to_addr: str, cc: str, bcc: str, subject: str, body: str, att_ids: list[str],
               origin: str, chaos: bool = False) -> dict:
    prev = latest_draft(case_id)
    rev = (prev["revision"] + 1) if prev else 1
    x("INSERT INTO drafts VALUES(?,?,?,?,?,?,?,?,?,?,?)",
      (case_id, rev, to_addr, cc, bcc, subject, body, j(att_ids), origin, int(chaos or (prev and prev["chaos"]) or 0), now()))
    return latest_draft(case_id)


def save_result(case_id: str, revision: int, dhash: str, status: str, issues: list, ai_ok: bool, twin=None):
    x("INSERT OR REPLACE INTO results VALUES(?,?,?,?,?,?,?,?)",
      (case_id, revision, dhash, status, j(issues), int(ai_ok), j(twin) if twin is not None else None, now()))


def get_result(case_id: str, revision: int) -> dict | None:
    r = q1("SELECT * FROM results WHERE case_id=? AND revision=?", (case_id, revision))
    if r:
        r["issues"] = json.loads(r["issues"])
        r["twin"] = json.loads(r["twin"]) if r["twin"] else None
    return r


# ------------------------------------------------------------------ respingeri REVIEW (decizia angajatului)
def fid(i: dict) -> str:
    """Identificator stabil al unei constatări (cod + cheie + dovadă), valabil între revizii."""
    return hashlib.sha1(f"{i['code']}|{i.get('key', '')}|{i.get('evidence', '')}".encode()).hexdigest()[:12]


def dismissed_ids(case_id: str) -> set[str]:
    return {r["fid"] for r in q("SELECT fid FROM dismissals WHERE case_id=?", (case_id,))}


def dismiss(case_id: str, i: dict):
    x("INSERT OR IGNORE INTO dismissals VALUES(?,?,?)", (case_id, fid(i), now()))


def restore(case_id: str, i: dict):
    x("DELETE FROM dismissals WHERE case_id=? AND fid=?", (case_id, fid(i)))


# ------------------------------------------------------------------ TimeMachine (simulare; separată de rezultatele observate)
def save_tm(case_id: str, revision: int, before_rev: int, data: dict):
    x("INSERT OR REPLACE INTO timemachine VALUES(?,?,?,?,?)", (case_id, revision, before_rev, j(data), now()))


def _tm_row(r):
    if r:
        r["data"] = json.loads(r["data"])
    return r


def get_tm(case_id: str, revision: int) -> dict | None:
    return _tm_row(q1("SELECT * FROM timemachine WHERE case_id=? AND revision=?", (case_id, revision)))


def all_tm() -> list[dict]:
    """Ultima simulare per caz."""
    rows = q("SELECT * FROM timemachine t WHERE revision=(SELECT MAX(revision) FROM timemachine WHERE case_id=t.case_id) ORDER BY case_id")
    return [_tm_row(r) for r in rows]


def first_draft(case_id: str) -> dict | None:
    d = q1("SELECT * FROM drafts WHERE case_id=? ORDER BY revision ASC LIMIT 1", (case_id,))
    if d:
        d["attachment_ids"] = json.loads(d["attachment_ids"] or "[]")
    return d


# ------------------------------------------------------------------ actualizări bază de date (strat peste CSV; reversibil prin reset)
def customer_overlay(client_id: str) -> dict:
    out = {}
    for r in q("SELECT changes FROM db_updates WHERE client_id=? ORDER BY id", (client_id,)):
        out.update(json.loads(r["changes"]))
    return out


registry.overlay_provider = customer_overlay


def add_db_update(case_id: str, client_id: str, field: str, old: str, new: str, changes: dict):
    x("INSERT INTO db_updates(case_id,client_id,field,old_value,new_value,changes,ts) VALUES(?,?,?,?,?,?,?)",
      (case_id, client_id, field, old, new, j(changes), now()))


def db_updates(case_id: str | None = None) -> list[dict]:
    if case_id:
        return q("SELECT * FROM db_updates WHERE case_id=? ORDER BY id", (case_id,))
    return q("SELECT * FROM db_updates ORDER BY id DESC")


# ------------------------------------------------------------------ events (idempotente)
def log_event(case_id, event_type, *, revision=None, message_id=None, process=None, issue_code=None, severity=None,
              issue_id=None, mode="demo", outcome=None, duration=None, ukey=None):
    ukey = ukey or f"{event_type}|{case_id}|{revision}|{issue_id}|{message_id}"
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO events(ukey,ts,case_id,message_id,revision,process,event_type,issue_code,severity,"
                  "issue_id,mode,outcome,duration_seconds) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (ukey, now(), case_id, message_id, revision, process, event_type, issue_code, severity, issue_id, mode,
                   outcome, duration))


def events() -> list[dict]:
    return q("SELECT * FROM events ORDER BY id")
