"""Server pentru add-in-ul Outlook BT Foresight (Starlette + uvicorn).

  GET  /manifest.xml     manifestul add-in-ului, cu URL-ul public detectat automat (tunel / localhost)
  GET  /addin/...        fișierele add-in-ului (HTML/JS/CSS/icoane)
  POST /api/check        verificare pre-send a unui e-mail (JSON, vezi outlook_check.check_outgoing)
  POST /api/twin         Client Digital Twin pe mesajul curent (informativ, cere AI)
  POST /api/rewrite      propunere de reformulare după Twin (nu modifică mesajul; cere AI)
  POST /api/timemachine  două viitoruri: prima variantă a mesajului vs. cea curentă (informativ, cere AI)
  GET  /api/health       stare + configurare (fără secrete)
  GET  /api/demo         clienți fictivi + fișiere PDF de test pentru atașat în Outlook
  GET  /api/demo/file    descarcă un PDF sintetic din catalog

Rulare: run_outlook.bat (HTTPS local) sau run_outlook_public.bat (tunel Cloudflare).
Securitate: dacă BT_OUTLOOK_TOKEN este setat, /api/check cere antetul X-BT-Token (se introduce în panoul add-in-ului).
"""
import hmac
import json
import os
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

import ai as ai_mod
import config
import docs
import outlook_check
import outlook_sim
import registry
import store
import validators as V

ADDIN_DIR = config.ROOT / "outlook_addin"
MAX_BODY = 40 * 1024 * 1024  # atașamentele vin în base64
_ai: "ai_mod.AI | None" = None


