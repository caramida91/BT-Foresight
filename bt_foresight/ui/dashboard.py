"""Management Dashboard (read-only): KPI din evenimente distincte; Chaos separat de Live; nu aprobă expedieri.

Fără pandas (pe unele stații politicile Application Control blochează DLL-urile): agregare în Python simplu,
grafice bară HTML/CSS în paleta BT.
"""
import html
from collections import defaultdict

import streamlit as st

from bt_foresight import config
from bt_foresight import store
from bt_foresight.ui import common as U

REWORK_MIN = 12  # ipoteză de demo: minute de rework evitat per eroare remediată (NU date BT)


def compute_kpis(ev: list[dict], cases: list[dict], minutes_per_error: float = REWORK_MIN) -> dict:
    """KPI din evenimente distincte; rescanările aceleiași revizii nu cresc contoarele."""
    def of(t):
        return [e for e in ev if e["event_type"] == t]
    checked = {(e["case_id"], e["revision"]) for e in of("validation_completed")}
    critical = {(e["case_id"], e["revision"]) for e in of("critical_block")}
    remediated = {e["issue_id"] for e in of("issue_resolved")}
    resolved = of("case_resolved")
    ftr = sum(1 for e in resolved if e["outcome"] == "first_time_right")
    return {"checked": len(checked), "remediated": len(remediated), "critical": len(critical),
            "saved_min": len(remediated) * minutes_per_error, "ftr": (ftr / len(resolved)) if resolved else None,
            "resolved": len(resolved), "delivered": sum(1 for c in cases if c["status"] == "Livrat"),
            "open": sum(1 for c in cases if c["status"] not in ("Rezolvat", "Livrat"))}


def compute_impact(ev: list[dict], minutes_per_error: float, hourly_cost: float) -> dict:
    """Impact ESTIMAT până acum: erori distincte remediate înainte de expediere × minute ipotetice de rework evitat.

    Nu este timp măsurat: minutele/eroare sunt o ipoteză editabilă. Valoarea în lei este capacitate eliberată, nu economie contabilă.
    """
    resolved = {}
    for e in ev:
        if e["event_type"] == "issue_resolved":
            resolved.setdefault(e["issue_id"], e)
    per_min = max(minutes_per_error, 0)
    hours = len(resolved) * per_min / 60
    by_day, by_proc, by_type = defaultdict(int), defaultdict(int), defaultdict(int)
    for e in resolved.values():
        by_day[e["ts"][:10]] += 1
        by_proc[e["process"]] += 1
        by_type[e["issue_code"]] += 1
    cum, series = 0.0, {}
    for d in sorted(by_day):
        cum += by_day[d] * per_min / 60
        series[d] = round(cum, 2)
    return {"errors": len(resolved), "minutes": len(resolved) * per_min, "hours": hours, "value": hours * max(hourly_cost, 0),
            "series": series, "by_process": {k: v * per_min / 60 for k, v in by_proc.items()},
            "by_type": {k: v * per_min / 60 for k, v in by_type.items()}}


def filter_events(ev: list[dict], mode: str, proc_code: str | None, sev: str) -> list[dict]:
    out = ev
    if mode != "Toate":
        out = [e for e in out if e["mode"] == mode.lower()]
    if proc_code:
        out = [e for e in out if e["process"] == proc_code]
    if sev != "Toate":
        out = [e for e in out if e["severity"] in (sev, None)]
    return out


def distinct_by(ev: list[dict], etype: str, key: str, group: str) -> dict:
    g = defaultdict(set)
    for e in ev:
        if e["event_type"] == etype:
            g[e[group]].add(e[key])
    return {k: len(v) for k, v in g.items()}


def bars(data: dict, color: str = config.YELLOW):
    if not data:
        st.caption("Nicio dată în filtrul curent.")
        return
    mx = max(data.values()) or 1
    rows = "".join(
        f'<div style="display:flex;align-items:center;margin:4px 0;font-size:0.82rem">'
        f'<div style="width:42%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="{html.escape(str(k))}">{html.escape(str(k))}</div>'
        f'<div style="flex:1;background:#EEE;border-radius:3px"><div style="width:{max(v / mx * 100, 3):.0f}%;background:{color};'
        f'border:1px solid {config.BLACK};height:16px;border-radius:3px"></div></div><div style="width:34px;text-align:right"><b>{v}</b></div></div>'
        for k, v in sorted(data.items(), key=lambda kv: -kv[1]))
    st.markdown(rows, unsafe_allow_html=True)


