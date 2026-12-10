"""Aspect „Outlook" pentru aplicația Streamlit: bară de sus, panou de foldere, listă de mesaje, panou de citire, compunere.

Streamlit nu are liste clicabile cu HTML liber, așa că fiecare rând este un container cu cheie (`row_*`) care conține
un bloc HTML + un buton Streamlit transparent întins peste tot rândul (vezi CSS). Rezultatul arată și se comportă ca o
listă de mesaje Outlook, iar clicul rulează cod Python obișnuit.
"""
import html
from datetime import date, datetime

import streamlit as st

# Paleta Outlook / Fluent
BLUE, BLUE_DK, BG, LINE, TEXT, MUTED = "#0F6CBD", "#115EA3", "#F0F0F0", "#E0E0E0", "#242424", "#616161"
AVATAR_COLORS = ["#C239B3", "#0F6CBD", "#498205", "#CA5010", "#8764B8", "#038387", "#986F0B", "#E3008C", "#4F6BED", "#BF0077"]

CSS = f"""
<style>
html, body, [class*="css"], .stApp, .stApp div, .stApp p, .stApp label, .stApp input, .stApp textarea, .stApp button, .stApp li, .stApp table,
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp span:not([data-testid="stIconMaterial"]):not([class*="material"]) {{
  font-family: "Segoe UI", "Segoe UI Web (West European)", -apple-system, system-ui, Roboto, sans-serif !important; }}
.stApp {{ color:{TEXT}; }}
.stApp {{ background:{BG}; }}
header[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"], footer,
[data-testid="stSidebarCollapseButton"], [data-testid="stSidebarHeader"], [data-testid="collapsedControl"] {{ display:none !important; }}
.block-container {{ max-width:100% !important; padding:56px 10px 10px 10px !important; }}

/* ---------- bara de sus ---------- */
.ol-top {{ position:fixed; top:0; left:0; right:0; height:48px; background:{BLUE}; color:#fff; z-index:1000002;
  display:flex; align-items:center; gap:14px; padding:0 12px; }}
.ol-top .waffle {{ font-size:20px; letter-spacing:-2px; width:32px; text-align:center; opacity:.95; }}
.ol-top .brand {{ font-weight:600; font-size:16px; min-width:92px; }}
.ol-top .search {{ flex:0 1 560px; margin:0 auto 0 12px; background:#fff; color:#707070; border-radius:4px; height:32px;
  display:flex; align-items:center; padding:0 10px; font-size:14px; }}
.ol-top .search span {{ margin-right:8px; }}
.ol-top .right {{ margin-left:auto; display:flex; align-items:center; gap:16px; font-size:15px; }}
.ol-top .who {{ font-size:12px; text-align:right; line-height:1.15; opacity:.95; }}
.ol-av {{ display:inline-flex; align-items:center; justify-content:center; border-radius:50%; color:#fff; font-weight:600; flex:none; }}

/* ---------- panoul de foldere (sidebar) ---------- */
section[data-testid="stSidebar"] {{ background:#F5F5F5; border-right:1px solid {LINE}; width:17.5rem !important; min-width:17.5rem !important; max-width:17.5rem !important; }}
section[data-testid="stSidebar"] > div:first-child {{ width:17.5rem !important; padding-top:48px; }}
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {{ padding:8px 8px 8px 8px; }}
section[data-testid="stSidebar"] * {{ color:{TEXT}; }}
section[data-testid="stSidebar"] .ol-h {{ font-size:12px; font-weight:600; color:{MUTED}; text-transform:none; margin:12px 8px 4px; }}
section[data-testid="stSidebar"] label p, section[data-testid="stSidebar"] .stCaption {{ font-size:12px; color:{MUTED}; }}
.ol-folder {{ display:flex; align-items:center; gap:10px; padding:6px 10px; border-radius:4px; font-size:14px; position:relative; }}
.ol-folder.sel {{ background:#E1EDF9; font-weight:600; }}
.ol-folder.sel:before {{ content:""; position:absolute; left:0; top:6px; bottom:6px; width:3px; background:{BLUE}; border-radius:2px; }}
.ol-folder .ico {{ width:20px; text-align:center; }}
.ol-folder .cnt {{ margin-left:auto; font-size:12px; color:{MUTED}; }}
.ol-folder.sel .cnt {{ color:{BLUE}; font-weight:600; }}
[class*="row_"]:hover .ol-folder:not(.sel) {{ background:#EAEAEA; }}
.st-key-newmail button {{ background:{BLUE} !important; color:#fff !important; border:none !important; border-radius:4px; font-weight:600; width:100%; }}
.st-key-newmail button:hover {{ background:{BLUE_DK} !important; }}
.st-key-newmail button p {{ color:#fff !important; }}

/* ---------- rânduri clicabile (listă de mesaje / foldere) ---------- */
[class*="st-key-row_"] {{ position:relative; gap:0 !important; }}
[class*="st-key-row_"] [class*="st-key-btn_"] {{ position:absolute !important; inset:0 !important; margin:0 !important; width:100% !important; height:100% !important; }}
[class*="st-key-row_"] [class*="st-key-btn_"] button {{ width:100%; height:100%; opacity:0; cursor:pointer; min-height:0; padding:0; }}
[class*="st-key-row_"] [data-testid="stMarkdownContainer"] {{ width:100%; }}
/* Streamlit pune -1rem sub fiecare bloc markdown; pentru blocurile noastre HTML nu vrem suprapunere */
[data-testid="stMarkdownContainer"]:has(> div[class^="ol-"]) {{ margin-bottom:0 !important; }}
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{ gap:0.3rem; }}
[class*="st-key-row_"] [data-testid="stElementContainer"] {{ margin:0; }}

/* ---------- panouri albe ---------- */
[class*="st-key-pane_"] {{ background:#fff; border-radius:8px; box-shadow:0 0 2px rgba(0,0,0,.12), 0 1px 2px rgba(0,0,0,.14); padding:0 !important; gap:0 !important; overflow:hidden; }}
[class*="st-key-pane_"] {{ min-height:calc(100vh - 70px); }}
.st-key-pane_read, .st-key-pane_compose, .st-key-pane_db {{ padding:0 22px 16px !important; overflow:visible; }}
.st-key-pane_addin {{ padding:0 14px 14px !important; overflow:visible; }}
.ol-listhead {{ padding:12px 14px 6px; display:flex; align-items:baseline; gap:10px; }}
.ol-listhead b {{ font-size:20px; font-weight:600; }}
.ol-listhead span {{ color:{MUTED}; font-size:12px; }}
.ol-tabs {{ display:flex; gap:18px; padding:2px 14px 6px; font-size:13px; border-bottom:1px solid {LINE}; color:{MUTED}; }}
.ol-tabs b {{ color:{TEXT}; border-bottom:2px solid {BLUE}; padding-bottom:4px; font-weight:600; }}
.ol-row {{ display:flex; gap:10px; padding:9px 12px 9px 14px; border-bottom:1px solid #F0F0F0; position:relative; background:#fff; }}
.ol-row.sel {{ background:#EBF3FC; }}
.ol-row.unread:before {{ content:""; position:absolute; left:0; top:0; bottom:0; width:3px; background:{BLUE}; }}
[class*="st-key-row_"]:hover .ol-row:not(.sel) {{ background:#F5F5F5; }}
.ol-main {{ min-width:0; flex:1; }}
.ol-top2 {{ display:flex; justify-content:space-between; gap:8px; }}
.ol-from {{ font-size:14px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.unread .ol-from, .unread .ol-subj {{ font-weight:700; }}
.unread .ol-subj {{ color:{BLUE}; }}
.ol-time {{ font-size:12px; color:{MUTED}; white-space:nowrap; }}
.ol-subj {{ font-size:13px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.ol-prev {{ font-size:12px; color:{MUTED}; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.ol-tags {{ margin-top:3px; }}
.ol-tag {{ display:inline-block; font-size:11px; padding:0 6px; border-radius:3px; margin-right:4px; border:1px solid {LINE}; color:{MUTED}; background:#fafafa; }}
.ol-tag.warn {{ background:#FDF3F4; border-color:#D13438; color:#A4262C; }}
.ol-tag.ok {{ background:#F1FAF1; border-color:#107C10; color:#0E700E; }}
.ol-tag.att {{ border:none; background:none; padding:0; }}
.ol-empty {{ color:{MUTED}; text-align:center; padding:60px 16px; font-size:14px; }}
.ol-empty .big {{ font-size:44px; opacity:.5; }}

/* ---------- panoul de citire ---------- */
.ol-subject {{ font-size:20px; font-weight:600; padding:16px 0 4px; }}
.ol-sender {{ display:flex; gap:12px; align-items:flex-start; padding:8px 0 10px; }}
.ol-sender .meta {{ flex:1; font-size:12px; color:{MUTED}; line-height:1.5; }}
.ol-sender .meta b {{ font-size:14px; color:{TEXT}; }}
.ol-sender .date {{ font-size:12px; color:{MUTED}; white-space:nowrap; }}
.ol-body {{ white-space:pre-wrap; font-size:14px; line-height:1.5; padding:6px 0 12px; border-bottom:1px solid #F0F0F0; margin-bottom:8px; }}
.ol-msg-sep {{ border-top:1px solid {LINE}; margin:10px 0; }}
.ol-banner {{ background:#FFF4CE; border:1px solid #F7E1A0; border-radius:4px; padding:6px 10px; font-size:13px; margin:6px 0; }}
.ol-banner.err {{ background:#FDF3F4; border-color:#EAA1A5; }}
.ol-cmd {{ display:flex; gap:6px; align-items:center; padding:8px 0; border-bottom:1px solid {LINE}; font-size:13px; color:{MUTED}; }}
.ol-compose-h {{ font-size:16px; font-weight:600; padding:14px 0 6px; }}
.ol-field {{ display:flex; align-items:center; border-bottom:1px solid #EDEDED; padding:2px 0; font-size:14px; }}
.ol-field .lbl {{ width:64px; color:{MUTED}; }}

/* butoane / câmpuri în stil Fluent */
.stApp .stButton > button, .stApp .stDownloadButton > button {{ border-radius:4px; border:1px solid #D1D1D1; background:#fff; color:{TEXT}; font-weight:600; font-size:13px; min-height:32px; }}
.stApp .stButton > button:hover {{ background:#F5F5F5; border-color:#C7C7C7; color:{TEXT}; }}
.stApp .stButton > button[kind="primary"] {{ background:{BLUE}; border-color:{BLUE}; color:#fff; }}
.stApp .stButton > button[kind="primary"]:hover {{ background:{BLUE_DK}; border-color:{BLUE_DK}; color:#fff; }}
.stApp .stButton > button[kind="primary"] p {{ color:#fff; }}
.stDownloadButton > button {{ border-radius:4px; background:#F5F5F5 !important; font-weight:400 !important; }}
.stTextInput input, .stTextArea textarea, [data-baseweb="select"] > div {{ border-radius:4px; font-size:14px; }}
[data-testid="stExpander"] {{ border-radius:6px; border-color:{LINE}; background:#fff; }}

/* panoul add-in BT Foresight */
.st-key-pane_addin p, .st-key-pane_addin li, .st-key-pane_addin label {{ font-size:13px; }}
.st-key-pane_addin h3 {{ font-size:17px; }} .st-key-pane_addin h4 {{ font-size:15px; }}
.st-key-pane_read h4 {{ font-size:16px; margin-top:6px; }}
/* (stil panou)  (galben/negru, ca în Outlook real) */
.ol-addin-h {{ background:#FFCC00; color:#000; margin:0 -14px 10px; padding:10px 14px; display:flex; align-items:center; gap:8px; font-weight:700; font-size:15px; }}
.ol-addin-h small {{ font-weight:400; opacity:.75; }}
.st-key-pane_addin .stButton > button[kind="primary"] {{ background:#FFCC00; border:2px solid #000; color:#000; }}
.st-key-pane_addin .stButton > button[kind="primary"] p {{ color:#000; }}
.st-key-pane_addin .stButton > button[kind="primary"]:hover {{ background:#000; color:#FFCC00; }}
.st-key-pane_addin .stButton > button[kind="primary"]:hover p {{ color:#FFCC00; }}

/* fereastra de compunere: câmpuri subliniate ca în Outlook */
.st-key-pane_compose [data-baseweb="input"], .st-key-pane_compose [data-baseweb="base-input"], .st-key-pane_compose [data-baseweb="textarea"],
.st-key-pane_compose textarea, .st-key-pane_compose input {{ background:transparent !important; }}
.st-key-pane_compose [data-testid="stTextInputRootElement"], .st-key-pane_compose [data-testid="stTextAreaRootElement"] {{ background:transparent !important; border:none !important; border-bottom:1px solid #E0E0E0 !important; border-radius:0 !important; box-shadow:none !important; }}
.st-key-pane_compose [data-testid="stTextAreaRootElement"] {{ border-bottom:none !important; }}
.st-key-pane_compose [data-testid="stTextInputRootElement"]:focus-within {{ border-bottom:2px solid {BLUE} !important; }}
.st-key-pane_compose label p {{ font-size:12px; color:{MUTED}; }}

/* tabele pentru „Baza de date" */
.ol-table {{ border-collapse:collapse; width:100%; font-size:12px; }}
.ol-table th {{ position:sticky; top:0; background:#FAFAFA; text-align:left; padding:6px 8px; border-bottom:2px solid {LINE}; white-space:nowrap; }}
.ol-table td {{ padding:5px 8px; border-bottom:1px solid #F0F0F0; max-width:320px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.ol-table tr:hover td {{ background:#F5F9FD; }}
.ol-tablewrap {{ max-height:560px; overflow:auto; border:1px solid {LINE}; border-radius:6px; }}
</style>
"""


