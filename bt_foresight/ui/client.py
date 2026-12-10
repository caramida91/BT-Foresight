"""Client: cutia poștală Outlook a unui client sintetic (Inbox = răspunsuri de la bancă, Sent Items = cereri trimise). Fără SMTP."""
import streamlit as st

from bt_foresight import config
from bt_foresight import docs
from bt_foresight import registry
from bt_foresight import scenarios
from bt_foresight import store
from bt_foresight.ui import common as U
from bt_foresight.ui import outlook as O
from bt_foresight import validators as V
from bt_foresight import workflow as W


def _label(c):
    flag = "⚠ " if V.customer_file_checks(c)["escalations"] else ""
    return f"{flag}{c['client_id']} · {c['display_name']} · {c['tip_client']}"


def _templates(c):
    """Șabloane de test: {etichetă: (subiect, corp, chei_atașări, ce_demonstrează)}."""
    out = {scenarios.FREE: ("", "", [], "")}
    for label, sc in scenarios.build(c).items():
        out[label] = (sc["subject"], sc["body"], sc["keys"], sc["demo"])
    return out


def _apply_template(c):
    subj, body, keys, _ = _templates(c)[st.session_state["c_tpl"]]
    if subj or body:
        st.session_state["c_subject"], st.session_state["c_body"], st.session_state["c_keys"] = subj, body, list(keys)


def new_mail():
    """Buton „New mail" din panoul de foldere: deschide fereastra de compunere goală."""
    for k in ("c_subject", "c_body", "c_keys", "c_thread"):
        st.session_state.pop(k, None)
    st.session_state["c_tpl"] = scenarios.FREE
    st.session_state["c_compose"] = True


def _send(c, sender, thread_id):
    ids = []
    for k in st.session_state.get("c_keys", []):
        ids.append(store.add_attachment(docs.render(k), k.replace(":", "_") + ".pdf", "catalog", k))
    for f in st.session_state.get("c_files") or []:
        ids.append(store.add_attachment(f.getvalue(), f.name, "upload"))
    subject = st.session_state.get("c_subject", "").strip() or "(fără subiect)"
    r = store.receive_client_message(c["client_id"], sender, subject, st.session_state.get("c_body", ""), ids, thread_id)
    st.session_state["c_flash"] = f"Mesaj trimis băncii (caz {r['case_id']}, {len(ids)} atașamente)."
    for k in ("c_subject", "c_body", "c_keys", "c_thread"):
        st.session_state.pop(k, None)
    st.session_state["c_tpl"] = scenarios.FREE
    st.session_state["c_uploader_n"] = st.session_state.get("c_uploader_n", 0) + 1
    st.session_state["c_compose"] = False
    st.session_state["folder_client"] = "sent"
    st.session_state["c_sel"] = r["message_id"]


def _list_pane(msgs: list[dict], folder: str):
    title = "Inbox" if folder == "inbox" else "Sent Items"
    seen = st.session_state.setdefault("c_seen", set())
    with st.container(key="pane_list"):
        O.list_head(title, f"{len(msgs)} mesaje", ("Focused", "Other") if folder == "inbox" else ())
        if not msgs:
            O.empty("Nu ai primit mesaje de la bancă. Mesajele blocate sau în analiză NU ajung aici." if folder == "inbox"
                    else "Nimic trimis încă. Apasă „New mail”.", "📭")
        for m in msgs:
            other = m["from_addr"] if folder == "inbox" else m["to_addr"]
            who = U.display_name(other) if folder == "inbox" else "To: " + U.display_name(other)
            if O.message_row(m["id"], who, m["subject"], m["body"], m["ts"], selected=st.session_state.get("c_sel") == m["id"],
                             unread=(folder == "inbox" and m["id"] not in seen), attachments=len(m["attachment_ids"])):
                st.session_state["c_sel"] = m["id"]
                st.session_state["c_compose"] = False
                seen.add(m["id"])
                st.rerun()


