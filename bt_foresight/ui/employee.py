"""Angajat: cutia poștală Outlook a băncii (Inbox cazuri | citire + răspuns | panoul add-in „BT Foresight")."""

import html
import json

import streamlit as st

from bt_foresight import config
from bt_foresight import docs
from bt_foresight import registry
from bt_foresight import store
from bt_foresight.ui import common as U
from bt_foresight.ui import outlook as O
from bt_foresight import validators as V
from bt_foresight import workflow as W

STATUS_ICON = {"Nou": "🟡", "În analiză": "🟠", "Livrat": "✉️", "Rezolvat": "✅"}


def _case_label(c):
    """Etichetă STABILĂ (nu depinde de stare/proces, altfel widgetul radio s-ar reseta după analiză)."""
    cust = registry.customer(c["customer_id"] or c["claimed_customer_id"])
    return f"{c['id']} · {cust['display_name']}"


def _editor(case, cust, seed, tag, ai):
    k = f"{case['id']}_{tag}"
    to = st.text_input("To", seed["to"], key=f"to_{k}")
    cc = st.text_input("CC", seed.get("cc", ""), key=f"cc_{k}")
    bcc = st.text_input("BCC", seed.get("bcc", ""), key=f"bcc_{k}")
    subj = st.text_input("Subject", seed["subject"], key=f"sub_{k}")
    body = st.text_area("Body", seed["body"], height=240, key=f"body_{k}")
    options = list(dict.fromkeys(docs.employee_catalog(cust["client_id"]) + seed["att_keys"]))
    keys = st.multiselect("Atașamente (din catalogul băncii)", options, default=seed["att_keys"], format_func=docs.catalog_label, key=f"att_{k}")
    if st.button("💾 Salvează revizia și rulează Preflight", type="primary", key=f"save_{k}"):
        ids = [W._catalog_att(x) for x in keys]
        W.create_revision(case["id"], to, cc, bcc, subj, body, ids, "manual")
        st.session_state.pop(f"edit_{case['id']}", None)
        with st.spinner("Preflight (reguli + analiză semantică Claude)…"):
            W.run_preflight(case["id"], ai)
        st.rerun()


def _case_row_data(c):
    cust = registry.customer(c["customer_id"] or c["claimed_customer_id"])
    msgs = store.case_messages(c["id"])
    last = msgs[-1] if msgs else None
    tags = ""
    if c["process"]:
        tags += O.tag(config.PROCESSES.get(c["process"], c["process"]))
    if c["verification_status"] == "UNVERIFIED":
        tags += O.tag("⛔ neverificat", "warn")
    if c["status"] == "Livrat":
        tags += O.tag("livrat", "ok")
    return cust["display_name"], tags, (last["body"] if last else ""), (last["ts"] if last else c["created_ts"]), sum(len(m["attachment_ids"]) for m in msgs)


def _left(cases, folder):
    """Lista de cazuri (Inbox = nerezolvate, Archive = rezolvate). Întoarce id-ul cazului selectat."""
    title = "Inbox" if folder == "inbox" else "Archive"
    seen = st.session_state.setdefault("e_seen", set())
    with st.container(key="pane_list"):
        O.list_head(title, f"{len(cases)} cazuri", ("Focused", "Other") if folder == "inbox" else ())
        with st.expander("Filter"):
            procs = ["Toate"] + list(config.PROCESSES.values())
            f = st.selectbox("Proces", procs)
            stat = st.selectbox("Stare", ["Toate", "Nou", "În analiză", "Livrat", "Rezolvat"])
        shown = [c for c in cases if (f == "Toate" or config.PROCESSES.get(c["process"] or "") == f) and (stat == "Toate" or c["status"] == stat)]
        if not shown:
            O.empty("Niciun caz. Trimite un mesaj din contul de client." if folder == "inbox" else "Arhiva este goală.", "📭")
            return None
        ids = [c["id"] for c in shown]
        cur = st.session_state.get("sel_case")
        if cur not in ids:
            cur = ids[0]
        st.session_state["sel_case"] = cur
        for c in shown:
            who, tags, preview, ts, natt = _case_row_data(c)
            if O.message_row(c["id"], who, c["subject"], preview, ts, selected=(c["id"] == cur),
                             unread=(c["status"] == "Nou" and c["id"] not in seen), attachments=natt, tags=tags):
                st.session_state["sel_case"] = c["id"]
                seen.add(c["id"])
                st.rerun()
        seen.add(cur)
    return st.session_state["sel_case"]