def inject():
    st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------------ elemente mici
def initials(name: str) -> str:
    parts = [p for p in (name or "?").replace("<", " ").split() if p[:1].isalpha()]
    return ("".join(p[0] for p in parts[:2]) or "?").upper()


def avatar(name: str, size: int = 32) -> str:
    color = AVATAR_COLORS[sum(map(ord, name or "?")) % len(AVATAR_COLORS)]
    return (f'<span class="ol-av" style="width:{size}px;height:{size}px;background:{color};font-size:{max(10, size // 2 - 1)}px">'
            f'{html.escape(initials(name))}</span>')


def _dt(ts: str) -> datetime:
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return datetime.now()


def short_time(ts: str) -> str:
    d = _dt(ts)
    return d.strftime("%H:%M") if d.date() == date.today() else d.strftime("%a %d.%m")


def long_time(ts: str) -> str:
    return _dt(ts).strftime("%a %d.%m.%Y %H:%M")


def topbar(account_name: str, account_addr: str):
    e = html.escape
    st.markdown(
        f'<div class="ol-top"><span class="waffle">⠿</span><span class="brand">Outlook</span>'
        f'<div class="search"><span>🔍</span>Search</div>'
        f'<div class="right"><span>💬</span><span>🔔</span><span>⚙</span><span>❔</span>'
        f'<div class="who"><b>{e(account_name)}</b><br>{e(account_addr)}</div>{avatar(account_name, 32)}</div></div>',
        unsafe_allow_html=True)


