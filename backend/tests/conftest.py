import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_DB = Path(tempfile.gettempdir()) / f"emails_test_{os.getpid()}.sqlite"
_DB.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///" + str(_DB)
os.environ.setdefault("ENCRYPTION_KEY", "test-key")
os.environ.setdefault("SECRET_KEY", "test-secret")
