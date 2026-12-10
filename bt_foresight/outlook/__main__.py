"""Pornește serverul add-in-ului Outlook:  python -m bt_foresight.outlook  (rulat din rădăcina proiectului)."""
import os

import uvicorn

from bt_foresight.outlook.api import app

kw = {}
cert, key = os.getenv("BT_SSL_CERT"), os.getenv("BT_SSL_KEY")
if cert and key:
    kw = {"ssl_certfile": cert, "ssl_keyfile": key}
uvicorn.run(app, host=os.getenv("BT_HOST", "localhost"), port=int(os.getenv("BT_PORT", "3000")), **kw)
