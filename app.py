"""BT Foresight - MVP demo (Streamlit, în stil Outlook). Pornire: streamlit run app.py

Module (panoul din stânga): Mail · Client (cutia unui client sintetic), Mail · Angajat BT (cutia băncii + panoul add-in
„BT Foresight"), Baza de date, Management.
"""
import os

import streamlit as st

from bt_foresight import ai as ai_mod
from bt_foresight import config
from bt_foresight import scenarios
from bt_foresight import store
from bt_foresight.ui import client as ui_client
from bt_foresight.ui import common as U
from bt_foresight.ui import dashboard as ui_dashboard
from bt_foresight.ui import database as ui_database
from bt_foresight.ui import employee as ui_employee
from bt_foresight.ui import outlook as O

st.set_page_config(page_title="Outlook · BT Foresight", page_icon="📧", layout="wide", initial_sidebar_state="expanded")
store.init()
U.inject_css()
O.inject()

MODULES = [("client", "✉️", "Mail · Client"), ("staff", "🏦", "Mail · Angajat BT"), ("db", "🗄️", "Baza de date"), ("dash", "📊", "Management")]
mod = st.session_state.setdefault("mod", "client")


def folders(key: str, items: list[tuple[str, str, str, int | None]]):
    cur = st.session_state.setdefault(f"folder_{key}", items[0][0])
    for fid, icon, label, n in items:
        if O.folder_row(f"{key}_{fid}", icon, label, n, cur == fid):
            st.session_state[f"folder_{key}"] = fid
            if key == "client":
                st.session_state["c_compose"] = False
            st.rerun()


with st.sidebar:
    O.section_title("Aplicații")
    for k, icon, label in MODULES:
        if O.folder_row(f"mod_{k}", icon, label, None, mod == k):
            st.session_state["mod"] = k
            st.rerun()
    st.markdown("---")

    account = ("Administrator demo", "BT Foresight")
    if mod == "client":
        client, sender = ui_client.account_picker()
        account = (client["display_name"], sender)
        with st.container(key="newmail"):
            st.button("✉  New mail", on_click=ui_client.new_mail, key="btn_newmail", use_container_width=True)
        n_in, n_sent = ui_client.counts(client["client_id"])
        O.section_title("Folders")
        folders("client", [("inbox", "📥", "Inbox", n_in), ("sent", "📤", "Sent Items", None)])
    elif mod == "staff":
        account = ("Angajat BT", config.BANK_ADDRESS)
        st.markdown(f"**{config.BANK_NAME}**  \n{config.BANK_ADDRESS}")
        n_inbox, n_sent, n_arch = ui_employee.counts()
        O.section_title("Folders")
        folders("staff", [("inbox", "📥", "Inbox", n_inbox), ("sent", "📤", "Sent Items", n_sent), ("archive", "🗃️", "Archive", n_arch or None)])

    st.markdown("---")
    with st.expander("⚙ Setări Claude și date demo"):
        key = st.text_input("Cheie API Anthropic", type="password", value=st.session_state.get("api_key", ""),
                            help="Alternativ: variabila de mediu ANTHROPIC_API_KEY sau `ant auth login`. Cheia nu este salvată pe disc.")
        st.session_state["api_key"] = key
        model = st.text_input("Model", value=st.session_state.get("model", config.DEFAULT_MODEL))
        st.session_state["model"] = model
        ai = ai_mod.AI(api_key=key or None, model=model)
        configured = bool(key or os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))
        st.caption("🟢 credențiale detectate" if configured else "🔴 fără cheie: AI indisponibil → fără PASS automat (REVIEW)")
        st.caption(f"Endpoint: {os.getenv('ANTHROPIC_BASE_URL') or 'API Anthropic (implicit)'} · sursă: {'.env / mediu' if configured and not key else 'câmpul de mai sus' if key else '—'}")
        if st.button("Testează conexiunea"):
            r = ai._call('Răspunde cu JSON: {"ok": true}', max_tokens=200, effort="low")
            st.success("Claude răspunde ✔") if r["ok"] else st.error(r["error"])
        if st.button("📨 Încarcă scenarii demo (12 mesaje de la clienți)",
                     help="Adaugă în inboxul angajatului 12 cazuri variate: extras corect/ambiguu/alt cont, actualizări cu documente problematice, "
                          "client începător (Twin), cereri multiple (TimeMachine), mesaj cu injecție. Nu rulează AI."):
            st.session_state["seed_report"] = scenarios.seed_demo()
            st.session_state["mod"], st.session_state["folder_staff"] = "staff", "inbox"
            st.rerun()
        if st.button("🧹 Resetează datele demo"):
            store.reset()
            for k in list(st.session_state):
                if k not in ("api_key", "model", "mod"):
                    del st.session_state[k]
            st.rerun()
        st.caption("Date și documente exclusiv sintetice. Nu se modifică date reale în Core Banking; nu se trimit e-mailuri reale. "
                   "Aplicația nu evaluează bonitatea (AI Act).")

O.topbar(*account)

_rep = st.session_state.pop("seed_report", None)
if _rep:
    st.success(f"Au fost adăugate {len(_rep)} cazuri demo în Inbox-ul angajatului (Mail · Angajat BT). Ce demonstrează fiecare:")
    st.code("\n".join(f"{r['case_id']}  {r['client']}\n    {r['scenario']}  →  {r['demo']}" for r in _rep), language=None)

if mod == "client":
    ui_client.render(st.session_state.get("folder_client", "inbox"), client, sender)
elif mod == "staff":
    ui_employee.render(ai, st.session_state.get("folder_staff", "inbox"))
elif mod == "db":
    ui_database.render()
else:
    with st.container(key="pane_db"):
        ui_dashboard.render()