def _timemachine_section(cases: list[dict]):
    tms = store.all_tm()
    st.markdown("---")
    st.markdown("### ⏳ TimeMachine · indicatori de SIMULARE")
    st.caption("Separat de rezultatele observate: scenarii simulate de Claude, fără probabilități, bani sau zile reale. Nu intră în KPI operaționali.")
    if not tms:
        st.info("Nicio simulare rulată încă. Se pornește din Angajat → panoul Foresight → ⏳ TimeMachine.")
        return
    with_ctrl = [t for t in tms if t["data"].get("with_control")]
    sum_wo = sum(t["data"]["without_control"]["extra_exchanges"] for t in tms if t["data"].get("without_control"))
    sum_w = sum(t["data"]["with_control"]["extra_exchanges"] for t in with_ctrl)
    sum_wo_cmp = sum(t["data"]["without_control"]["extra_exchanges"] for t in with_ctrl if t["data"].get("without_control"))
    m = st.columns(4)
    m[0].metric("Cazuri simulate", len(tms))
    m[1].metric("Schimburi suplimentare fără control (simulat)", sum_wo)
    m[2].metric("Schimburi suplimentare cu control (simulat)", sum_w)
    m[3].metric("Schimburi evitate (simulat)", max(0, sum_wo_cmp - sum_w), help="Doar pentru cazurile care au și variantă corectată.")
    st.dataframe([{"Caz": t["case_id"], "Revizii (înainte → după)": f"{t['before_rev']} → {t['revision']}",
                   "Fără control": t["data"]["without_control"]["extra_exchanges"] if t["data"].get("without_control") else "—",
                   "Cu control": t["data"]["with_control"]["extra_exchanges"] if t["data"].get("with_control") else "—",
                   "Incident critic": "da" if t["data"].get("critical") else "nu"} for t in tms],
                 hide_index=True, use_container_width=True)
    pick = st.selectbox("Detalii traseu", [t["case_id"] for t in tms], key="tm_pick")
    sel = next(t for t in tms if t["case_id"] == pick)
    U.timemachine_view(sel["data"], sel["before_rev"], sel["revision"])