def section_title(text: str):
    st.markdown(f'<div class="ol-h">{html.escape(text)}</div>', unsafe_allow_html=True)


def clickable(key: str, inner_html: str) -> bool:
    """Rând clicabil: HTML + buton transparent peste el. Întoarce True când s-a dat clic."""
    with st.container(key=f"row_{key}"):
        st.markdown(inner_html, unsafe_allow_html=True)
        return st.button("Deschide", key=f"btn_{key}")


def folder_row(key: str, icon: str, label: str, count: int | None, selected: bool) -> bool:
    cnt = f'<span class="cnt">{count}</span>' if count else ""
    return clickable(f"f_{key}", f'<div class="ol-folder{" sel" if selected else ""}"><span class="ico">{icon}</span><span>{html.escape(label)}</span>{cnt}</div>')


def list_head(title: str, subtitle: str = "", tabs: tuple[str, ...] = ()):
    st.markdown(f'<div class="ol-listhead"><b>{html.escape(title)}</b><span>{html.escape(subtitle)}</span></div>'
                + (f'<div class="ol-tabs">{"".join(f"<b>{html.escape(t)}</b>" if i == 0 else f"<span>{html.escape(t)}</span>" for i, t in enumerate(tabs))}</div>' if tabs else ""),
                unsafe_allow_html=True)


