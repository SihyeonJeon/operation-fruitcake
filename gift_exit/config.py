"""Settings. The display name lives here and nowhere else."""
import os
from pathlib import Path

PRODUCT_NAME = "Operation Fruitcake"
PLAIN_NAME = "gift-exit"  # what the plain pages have always been called

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("GIFT_EXIT_DATA", ROOT / "var"))
PORT = int(os.environ.get("PORT", "8080"))

# "a" serves the official form pages in frame_a.py, "plain" the ones in page.py.
LOOK = os.environ.get("GIFT_EXIT_LOOK", "a")

# Stores answer this name. It says what the client is.
USER_AGENT = "gift-exit/0.1"
PAGE_MAX_AGE_HOURS = 24

GATEWAY = os.environ.get("GIFT_EXIT_GATEWAY", "http://sprite.internal/v1/gateway")
PINECONE_INDEX = "gift-exit"
PINECONE_DOCUMENTS = "gift-exit-docs"
MODEL_NAME = os.environ.get("GIFT_EXIT_MODEL", "").removeprefix("models/")
LOCAL = os.environ.get("GIFT_EXIT_LOCAL", "").rstrip("/")  # a model server on this Sprite, such as http://127.0.0.1:8081

WAKE_DAYS_BEFORE = 7
WAKE_TIME_UTC = "14:00"  # 9 am in New York
SPRITE_ENV = "/.sprite/bin/sprite-env"  # a systemd unit does not get this on its PATH
MAX_AUTOMATIONS = 9  # a Sprite allows 10; one is left for the owner

# The public page takes writes from strangers, so everything they can add is capped.
MAX_GIFTS = 60
MAX_PEOPLE = 120
MAX_UPLOAD = 8 * 1024 * 1024
MAX_FORM = 20_000
MAX_FILES = 60
# Uses a day, counted in UTC. GIFT_EXIT_LIMIT_MODEL=300 in the environment changes one.
DAY_LIMITS = {kind: int(os.environ.get(f"GIFT_EXIT_LIMIT_{kind.upper()}", usual))
              for kind, usual in {"note": 40, "photo": 20, "memo": 20, "model": 200}.items()}


def name():
    return PLAIN_NAME if LOOK == "plain" else PRODUCT_NAME