def _center(case_id, ai):
    case = store.get_case(case_id)
    cust = registry.customer(case["customer_id"] or case["claimed_customer_id"])
    ver = case["verification_status"]
    vlabel = {"VERIFIED": "VERIFICAT", "CONFIRMED_MANUAL": "CONFIRMAT MANUAL", "UNVERIFIED": "NEVERIFICAT"}[ver]
    st.markdown(f'<div class="ol-subject">{html.escape(case["subject"])}</div>', unsafe_allow_html=True)
    st.markdown(f"{U.pill(vlabel, 'PASS' if ver != 'UNVERIFIED' else 'BLOCK')} **{cust['display_name']}** ({cust['client_id']}, {cust['tip_client']}) · "
                f"caz **{case['id']}** · expeditor `{case['sender_addr']}` · stare: **{case['status']}**", unsafe_allow_html=True)

    if ver == "UNVERIFIED":
        st.warning("Adresa expeditorului nu este verificată pentru acest client. Mesajul NU se unește automat cu dosarul. "
                   "Nu se poate expedia niciun răspuns până la confirmarea identității.")
        if st.button("🔐 Confirm identitatea pe canal autorizat (simulat)"):
            store.confirm_identity(case_id)
            st.rerun()
    else:
        others = [o for o in store.list_cases() if o["id"] != case_id and o["customer_id"] == case["customer_id"] and o["status"] != "Rezolvat"]
        for o in others:
            if st.button(f"🔗 Propune asocierea: unește cu {o['id']} ({o['subject']})", key=f"merge_{o['id']}"):
                store.merge_cases(case_id, o["id"])
                st.session_state["sel_case"] = o["id"]
                st.rerun()

    for m in store.case_messages(case_id):
        U.mail_card(m, expanded=(m["direction"] == "in"), prefix=f"c{case_id}")

    st.markdown("---")
    st.markdown("#### Răspuns")
    d = store.latest_draft(case_id)
    if st.session_state.get(f"edit_{case_id}"):
        _editor(case, cust, st.session_state[f"edit_{case_id}"], f"seed{st.session_state[f'editn_{case_id}']}", ai)
        if st.button("Renunță la editare"):
            st.session_state.pop(f"edit_{case_id}")
            st.rerun()
    else:
        if not d or st.session_state.get(f"prop_{case_id}"):
            if not d and not st.session_state.get(f"prop_{case_id}"):
                if st.button("✨ Propune răspuns (Claude)", type="primary"):
                    with st.spinner("Claude analizează cererea și redactează…"):
                        st.session_state[f"prop_{case_id}"] = W.propose_draft(case_id, ai)
                    st.rerun()
                if st.button("✍️ Redactează manual de la zero"):
                    st.session_state[f"edit_{case_id}"] = {"to": W.default_recipient(case, cust) if ver != "UNVERIFIED" else cust["verified_addresses"][0],
                                                           "subject": "Re: " + case["subject"], "body": "", "att_keys": []}
                    st.session_state[f"editn_{case_id}"] = st.session_state.get(f"editn_{case_id}", 0) + 1
                    st.rerun()
            p = st.session_state.get(f"prop_{case_id}")
            if p:
                st.info("Propunere" + (" generată de Claude" if p["ai_used"] else " (șablon determinist)") + " — acceptarea nu înseamnă aprobare de expediere.")
                if p["note"]:
                    st.warning(p["note"])
                st.markdown(f"**To:** {p['to']}  \n**Subject:** {p['subject']}")
                st.text(p["body"])
                for kx in p["attachment_keys"]:
                    st.caption("📎 " + docs.catalog_label(kx))
                a, b, c3 = st.columns(3)
                if a.button("✅ Accept draftul", type="primary"):
                    W.accept_ai_draft(case_id, p)
                    st.session_state.pop(f"prop_{case_id}")
                    with st.spinner("Preflight obligatoriu…"):
                        W.run_preflight(case_id, ai)
                    st.rerun()
                if b.button("✍️ Redactează manual"):
                    st.session_state[f"edit_{case_id}"] = {"to": p["to"], "subject": p["subject"], "body": p["body"], "att_keys": p["attachment_keys"]}
                    st.session_state[f"editn_{case_id}"] = st.session_state.get(f"editn_{case_id}", 0) + 1
                    st.session_state.pop(f"prop_{case_id}")
                    st.rerun()
                if c3.button("🗑️ Respinge"):
                    st.session_state.pop(f"prop_{case_id}")
                    st.rerun()
        if d:
            atts = store.attachments(d["attachment_ids"])
            st.markdown(f"**Revizia {d['revision']}** · origine: **{d['origin']}**{' · 🌪️ chaos' if d['chaos'] else ''}")
            st.markdown(f"**To:** {d['to_addr']}  \n**CC:** {d['cc'] or '—'}  \n**BCC:** {d['bcc'] or '—'}  \n**Subject:** {d['subject']}")
            st.text(d["body"])
            for a in atts:
                st.caption(f"📎 {a['filename']} · {a['id']} · #{a['hash'][:8]}")
            c1, c2 = st.columns(2)
            if c1.button("✍️ Editează (revizie nouă)"):
                st.session_state[f"edit_{case_id}"] = {"to": d["to_addr"], "cc": d["cc"], "bcc": d["bcc"], "subject": d["subject"], "body": d["body"],
                                                       "att_keys": [a["catalog_key"] for a in atts if a["catalog_key"]]}
                st.session_state[f"editn_{case_id}"] = st.session_state.get(f"editn_{case_id}", 0) + 1
                st.rerun()
            if c2.button("✨ Propune alt draft (Claude)"):
                with st.spinner("Claude redactează…"):
                    st.session_state[f"prop_{case_id}"] = W.propose_draft(case_id, ai)
                st.rerun()
            _send_box(case_id, d, ai)
        _db_update_box(case_id)
        _chaos(case_id, d)


