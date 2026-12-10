"""BT Foresight - MVP demo (Streamlit). Pornire: streamlit run app.py"""
import os

import streamlit as st

from bt_foresight import ai as ai_mod
from bt_foresight import config
from bt_foresight import store
from bt_foresight.ui import client as ui_client
from bt_foresight.ui import common as U
from bt_foresight.ui import dashboard as ui_dashboard
from bt_foresight.ui import employee as ui_employee

st.set_page_config(page_title="BT Foresight", page_icon="🟡", layout="wide")
store.init()
U.inject_css()

with st.sidebar:
    st.markdown("# BT Foresight")
    st.caption("Test the email before the customer does.")
    page = st.radio("Interfață", ["👤 Client", "🧑‍💼 Angajat", "📊 Management"], label_visibility="collapsed")
    st.markdown("---")
    st.markdown("### Claude (verificări AI)")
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
    st.markdown("---")
    if st.button("🧹 Resetează datele demo"):
        store.reset()
        for k in list(st.session_state):
            if k not in ("api_key", "model"):
                del st.session_state[k]
        st.rerun()
    st.caption("Date și documente exclusiv sintetice. Nu se modifică date reale în Core Banking; nu se trimit e-mailuri reale. "
               "Aplicația nu evaluează bonitatea (AI Act).")

if page.startswith("👤"):
    ui_client.render()
elif page.startswith("🧑"):
    ui_employee.render(ai)
else:
    ui_dashboard.render()