def _get_ai() -> "ai_mod.AI | None":
    global _ai
    if _ai is None and (os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")):
        _ai = ai_mod.AI()
    return _ai


def _authorized(request: Request) -> bool:
    token = os.getenv("BT_OUTLOOK_TOKEN", "")
    return not token or hmac.compare_digest(request.headers.get("x-bt-token", ""), token)


def _public_base(request: Request) -> str:
    """URL-ul prin care Outlook ajunge la server (HTTPS obligatoriu). Tunelurile trimit X-Forwarded-*."""
    if os.getenv("BT_PUBLIC_URL"):
        return os.getenv("BT_PUBLIC_URL").rstrip("/")
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host", request.headers.get("host", "localhost:3000")).split(",")[0].strip()
    return f"{proto}://{host}"


async def manifest(request: Request) -> Response:
    xml = (ADDIN_DIR / "manifest.template.xml").read_text(encoding="utf-8").replace("{{BASE_URL}}", _public_base(request))
    return Response(xml, media_type="application/xml", headers={"Cache-Control": "no-store"})


async def health(request: Request) -> Response:
    return JSONResponse({"ok": True, "ai_configured": _get_ai() is not None, "ai_default": os.getenv("BT_OUTLOOK_AI") == "1",
                         "token_required": bool(os.getenv("BT_OUTLOOK_TOKEN")), "internal_domains": sorted(config.INTERNAL_DOMAINS),
                         "model": config.DEFAULT_MODEL})


async def _payload(request: Request):
    """Autorizare + parsare JSON comune. Întoarce (payload, None) sau (None, răspuns_de_eroare)."""
    if not _authorized(request):
        return None, JSONResponse({"error": "token invalid"}, status_code=401)
    raw = await request.body()
    if len(raw) > MAX_BODY:
        return None, JSONResponse({"error": "cerere prea mare"}, status_code=413)
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError
    except ValueError:
        return None, JSONResponse({"error": "JSON invalid"}, status_code=400)
    return payload, None


async def check(request: Request) -> Response:
    payload, err = await _payload(request)
    if err:
        return err
    payload.setdefault("use_ai", os.getenv("BT_OUTLOOK_AI") == "1")
    result = await run_in_threadpool(outlook_check.check_outgoing, payload, _get_ai() if payload["use_ai"] else None)
    result["message"] = outlook_check.summarize(result)
    outlook_sim.remember_first(payload.get("session"), payload, result)  # ancora „înainte de corecție" pentru TimeMachine
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


async def twin(request: Request) -> Response:
    payload, err = await _payload(request)
    if err:
        return err
    r = await run_in_threadpool(outlook_sim.run_twin, _get_ai(), payload, str(payload.get("profile", "")))
    return JSONResponse(r, headers={"Cache-Control": "no-store"})


async def rewrite(request: Request) -> Response:
    payload, err = await _payload(request)
    if err:
        return err
    r = await run_in_threadpool(outlook_sim.run_rewrite, _get_ai(), payload, payload.get("twin"))
    return JSONResponse(r, headers={"Cache-Control": "no-store"})


async def timemachine(request: Request) -> Response:
    payload, err = await _payload(request)
    if err:
        return err

    def work():
        current = outlook_check.check_outgoing({**payload, "use_ai": False})
        blockers = [x for x in (payload.get("twin_blockers") or []) if isinstance(x, str)]
        return outlook_sim.run_timemachine(_get_ai(), payload, current, blockers)

    return JSONResponse(await run_in_threadpool(work), headers={"Cache-Control": "no-store"})


def _clean_customers(n: int = 4) -> list[dict]:
    out = []
    for c in registry.all_customers():
        f = V.customer_file_checks(c)
        if c["tip_client"] == "Persoană fizică" and not f["escalations"] and c["accounts"]:
            out.append(c)
        if len(out) == n:
            break
    return out


def _demo_files(c: dict) -> list[dict]:
    a = c["accounts"][0]["iban"]
    keys = [f"STMT:{c['client_id']}:{a}:{docs.months_back(6)[0]}", "TPL_FORM_A:v1", "TPL_FORM_B:v1", "TPL_FORM_UPD:v1"]
    return [{"key": k, "label": docs.catalog_label(k), "url": f"/api/demo/file?key={k}"} for k in keys]


async def demo(request: Request) -> Response:
    clean = _clean_customers()
    dirty = next((c for c in registry.all_customers() if V.customer_file_checks(c)["escalations"]), None)
    rows = [{"client_id": c["client_id"], "name": c["display_name"], "addresses": c["verified_addresses"], "files": _demo_files(c)} for c in clean]
    if dirty:
        rows.append({"client_id": dirty["client_id"], "name": dirty["display_name"] + " (escaladări în dosar)",
                     "addresses": dirty["verified_addresses"], "files": []})
    return JSONResponse({"customers": rows, "bank_address": config.BANK_ADDRESS})


async def demo_file(request: Request) -> Response:
    key = request.query_params.get("key", "")
    allowed = {f["key"] for c in _clean_customers() for f in _demo_files(c)}
    if key not in allowed:
        return JSONResponse({"error": "necunoscut"}, status_code=404)
    name = key.replace(":", "_") + ".pdf"
    return Response(await run_in_threadpool(docs.render, key), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


class NoCacheStatic(StaticFiles):
    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        r.headers["Cache-Control"] = "no-cache"
        return r


def create_app() -> Starlette:
    store.init()
    return Starlette(routes=[
        Route("/manifest.xml", manifest),
        Route("/api/health", health),
        Route("/api/check", check, methods=["POST"]),
        Route("/api/twin", twin, methods=["POST"]),
        Route("/api/timemachine", timemachine, methods=["POST"]),
        Route("/api/rewrite", rewrite, methods=["POST"]),
        Route("/api/demo", demo),
        Route("/api/demo/file", demo_file),
        Mount("/addin", NoCacheStatic(directory=ADDIN_DIR), name="addin"),
    ])


app = create_app()

if __name__ == "__main__":
    import uvicorn
    kw = {}
    cert, key = os.getenv("BT_SSL_CERT"), os.getenv("BT_SSL_KEY")
    if cert and key:
        kw = {"ssl_certfile": cert, "ssl_keyfile": key}
    uvicorn.run(app, host=os.getenv("BT_HOST", "localhost"), port=int(os.getenv("BT_PORT", "3000")), **kw)