def render():
    U.header("Management · Operational Intelligence", "Agregat și read-only — fără corpul e-mailurilor sau documente personale")
    all_ev, cases = store.events(), store.list_cases()
    f1, f2, f3 = st.columns(3)
    mode = f1.radio("Mod", ["Live", "Chaos", "Toate"], horizontal=True)
    proc = f2.selectbox("Proces", ["Toate"] + [v for k, v in config.PROCESSES.items() if k != "OTHER"])
    sev = f3.selectbox("Severitate", ["Toate", "BLOCK", "REVIEW"])
    if not all_ev:
        st.info("Nu există evenimente încă. Contoarele pornesc de la zero și se alimentează din fluxul Client → Angajat → Preflight.")
    proc_code = next((k for k, v in config.PROCESSES.items() if v == proc), None)
    ev = filter_events(all_ev, mode, proc_code, sev)
    visible_cases = {e["case_id"] for e in ev}
    minutes = float(st.session_state.get("imp_min", REWORK_MIN))
    k = compute_kpis(ev, [c for c in cases if mode == "Toate" or c["id"] in visible_cases or (mode == "Live" and c["id"] not in
                                                                                             {e["case_id"] for e in all_ev if e["mode"] == "chaos"})], minutes)
    c = st.columns(6)
    c[0].metric("Drafturi verificate", k["checked"])
    c[1].metric("Erori remediate", k["remediated"])
    c[2].metric("Blocări critice", k["critical"])
    c[3].metric("Timp economisit (estimat)", f"{k['saved_min'] / 60:.1f} h",
                help=f"Ipoteză de demo: {minutes:g} min per eroare remediată (editabilă în secțiunea Impact estimat); nu este timp real BT.")
    c[4].metric("First Time Right", "N/A" if k["ftr"] is None else f"{k['ftr']:.0%}",
                help="Cazuri rezolvate fără rework evitabil / cazuri rezolvate. N/A dacă nu există cazuri închise.")
    c[5].metric("Rezolvate / livrate / în lucru", f"{k['resolved']} / {k['delivered']} / {k['open']}",
                help="Livrat = răspuns trimis clientului, dar cazul nu este încă închis (confirmare client sau închidere de către angajat).")
    _timemachine_section(cases)
    upd = store.db_updates()
    if upd:
        st.markdown(f"**🗄️ Actualizări de bază de date efectuate: {len(upd)}** (cazurile aferente sunt finalizate)")
        st.dataframe([{"Caz": u["case_id"], "Client": u["client_id"], "Câmp": u["field"], "Data": u["ts"][:16].replace("T", " ")} for u in upd],
                     hide_index=True, use_container_width=True)
    st.caption(f"Mod activ: **{mode}**. Chaos este filtrat separat și exclus implicit din KPI operaționali. "
               "Estimările sunt ipoteze de demo, nu economii sau incidente reale BT.")

    g1, g2 = st.columns(2)
    with g1:
        st.markdown("#### Erori detectate pe tip")
        bars(distinct_by(ev, "issue_detected", "issue_id", "issue_code"))
    with g2:
        st.markdown("#### Comparație pe procese")
        names = lambda d: {config.PROCESSES.get(k2, k2): v for k2, v in d.items()}  # noqa: E731
        st.markdown("**Detectate**")
        bars(names(distinct_by(ev, "issue_detected", "issue_id", "process")), config.YELLOW)
        st.markdown("**Remediate înainte de trimitere**")
        bars(names(distinct_by(ev, "issue_resolved", "issue_id", "process")), config.BLACK)
        st.markdown("**Blocări critice (revizii)**")
        crit = defaultdict(set)
        for e in ev:
            if e["event_type"] == "critical_block":
                crit[e["process"]].add((e["case_id"], e["revision"]))
        bars(names({p: len(v) for p, v in crit.items()}), config.RED)

    st.markdown("---")
    st.markdown("### ⏱️ Impact estimat până acum")
    i1, i2 = st.columns(2)
    minutes = i1.number_input("Minute de rework evitat per eroare remediată (ipoteză)", min_value=0.0, value=float(REWORK_MIN), step=1.0, key="imp_min",
                              help="Implicit 12 min = ipoteza din blueprint (§06C/§10). NU este măsurată; înlocuiți-o cu date istorice validate.")
    rate = i2.number_input("Cost orar ipotetic (lei/oră)", min_value=0.0, value=60.0, step=5.0, key="imp_rate",
                           help="Implicit 60 lei/oră = ipoteza din blueprint. Nu este cost contabil real.")
    imp = compute_impact(ev, minutes, rate)
    m = st.columns(4)
    m[0].metric("Erori remediate (distincte)", imp["errors"])
    m[1].metric("Minute economisite (estimat)", f"{imp['minutes']:.0f}")
    m[2].metric("Ore economisite (estimat)", f"{imp['hours']:.1f} h")
    m[3].metric("Valoare capacitate eliberată", f"{imp['value']:,.0f} lei")
    if imp["errors"] == 0:
        st.info("Nicio eroare remediată încă în filtrul curent: impactul este 0. Impactul apare doar după ce o problemă detectată dispare la revalidare, înainte de trimitere.")
    else:
        st.caption(f"Calcul: {imp['errors']} erori × {minutes:g} min = {imp['minutes']:.0f} min = {imp['hours']:.2f} h; × {rate:g} lei/h = {imp['value']:,.0f} lei. "
                   "Doar erori detectate și apoi confirmate ca remediate prin revalidare; rescanările și blocările nu se numără de două ori.")
        h1, h2 = st.columns(2)
        with h1:
            st.markdown("**Ore economisite cumulat, pe zile**")
            bars(imp["series"], config.YELLOW)
        with h2:
            st.markdown("**Ore economisite pe proces**")
            bars({config.PROCESSES.get(k, k): round(v, 2) for k, v in imp["by_process"].items()}, config.BLACK)
        st.markdown("**Ore economisite pe tip de eroare**")
        bars({k: round(v, 2) for k, v in imp["by_type"].items()}, config.YELLOW)
    st.warning("⚠️ Estimare, nu rezultat validat în bancă: minutele/eroare și costul orar sunt ipoteze de demo. "
               "Blocările critice (extras greșit etc.) previn un incident de divulgare, dar nu li se atribuie timp sau bani. Chaos este exclus când filtrul este „Live”.")

    with st.expander("Jurnal de evenimente (audit)"):
        if not all_ev:
            st.caption("Gol.")
        for e in reversed(all_ev[-60:]):
            st.text(f"{e['ts']} | {e['mode']:5} | {e['case_id']} r{e['revision']} | {e['event_type']} {e['issue_code'] or ''} {e['outcome'] or ''}")
