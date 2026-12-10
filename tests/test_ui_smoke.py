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
    for m in ("config", "store", "ai", "docs", "registry", "validators", "workflow", "ui_common", "ui_client", "ui_employee", "ui_dashboard"):
        sys.modules.pop(m, None)
    os.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    return at


def test_pages_render_without_exceptions(app):
    assert not app.exception
    for page in ("🧑‍💼 Angajat", "📊 Management", "👤 Client"):
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception, (page, [e.value for e in app.exception])


def test_client_sends_then_employee_sees_case(app):
    app.selectbox(key="c_tpl").set_value("Deschidere cont").run()
    assert "deschid" in app.text_area(key="c_body").value.lower()
    next(b for b in app.button if b.label == "Trimite (simulat)").click().run()
    assert not app.exception
    app.sidebar.radio[0].set_value("🧑‍💼 Angajat").run()
    assert not app.exception, [e.value for e in app.exception]
    body = " ".join(m.value for m in app.markdown)
    assert "CASE-0001" in body
    # fără cheie API: analiza se face doar cu reguli și procesul este recunoscut
    assert "Deschidere cont" in body


def test_employee_flow_without_api_key_never_passes(app):
    app.selectbox(key="c_tpl").set_value("Deschidere cont").run()
    next(b for b in app.button if b.label == "Trimite (simulat)").click().run()
    app.sidebar.radio[0].set_value("🧑‍💼 Angajat").run()
    next(b for b in app.button if b.label.startswith("✨ Propune răspuns")).click().run()
    assert not app.exception, [e.value for e in app.exception]
    next(b for b in app.button if b.label.startswith("✅ Accept draftul")).click().run()
    assert not app.exception, [e.value for e in app.exception]
    body = " ".join(m.value for m in app.markdown)
    assert "AI_UNAVAILABLE" in body and "verdict-REVIEW" in body   # fără AI: REVIEW explicit, nu PASS
    send = next(b for b in app.button if b.label.startswith("📨 Aprobă și trimite"))
    assert send.disabled


def test_dashboard_shows_estimated_hours_from_events(app):
    store = sys.modules["store"]
    for i in range(5):  # 5 erori remediate => 5 × 12 min = 60 min = 1.0 h
        store.log_event("CASE-0001", "issue_resolved", process="ACCOUNT_STATEMENT", issue_code="PERIOD_MISMATCH", severity="REVIEW",
                        issue_id=f"CASE-0001:E{i}:x", mode="live", ukey=f"issue_resolved|CASE-0001:E{i}:x")
    app.sidebar.radio[0].set_value("📊 Management").run()
    assert not app.exception, [e.value for e in app.exception]
    metrics = {m.label: m.value for m in app.metric}
    assert metrics["Ore economisite (estimat)"] == "1.0 h" and metrics["Minute economisite (estimat)"] == "60"
    app.number_input(key="imp_min").set_value(6.0).run()  # parametrul editabil actualizează imediat
    assert {m.label: m.value for m in app.metric}["Ore economisite (estimat)"] == "0.5 h"