def _send_box(case_id, d, ai):
    st.markdown("---")
    res = store.get_result(case_id, d["revision"])
    valid = res and res["draft_hash"] == store.draft_hash(d)
    c1, c2 = st.columns(2)
    if c1.button("🛡️ Rulează Preflight", type="primary"):
        with st.spinner("Preflight: reguli deterministe + analiză semantică Claude…"):
            W.run_preflight(case_id, ai)
        st.rerun()
    ok = bool(valid and W.effective_status(case_id, res["issues"]) == "PASS" and res["ai_ok"])
    if c2.button("📨 Aprobă și trimite (simulat)", disabled=not ok):
        r = W.try_send(case_id)
        (st.success if r["sent"] else st.error)(r["reason"])
        st.rerun() if r["sent"] else None
    if not valid:
        st.caption("Rezultatul Preflight lipsește sau a expirat (orice modificare de text, destinatar sau atașament îl invalidează). Send reverifică starea curentă.")
    case = store.get_case(case_id)
    if case["status"] == "Livrat":
        st.success("Mesajul a fost livrat în inboxul clientului (simulat).")
        if case["process"] != "UPDATE_DATA" and st.button("✅ Marchează cazul rezolvat"):
            W.resolve_case(case_id)
            st.rerun()


def _db_update_box(case_id):
    case = store.get_case(case_id)
    if case["process"] != "UPDATE_DATA":
        return
    st.markdown("---")
    st.markdown("#### 🗄️ Actualizare bază de date")
    p = W.db_update_preview(case_id)
    if p["done"]:
        st.success(f"Baza de date a fost actualizată ({p['field']}): „{p['old']}” → „{p['new']}”. Tichet finalizat.")
        return
    if p["field"]:
        st.markdown(f"**Câmp:** {p['field']}  \n**Valoare actuală:** {p['old'] or '—'}  \n**Valoare nouă (din formularul semnat):** {p['new'] or '—'}")
        if p["field"] == "adresa":
            st.caption("Codul poștal nu rezultă din formular și va rămâne necompletat până la verificare.")
    for b in p["blockers"]:
        st.warning(b)
    if case["status"] != "Livrat":
        st.caption("Actualizarea se aplică după ce răspunsul către client a fost livrat.")
    sure = st.checkbox("Confirm că am verificat formularul semnat și documentul justificativ", key=f"dbconf_{case_id}")
    if st.button("💾 Actualizează baza de date și finalizează tichetul", type="primary", key=f"dbapply_{case_id}",
                 disabled=not (p["applicable"] and sure and case["status"] == "Livrat")):
        r = W.apply_db_update(case_id)
        if r["ok"]:
            st.rerun()
        else:
            st.error(r["error"])
    st.caption("Demo: actualizarea se scrie într-un strat local peste registrul sintetic (reversibil prin „Resetează datele demo”); nu se modifică Core Banking.")


