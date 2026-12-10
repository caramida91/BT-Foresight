"""Test de fum al interfeței (Streamlit AppTest): paginile se randează, clientul trimite, angajatul vede cazul."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from streamlit.testing.v1 import AppTest  # noqa: E402


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("BT_DB_PATH", str(tmp_path / "ui.db"))
    monkeypatch.setenv("BT_TODAY", "2026-12-09")
    monkeypatch.setenv("BT_SKIP_DOTENV", "1")  # testele nu folosesc credențialele reale din .env
    for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
        monkeypatch.delenv(v, raising=False)
    for m in [m for m in sys.modules if m == "bt_foresight" or m.startswith("bt_foresight.")]:
        sys.modules.pop(m, None)
    os.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    return at


def go(app, mod):
    app.session_state["mod"] = mod
    app.run()


def client_sends(app, template):
    """Client: New mail -> șablon -> Send (cum ar face utilizatorul în fereastra de compunere)."""
    next(b for b in app.button if b.key == "btn_newmail").click().run()
    app.selectbox(key="c_tpl").set_value(template).run()
    next(b for b in app.button if b.key == "c_send").click().run()


def test_pages_render_without_exceptions(app):
    assert not app.exception
    for mod in ("staff", "db", "dash", "client"):
        go(app, mod)
        assert not app.exception, (mod, [e.value for e in app.exception])


def test_client_sends_then_employee_sees_case(app):
    next(b for b in app.button if b.key == "btn_newmail").click().run()
    app.selectbox(key="c_tpl").set_value("Deschidere cont").run()
    assert "deschid" in app.text_area(key="c_body").value.lower()
    next(b for b in app.button if b.key == "c_send").click().run()
    assert not app.exception
    assert app.session_state["folder_client"] == "sent"   # după Send, mesajul apare în Sent Items
    go(app, "staff")
    assert not app.exception, [e.value for e in app.exception]
    body = " ".join(m.value for m in app.markdown)
    assert "CASE-0001" in body
    # fără cheie API: analiza se face doar cu reguli și procesul este recunoscut
    assert "Deschidere cont" in body


def test_employee_flow_without_api_key_never_passes(app):
    client_sends(app, "Deschidere cont")
    go(app, "staff")
    next(b for b in app.button if b.label.startswith("✨ Propune răspuns")).click().run()
    assert not app.exception, [e.value for e in app.exception]
    next(b for b in app.button if b.label.startswith("✅ Accept draftul")).click().run()
    assert not app.exception, [e.value for e in app.exception]
    body = " ".join(m.value for m in app.markdown)
    assert "AI_UNAVAILABLE" in body and "verdict-REVIEW" in body   # fără AI: REVIEW explicit, nu PASS
    send = next(b for b in app.button if b.label.startswith("📨 Aprobă și trimite"))
    assert send.disabled


def test_dashboard_shows_estimated_hours_from_events(app):
    store = sys.modules["bt_foresight.store"]
    for i in range(5):  # 5 erori remediate => 5 × 12 min = 60 min = 1.0 h
        store.log_event("CASE-0001", "issue_resolved", process="ACCOUNT_STATEMENT", issue_code="PERIOD_MISMATCH", severity="REVIEW",
                        issue_id=f"CASE-0001:E{i}:x", mode="live", ukey=f"issue_resolved|CASE-0001:E{i}:x")
    go(app, "dash")
    assert not app.exception, [e.value for e in app.exception]
    metrics = {m.label: m.value for m in app.metric}
    assert metrics["Ore economisite (estimat)"] == "1.0 h" and metrics["Minute economisite (estimat)"] == "60"
    app.number_input(key="imp_min").set_value(6.0).run()  # parametrul editabil actualizează imediat
    assert {m.label: m.value for m in app.metric}["Ore economisite (estimat)"] == "0.5 h"


def test_database_view_lists_what_was_sent(app):
    client_sends(app, "Deschidere cont")
    go(app, "db")
    assert not app.exception, [e.value for e in app.exception]
    html = " ".join(m.value for m in app.markdown)
    assert "CASE-0001" in html and "CL0001" in html and "Deschidere cont" in html
    assert "ol-table" in html and "extracted_text" not in html   # tabele HTML, fără conținutul binar/text al atașamentelor


def test_client_inbox_shows_bank_reply_in_outlook_list(app):
    store = sys.modules["bt_foresight.store"]
    client_sends(app, "Deschidere cont")
    case = store.get_case("CASE-0001")
    d = store.save_draft("CASE-0001", "x@y.ro", "", "", "Re: Deschidere cont curent", "Răspuns de test", [], "manual")
    store.deliver_to_client("CASE-0001", d)
    cid = case["claimed_customer_id"]
    app.session_state["client_sel"] = cid
    app.session_state["folder_client"] = "inbox"
    go(app, "client")
    html = " ".join(m.value for m in app.markdown)
    assert "Re: Deschidere cont curent" in html and "ol-row" in html and "BT Foresight (bancă)" in html


def test_every_scenario_builds_for_every_client_and_seed_creates_cases(app):
    from bt_foresight import docs, registry, scenarios, store
    for c in registry.all_customers():
        for sc in scenarios.build(c).values():
            assert sc["subject"] and sc["body"] and sc["demo"]
            for k in sc["keys"]:
                docs.catalog_meta(k)  # cheia trebuie să fie validă
    made = scenarios.seed_demo()
    assert len(made) == len(scenarios.SEED) == 12
    assert len(store.list_cases()) == 12


def test_seed_button_opens_staff_inbox_with_report(app):
    next(b for b in app.button if "scenarii demo" in b.label).click().run()
    assert not app.exception
    assert app.session_state["mod"] == "staff"
    assert any("12 cazuri" in s.value for s in app.success)
