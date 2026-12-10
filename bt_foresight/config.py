"""Configurare globală BT Foresight (MVP demo, date exclusiv sintetice)."""
import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # rădăcina proiectului (data/, .env, outlook_addin/)


def _load_dotenv(path: Path) -> None:
    """Încarcă .env (CHEIE=valoare) în os.environ. Valorile goale și variabilele deja setate nu sunt suprascrise."""
    if os.getenv("BT_SKIP_DOTENV") or not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if v and k not in os.environ:
            os.environ[k] = v


_load_dotenv(ROOT / ".env")
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = Path(os.getenv("BT_DB_PATH", DATA_DIR / "foresight.db"))
CSV_PATH = DATA_DIR / "clienti_banca_fictivi.csv"

# Data "de azi" a demo-ului; poate fi suprascrisă pentru teste (ex. BT_TODAY=2026-12-09)
TODAY = date.fromisoformat(os.getenv("BT_TODAY", date.today().isoformat()))

# Model Claude folosit pentru verificările semantice (modificabil din interfață)
DEFAULT_MODEL = os.getenv("BT_MODEL", "claude-opus-5-5")

BANK_ADDRESS = "contact@bt-fictiv.ro"
BANK_NAME = "BT Foresight (demo)"
# Domenii considerate interne (colegi): permise în CC/BCC de add-in-ul Outlook, fără a fi adrese verificate ale clientului
INTERNAL_DOMAINS = {d.strip().lower() for d in os.getenv("BT_INTERNAL_DOMAINS", BANK_ADDRESS.rsplit("@", 1)[-1]).split(",") if d.strip()}

# Paleta de culori furnizată
YELLOW = "#FFCC00"
BLACK = "#000000"
RED = "#ED1C24"
WHITE = "#FFFFFF"

PROCESSES = {
    "OPEN_ACCOUNT": "Deschidere cont",
    "ACCOUNT_STATEMENT": "Extrase de cont",
    "UPDATE_DATA": "Actualizare date",
    "OTHER": "Altă solicitare",
}
FORM_VERSION = "v1"