def _chaos(case_id, d):
    with st.expander("🌪️ Chaos Mode (tester) — alterează draftul; rezultatul anterior expiră, validatoarele recitesc datele"):
        st.caption("Evenimentele devin „chaos” și sunt excluse implicit din KPI operaționali.")
        if not d:
            st.info("Creați mai întâi un draft.")
            return
        cols = st.columns(3)
        acts = [("Adaugă CC neautorizat", W.chaos_add_cc), ("Înlocuiește PDF cu extras al altui client", W.chaos_swap_statement_other_client),
                ("Schimbă perioada extrasului", W.chaos_change_period), ("Elimină formularul B", lambda c: W.chaos_remove_form(c, "FORMULAR_B")),
                ("Formular A versiune veche", W.chaos_outdated_form), ("Modifică PDF-ul atașat (hash)", W.chaos_tamper_pdf)]
        for i, (lbl, fn) in enumerate(acts):
            if cols[i % 3].button(lbl, key=f"chaos_{i}_{case_id}"):
                fn(case_id)
                st.rerun()
        st.caption("Pentru „modifică liber textul”: folosiți „Editează (revizie nouă)”.")


def _right(case_id, ai):
    case = store.get_case(case_id)
    cust = registry.customer(case["customer_id"] or case["claimed_customer_id"])
    d = store.latest_draft(case_id)
    st.markdown("### 🔮 Foresight")
    res = store.get_result(case_id, d["revision"]) if d else None
    valid = bool(res and res["draft_hash"] == store.draft_hash(d))
    if valid:
        eff = W.effective_status(case_id, res["issues"])
        n_dis = sum(1 for i in res["issues"] if i["severity"] == "REVIEW" and store.fid(i) in store.dismissed_ids(case_id))
        U.verdict(eff, f"Revizia {res['revision']} · semantic AI: {'activ' if res['ai_ok'] else 'INDISPONIBIL'}"
                       + (f" · {n_dis} constatare(i) respinsă(e) de angajat" if n_dis else ""))
        dis = store.dismissed_ids(case_id)
        for n, i in enumerate(sorted(res["issues"], key=lambda x: {"BLOCK": 0, "REVIEW": 1, "INFO": 2}[x["severity"]])):
            U.issue_card(i)
            if i["severity"] != "REVIEW":
                continue
            k = f"{store.fid(i)}_{n}"
            if store.fid(i) in dis:
                st.caption("🚫 Respinsă de angajat (nu mai blochează trimiterea)")
                if st.button("↩️ Anulează respingerea", key=f"rs_{k}"):
                    store.restore(case_id, i)
                    st.rerun()
            else:
                b1, b2 = st.columns(2)
                if b1.button("✅ Aplică în draft", key=f"ap_{k}", help="Claude reformulează draftul conform sugestiei; se creează o revizie nouă și se rulează Preflight."):
                    with st.spinner("Se aplică sugestia și se reverifică…"):
                        r = W.apply_suggestion(case_id, i, ai)
                        if r["ok"]:
                            W.run_preflight(case_id, ai)
                    if r["ok"]:
                        st.rerun()
                    else:
                        st.error(r["error"])
                if b2.button("🚫 Respinge", key=f"dm_{k}", help="Consideri constatarea nejustificată; draftul rămâne neschimbat."):
                    W.dismiss_issue(case_id, i)
                    st.rerun()
        if not res["issues"]:
            st.success("Toate controalele obligatorii au trecut.")
    else:
        U.verdict(None, "Rulați Preflight pentru revizia curentă." if d else "Nu există draft.")

    an = W.analyze_case(case_id, ai)
    with st.expander("📥 Analiza solicitării clientului", expanded=True):
        st.markdown(f"**Proces:** {config.PROCESSES[an['process']]}  \n**Cont cerut:** {an['requested_account'] or '—'}  \n"
                    f"**Perioadă:** {an['period'] or '—'}  \n**Câmp de actualizat:** {an['update_field'] or '—'}")
        st.caption(("Analiză: Claude + reguli" if an["ai_used"] else f"Analiză doar cu reguli (AI indisponibil: {an['ai_error'] or 'neconfigurat'})"))
        if an["injection_suspected"]:
            st.error("Conținut cu instrucțiuni către sistem detectat - tratat ca date neîncrezute; regulile rămân active.")
        if an["questions"]:
            st.markdown("**Întrebări identificate:**\n" + "\n".join(f"- {q}" for q in an["questions"]))
        if an["inventory"]:
            st.markdown("**Inventar documente primite:**")
            for r in an["inventory"]:
                probs = "; ".join(p[1] for p in r["problems"])
                st.markdown(f"- {'⚠️' if [p for p in r['problems'] if p[0] != 'DUPLICATE'] else '✅'} `{r['filename']}` — "
                            f"{docs.KNOWN_TYPES.get(r['doc_type'], 'necunoscut')} {('· ' + probs) if probs else ''}")
        if an["requirements"]:
            st.markdown("**Completări necesare (de cerut într-un singur mesaj):**\n" + "\n".join(f"- {r['label']}" for r in an["requirements"]))
        elif case["process"] in ("OPEN_ACCOUNT", "UPDATE_DATA"):
            st.success("Inventar complet - dosarul poate trece la analiză umană.")
        if st.button("🔄 Reanalizează", key=f"rean_{case_id}"):
            W.analyze_case(case_id, ai, force=True)
            st.rerun()

    with st.expander("🗂️ Verificări dosar client (baza de date)"):
        chk = V.customer_file_checks(cust)
        for x in chk["findings"]:
            icon = "✅" if x["ok"] else ("⚠️" if x["severity"] != "INFO" else "ℹ️")
            st.markdown(f"{icon} **{x['label']}:** {x['detail']}")
        dos = set(cust["documente_list"])
        st.caption("Documente în dosar: " + (", ".join(sorted(dos)) or "—"))

    with st.expander("🧪 Client Digital Twin"):
        prof = st.selectbox("Profil sintetic", ["începător", "grăbit", "securitate"], key=f"twp_{case_id}")
        if st.button("Rulează Twin", disabled=not d, key=f"twin_{case_id}"):
            inbound = [{"de_la": m["from_addr"], "text": m["body"]} for m in store.case_messages(case_id) if m["direction"] == "in"]
            with st.spinner("Clientul virtual încearcă să execute instrucțiunile…"):
                r = ai.twin(prof, inbound, d["body"], [a["filename"] for a in store.attachments(d["attachment_ids"])])
            st.session_state[f"twin_{case_id}_{d['revision']}"] = r
        r = st.session_state.get(f"twin_{case_id}_{d['revision']}") if d else None
        if r:
            if not r["ok"]:
                st.warning(f"Twin indisponibil: {r['error']} — fluxul de bază rămâne utilizabil; nu se inventează rezultate.")
            else:
                for s in r["data"].get("steps", []):
                    st.markdown(f"{'🚧' if s.get('blocked') else '✅'} {s.get('step')}" + (f"  \n❓ {s['question']}" if s.get("question") else ""))
                st.info(r["data"].get("verdict", ""))
                if W.has_twin_blockers(r["data"]):
                    if st.button("✨ Propune reformulare (Claude)", key=f"twrw_{case_id}",
                                 help="Claude rescrie draftul ca să rezolve blocajele Twin; se creează o revizie nouă și se rulează Preflight. Nu se trimite nimic."):
                        with st.spinner("Se reformulează și se reverifică…"):
                            rr = W.apply_twin_rewrite(case_id, r["data"], ai)
                            if rr["ok"]:
                                W.run_preflight(case_id, ai)
                        if rr["ok"]:
                            st.rerun()
                        else:
                            st.error(rr["error"])
                else:
                    st.success("Twin nu a găsit blocaje: nu e nevoie de reformulare.")

    with st.expander("⏳ TimeMachine — două viitoruri posibile"):
        st.caption("Compară traseul simulat al primei revizii (fără control) cu cel al draftului curent (cu control). Doar informativ.")
        if st.button("Rulează TimeMachine", disabled=not d, key=f"tm_{case_id}"):
            tw = st.session_state.get(f"twin_{case_id}_{d['revision']}")
            blockers = []
            if tw and tw["ok"]:
                blockers = [s.get("step", "") + " — " + s.get("question", "") for s in tw["data"].get("steps", []) if s.get("blocked")]
            with st.spinner("Se simulează cele două traiectorii…"):
                r = W.run_timemachine(case_id, ai, blockers)
            if not r["ok"]:
                st.warning(f"TimeMachine indisponibil: {r['error']} — fluxul de bază rămâne utilizabil; nu se inventează rezultate.")
        saved = store.get_tm(case_id, d["revision"]) if d else None
        if saved:
            U.timemachine_view(saved["data"], saved["before_rev"], saved["revision"])
        elif d:
            st.caption("Nicio simulare pentru revizia curentă.")