def message_row(key: str, sender: str, subject: str, preview: str, ts: str, *, selected=False, unread=False, attachments=0, tags: str = "") -> bool:
    e = html.escape
    clip = ' <span class="ol-tag att">📎</span>' if attachments else ""
    prev = " ".join((preview or "").split())[:110]
    return clickable(
        f"m_{key}",
        f'<div class="ol-row{" sel" if selected else ""}{" unread" if unread else ""}">{avatar(sender, 36)}'
        f'<div class="ol-main"><div class="ol-top2"><span class="ol-from">{e(sender)}</span><span class="ol-time">{e(short_time(ts))}</span></div>'
        f'<div class="ol-subj">{e(subject)}{clip}</div><div class="ol-prev">{e(prev)}</div>'
        + (f'<div class="ol-tags">{tags}</div>' if tags else "") + '</div></div>')


def tag(text: str, kind: str = "") -> str:
    return f'<span class="ol-tag {kind}">{html.escape(text)}</span>'


def empty(text: str, icon: str = "✉️"):
    st.markdown(f'<div class="ol-empty"><div class="big">{icon}</div>{html.escape(text)}</div>', unsafe_allow_html=True)


def reading_header(subject: str, sender_name: str, sender_addr: str, to: str, cc: str, ts: str, show_subject: bool = True):
    e = html.escape
    st.markdown(
        (f'<div class="ol-subject">{e(subject)}</div>' if show_subject else "") +
        f'<div class="ol-sender">{avatar(sender_name, 40)}<div class="meta"><b>{e(sender_name)}</b> &lt;{e(sender_addr)}&gt;<br>'
        f'To: {e(to)}{"<br>Cc: " + e(cc) if cc else ""}</div><div class="date">{e(long_time(ts))}</div></div>',
        unsafe_allow_html=True)


