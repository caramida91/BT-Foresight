"""Elemente UI comune: stil BT (galben/negru/roșu/alb), insigne de status, descărcare atașamente."""
import html

import streamlit as st

from bt_foresight import config
from bt_foresight import docs
from bt_foresight import store

CSS = f"""
<style>
.block-container {{ padding-top: 1.2rem; }}
.bt-header {{ background:{config.BLACK}; color:{config.YELLOW}; padding:14px 22px; border-radius:6px;
  border-bottom:5px solid {config.YELLOW}; margin-bottom:14px; }}
.bt-header h1 {{ color:{config.YELLOW}; margin:0; font-size:1.6rem; }}
.bt-header span {{ color:{config.WHITE}; font-size:0.85rem; }}
.pill {{ display:inline-block; padding:2px 10px; border-radius:12px; font-weight:700; font-size:0.78rem; margin-right:6px; }}
.pill-BLOCK {{ background:{config.RED}; color:{config.WHITE}; }}
.pill-REVIEW {{ background:{config.YELLOW}; color:{config.BLACK}; }}
.pill-PASS {{ background:{config.BLACK}; color:{config.YELLOW}; }}
.pill-INFO {{ background:{config.WHITE}; color:{config.BLACK}; border:1px solid {config.BLACK}; }}
.pill-NONE {{ background:#DDD; color:{config.BLACK}; }}
.verdict {{ font-size:1.5rem; font-weight:800; padding:10px 16px; border-radius:6px; text-align:center; margin-bottom:8px; }}
.verdict-BLOCK {{ background:{config.RED}; color:{config.WHITE}; }}
.verdict-REVIEW {{ background:{config.YELLOW}; color:{config.BLACK}; }}
.verdict-PASS {{ background:{config.BLACK}; color:{config.YELLOW}; }}
.verdict-NONE {{ background:#EEE; color:{config.BLACK}; }}
.issue {{ border-left:6px solid {config.BLACK}; background:#FAFAFA; padding:8px 10px; margin:6px 0; border-radius:3px; font-size:0.86rem; }}
.issue-BLOCK {{ border-left-color:{config.RED}; }}
.issue-REVIEW {{ border-left-color:{config.YELLOW}; }}
.issue small {{ color:#444; }}
.mailhead {{ font-size:0.82rem; color:#333; }}
div.stButton > button[kind="primary"] {{ background:{config.YELLOW}; color:{config.BLACK}; border:2px solid {config.BLACK}; font-weight:700; }}
div.stButton > button[kind="primary"]:hover {{ background:{config.BLACK}; color:{config.YELLOW}; }}
section[data-testid="stSidebar"] {{ background:{config.BLACK}; width:15rem !important; min-width:15rem !important; max-width:15rem !important; }}
section[data-testid="stSidebar"] > div:first-child {{ width:15rem !important; }}
.block-container {{ max-width:100% !important; padding-left:1.5rem; padding-right:1.5rem; }}
section[data-testid="stSidebar"] * {{ color:{config.WHITE}; }}
section[data-testid="stSidebar"] h1, section[data-testid="stSidebar"] h2, section[data-testid="stSidebar"] h3 {{ color:{config.YELLOW}; }}
section[data-testid="stSidebar"] input, section[data-testid="stSidebar"] textarea {{ color:{config.BLACK}; }}
</style>
"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


def header(title: str, sub: str = ""):
    st.markdown(f'<div class="bt-header"><h1>{html.escape(title)}</h1><span>{html.escape(sub)}</span></div>', unsafe_allow_html=True)


def pill(label: str, kind: str | None = None) -> str:
    return f'<span class="pill pill-{kind or label}">{html.escape(label)}</span>'


def verdict(status: str | None, note: str = ""):
    s = status or "NONE"
    st.markdown(f'<div class="verdict verdict-{s}">{html.escape(status or "NEVERIFICAT")}</div>', unsafe_allow_html=True)
    if note:
        st.caption(note)


def issue_card(i: dict):
    e = html.escape
    src = "AI" if i["source"] == "ai" else "regulă"
    st.markdown(
        f'<div class="issue issue-{i["severity"]}">{pill(i["severity"])}<b>{e(i["code"])}</b> <small>({src})</small><br>'
        f'<small><b>dovadă:</b> {e(str(i["evidence"]))}<br><b>așteptat:</b> {e(str(i["expected"]))}<br>'
        f'<b>actual:</b> {e(str(i["actual"]))}<br><b>acțiune:</b> {e(str(i["suggested_action"]))}</small></div>',
        unsafe_allow_html=True)


def timemachine_view(data: dict, before_rev: int | None = None, revision: int | None = None):
    """Două viitoruri simulate alăturate (comun Angajat/Management). Simulare ilustrativă, nu predicție."""
    c1, c2 = st.columns(2)
    for col, key, title, icon in ((c1, "without_control", "Fără control (draft inițial)", "🔴"),
                                  (c2, "with_control", "Cu control (draft corectat)", "🟢")):
        t = data.get(key)
        with col:
            st.markdown(f"**{icon} {title}**" + (f" · rev. {before_rev}" if key == "without_control" and before_rev else
                                                  f" · rev. {revision}" if revision and t else ""))
            if not t:
                st.caption("Nu există încă o variantă corectată (se folosește prima revizie ca „înainte”)." if key == "with_control" else "—")
                continue
            for n, s in enumerate(t["steps"], 1):
                st.markdown(f"{n}. {s}")
            st.metric("Schimburi suplimentare (simulat)", t["extra_exchanges"])
            if t["summary"]:
                st.caption(t["summary"])
    st.caption("Simulare ilustrativă generată de Claude. Nu sunt probabilități, bani sau zile reale (nu există date istorice validate). "
               "Nu influențează PASS și nu se amestecă cu indicatorii observați.")


def attachment_buttons(att_ids: list[str], prefix: str):
    for a in store.attachments(att_ids):
        st.download_button(f"📎 {a['filename']} ({a['size'] // 1024 or 1} KB · {a['id']} · #{a['hash'][:8]})", a["data"],
                           file_name=a["filename"], mime="application/pdf", key=f"dl_{prefix}_{a['id']}")


def mail_card(m: dict, expanded: bool = False, prefix: str = "m"):
    arrow = "➡️ către bancă" if m["direction"] == "in" else "⬅️ de la bancă"
    with st.expander(f"{arrow} · {m['subject']} · {m['ts'][5:16].replace('T', ' ')}", expanded=expanded):
        st.markdown(f'<div class="mailhead"><b>From:</b> {html.escape(m["from_addr"])} &nbsp; <b>To:</b> {html.escape(m["to_addr"])}'
                    f'{" &nbsp; <b>CC:</b> " + html.escape(m["cc"]) if m["cc"] else ""} &nbsp; '
                    f'<b>ID:</b> {m["id"]} · <b>thread:</b> {m["thread_id"]}</div>', unsafe_allow_html=True)
        st.text(m["body"])
        attachment_buttons(m["attachment_ids"], f"{prefix}_{m['id']}")