def counts() -> tuple[int, int, int]:
    cases = store.list_cases()
    n_out = store.q1("SELECT COUNT(*) n FROM messages WHERE direction='out'")["n"]
    return sum(1 for c in cases if c["status"] != "Rezolvat"), n_out, sum(1 for c in cases if c["status"] == "Rezolvat")


def render(ai, folder: str = "inbox"):
    cases = store.list_cases()
    if folder == "sent":
        _render_sent()
        return
    shown = [c for c in cases if (c["status"] == "Rezolvat") == (folder == "archive")]
    left, center, right = st.columns([1.1, 2.3, 1.55], gap="small")
    with left:
        sel = _left(shown, folder)
    if not sel:
        return
    with center:
        with st.container(key="pane_read"):
            _center(sel, ai)
    with right:
        with st.container(key="pane_addin"):
            O.addin_header()
            _right(sel, ai)


def _render_sent():
    msgs = store.q("SELECT * FROM messages WHERE direction='out' ORDER BY ts DESC, rowid DESC")
    for m in msgs:
        m["attachment_ids"] = json.loads(m["attachment_ids"] or "[]")
    left, center = st.columns([1.1, 3.9], gap="small")
    with left:
        with st.container(key="pane_list"):
            O.list_head("Sent Items", f"{len(msgs)} mesaje")
            if not msgs:
                O.empty("Nimic trimis încă. Un răspuns apare aici după „Aprobă și trimite”.", "📤")
            for m in msgs:
                if O.message_row(m["id"], "To: " + U.display_name(m["to_addr"]), m["subject"], m["body"], m["ts"],
                                 selected=st.session_state.get("e_sent_sel") == m["id"], attachments=len(m["attachment_ids"])):
                    st.session_state["e_sent_sel"] = m["id"]
                    st.rerun()
    with center:
        with st.container(key="pane_read"):
            m = next((x for x in msgs if x["id"] == st.session_state.get("e_sent_sel")), None)
            if not m:
                O.empty("Selectați un element de citit", "✉️")
                return
            U.mail_card(m, prefix="sent", show_subject=True)
            if st.button("Deschide cazul în Inbox", key=f"opencase_{m['id']}"):
                st.session_state["sel_case"] = m["case_id"]
                st.session_state["folder_staff"] = "archive" if (store.get_case(m["case_id"]) or {}).get("status") == "Rezolvat" else "inbox"
                st.rerun()