def message_body(body: str):
    st.markdown(f'<div class="ol-body">{html.escape(body or "")}</div>', unsafe_allow_html=True)


def banner(text: str, kind: str = ""):
    st.markdown(f'<div class="ol-banner {kind}">{html.escape(text)}</div>', unsafe_allow_html=True)


def addin_header(title: str = "BT Foresight", sub: str = "verificare pre-send"):
    st.markdown(f'<div class="ol-addin-h">✓ {html.escape(title)} <small>{html.escape(sub)}</small></div>', unsafe_allow_html=True)


def table(rows: list[dict], columns: list[str], limit: int = 300) -> str:
    """Tabel HTML (fără pandas); celulele sunt escapate și trunchiate."""
    e = html.escape
    head = "".join(f"<th>{e(c)}</th>" for c in columns)
    body = "".join("<tr>" + "".join(f"<td title=\"{e(str(r.get(c, '')))}\">{e(str(r.get(c, '') if r.get(c) is not None else '')[:120])}</td>" for c in columns) + "</tr>"
                   for r in rows[:limit])
    more = f'<div class="ol-time" style="padding:6px">Afișate {min(len(rows), limit)} din {len(rows)}</div>' if len(rows) > limit else ""
    return f'<div class="ol-tablewrap"><table class="ol-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>{more}'
