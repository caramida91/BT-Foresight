"""Baza de date: ce se păstrează efectiv (registrul de clienți sintetici + baza SQLite locală), în stil „People/List" Outlook.

Doar citire. Tabelele sunt HTML (fără pandas). Atașamentele se afișează fără conținutul binar.
"""
import os

import streamlit as st

from bt_foresight import config
from bt_foresight import registry
from bt_foresight import store
from bt_foresight import validators as V
from bt_foresight.ui import outlook as O

TABLES = {
    "messages": ("Mesaje", "ts DESC", ["id", "thread_id", "case_id", "direction", "from_addr", "to_addr", "cc", "bcc", "subject", "delivery_status", "ts"]),
    "cases": ("Cazuri", "created_ts DESC", ["id", "thread_id", "customer_id", "claimed_customer_id", "sender_addr", "subject", "process", "status",
                                            "verification_status", "op_status", "rework", "created_ts", "resolved_ts"]),
    "drafts": ("Drafturi", "ts DESC", ["case_id", "revision", "to_addr", "cc", "bcc", "subject", "origin", "chaos", "ts"]),
    "results": ("Rezultate Preflight", "ts DESC", ["case_id", "revision", "status", "ai_ok", "draft_hash", "ts"]),
    "attachments": ("Atașamente", "ts DESC", ["id", "filename", "size", "hash", "source", "catalog_key", "owner_id", "doc_type", "account_id", "period", "version", "ts"]),
    "events": ("Evenimente", "id DESC", ["id", "ts", "case_id", "revision", "process", "event_type", "issue_code", "severity", "mode", "outcome", "duration_seconds"]),
    "db_updates": ("Actualizări bază de date", "id DESC", ["id", "case_id", "client_id", "field", "old_value", "new_value", "ts"]),
}

CLIENT_COLS = ["client_id", "display_name", "tip_client", "email", "telefon", "localitate", "judet", "CNP", "CUI_CIF", "GDPR_semnat",
               "inregistrare_ONPCSB", "screening_sanctiuni", "PEP", "profil_risc"]


def _client_rows(q: str) -> list[dict]:
    rows = []
    for c in registry.all_customers():
        r = {k: c.get(k, "") for k in CLIENT_COLS}
        r["conturi"] = len(c["accounts"])
        r["adrese_verificate"] = ", ".join(c["verified_addresses"])
        if not q or q.lower() in " ".join(str(v) for v in r.values()).lower():
            rows.append(r)
    return rows


def render():
    with st.container(key="pane_db"):
        db = config.DB_PATH
        size = f"{os.path.getsize(db) / 1024:.0f} KB" if os.path.exists(db) else "—"
        st.markdown('<div class="ol-compose-h">Baza de date</div>', unsafe_allow_html=True)
        st.caption(f"Registrul clienților: {config.CSV_PATH.name} (sintetic, doar citire) · baza locală SQLite: {db.name} ({size}). "
                   "Actualizările aprobate se scriu într-un strat peste registru (reversibil prin „Resetează datele demo”).")
        q = st.text_input("Caută în tabelul curent", placeholder="nume, id client, adresă, status…", key="db_q", label_visibility="collapsed")
        names = ["Clienți (registru)"] + [v[0] for v in TABLES.values()]
        counts = {t: store.q1(f"SELECT COUNT(*) n FROM {t}")["n"] for t in TABLES}
        tabs = st.tabs([f"{n} ({len(registry.all_customers())})" if i == 0 else f"{n} ({counts[list(TABLES)[i - 1]]})" for i, n in enumerate(names)])
        with tabs[0]:
            rows = _client_rows(q)
            st.markdown(O.table(rows, CLIENT_COLS + ["conturi", "adrese_verificate"]), unsafe_allow_html=True)
            if rows:
                pick = st.selectbox("Fișa unui client (verificări din dosar)", [r["client_id"] for r in rows],
                                    format_func=lambda i: f"{i} · {registry.customer(i)['display_name']}", key="db_client")
                c = registry.customer(pick)
                chk = V.customer_file_checks(c)
                st.markdown(f"**{c['display_name']}** · {c['tip_client']} · conturi: " + ", ".join(f"{a['label']} `{a['iban']}`" for a in c["accounts"]))
                for x in chk["findings"]:
                    st.markdown(f"{'✅' if x['ok'] else ('⚠️' if x['severity'] != 'INFO' else 'ℹ️')} **{x['label']}:** {x['detail']}")
                st.caption("Documente în dosar: " + (", ".join(sorted(c["documente_list"])) or "—"))
        for i, (t, (label, order, cols)) in enumerate(TABLES.items(), 1):
            with tabs[i]:
                rows = store.q(f"SELECT {', '.join(cols)} FROM {t} ORDER BY {order}")
                if q:
                    rows = [r for r in rows if q.lower() in " ".join(str(v) for v in r.values()).lower()]
                if not rows:
                    O.empty("Niciun rând.", "🗄️")
                else:
                    st.markdown(O.table(rows, cols), unsafe_allow_html=True)