def _reading_pane(msgs: list[dict], folder: str, c):
    by_id = {m["id"]: m for m in msgs}
    m = by_id.get(st.session_state.get("c_sel"))
    with st.container(key="pane_read"):
        if st.session_state.get("c_flash"):
            O.banner(st.session_state.pop("c_flash"))
        if not m:
            O.empty("Selectați un element de citit", "✉️")
            return
        O.reading_header(m["subject"], U.display_name(m["from_addr"]), m["from_addr"], m["to_addr"], m["cc"], m["ts"])
        b1, b2, _ = st.columns([1, 1.6, 4])
        if b1.button("↩ Reply", key=f"reply_{m['id']}"):
            st.session_state["c_thread"] = m["thread_id"]
            st.session_state["c_subject"] = "Re: " + m["subject"].removeprefix("Re: ")
            st.session_state["c_body"] = ""
            st.session_state["c_compose"] = True
            st.rerun()
        O.message_body(m["body"])
        U.attachment_buttons(m["attachment_ids"], f"in_{m['id']}")
        case = store.get_case(m["case_id"])
        if folder == "inbox" and case and case["status"] == "Livrat":
            confirmed = store.q1("SELECT 1 x FROM events WHERE case_id=? AND event_type='client_confirmed'", (case["id"],))
            if confirmed:
                O.banner("Ai confirmat primirea. Dosarul rămâne în analiza băncii.")
            else:
                x1, x2, _ = st.columns([1.3, 1.6, 3])
                if x1.button("✅ Confirm primirea", key=f"conf_{m['id']}"):
                    st.session_state["c_flash"] = W.client_confirm_receipt(case["id"])
                    st.rerun()
                if x2.button("⚠️ Semnalez o discrepanță", key=f"disc_{m['id']}"):
                    W.client_report_discrepancy(case["id"])
                    st.session_state["c_flash"] = "Discrepanța a fost semnalată; cazul a fost redeschis la bancă."
                    st.rerun()
        elif folder == "inbox" and case and case["status"] == "Rezolvat":
            O.banner("Caz închis")


def _compose_pane(c, sender, msgs_all: list[dict]):
    with st.container(key="pane_compose"):
        threads = {"(mesaj nou)": None} | {f"{m['thread_id']} · {m['subject']}": m["thread_id"] for m in {x["thread_id"]: x for x in msgs_all}.values()}
        cur = st.session_state.get("c_thread")
        st.markdown(f'<div class="ol-compose-h">{"Răspuns" if cur else "Mesaj nou"}</div>', unsafe_allow_html=True)
        s1, s2, _ = st.columns([1, 1, 6])
        s1.button("➤ Send", type="primary", key="c_send", on_click=_send, args=(c, sender, cur))
        if s2.button("🗑 Discard", key="c_discard"):
            st.session_state["c_compose"] = False
            st.rerun()
        tpls = _templates(c)
        st.selectbox("Scenariu de test (doar pentru demo) — completează mesajul și atașările", list(tpls), key="c_tpl", on_change=_apply_template, args=(c,))
        if tpls.get(st.session_state.get("c_tpl"), ("", "", [], ""))[3]:
            st.caption("🎯 Demonstrează: " + tpls[st.session_state["c_tpl"]][3])
        st.text_input("From", sender, disabled=True)
        st.text_input("To", config.BANK_ADDRESS, disabled=True)
        if cur:
            st.caption(f"În conversația {cur} (adresa expeditorului decide dacă se unește cu dosarul existent)")
        st.text_input("Subject", key="c_subject", placeholder="Add a subject")
        st.text_area("Body", key="c_body", height=200, placeholder="Scrieți mesajul aici", label_visibility="collapsed")
        st.multiselect("Atașează din catalogul de PDF-uri sintetice (include variante cu probleme: nesemnat, expirat, adresă veche…)",
                       docs.client_catalog(c["client_id"]), format_func=docs.catalog_label, key="c_keys")
        st.file_uploader("…sau încarcă un fișier local (proveniență necunoscută)", type=["pdf", "txt", "png"], accept_multiple_files=True,
                         key=f"c_files_{st.session_state.get('c_uploader_n', 0)}")
        st.session_state["c_files"] = st.session_state.get(f"c_files_{st.session_state.get('c_uploader_n', 0)}")


def account_picker() -> tuple[dict, str]:
    """Contul de client activ + adresa de expediere (în panoul de foldere). Întoarce (client, adresă_expeditor)."""
    custs = registry.all_customers()
    ids = [c["client_id"] for c in custs]
    sel = st.selectbox("Cont client sintetic (⚠ = dosar cu escaladări)", ids, format_func=lambda i: _label(registry.customer(i)), key="client_sel")
    c = registry.customer(sel)
    opts = {f"Principală verificată: {c['verified_addresses'][0]}": c["verified_addresses"][0]}
    if len(c["verified_addresses"]) > 1:
        opts[f"Secundară verificată: {c['verified_addresses'][1]}"] = c["verified_addresses"][1]
    opts["Adresă necunoscută: necunoscut@mailinator-fictiv.ro"] = "necunoscut@mailinator-fictiv.ro"
    label = st.selectbox("Trimite de la (nu echivalează cu autorizarea adresei)", list(opts), key="client_sender")
    return c, opts[label]


def counts(client_id: str) -> tuple[int, int]:
    return len(store.client_messages(client_id, "out")), len(store.client_messages(client_id, "in"))


def render(folder: str, c: dict, sender: str):
    inbox = store.client_messages(c["client_id"], "out")
    sent = store.client_messages(c["client_id"], "in")
    msgs = inbox if folder == "inbox" else sent
    left, right = st.columns([1.15, 2.7], gap="small")
    with left:
        _list_pane(msgs, folder)
    with right:
        if st.session_state.get("c_compose"):
            _compose_pane(c, sender, sent + inbox)
        else:
            _reading_pane(msgs, folder, c)
