import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("ANTHROPIC_API_KEY", "test")
os.environ.setdefault("OUTLOOK_TENANT_ID", "tenant")
os.environ.setdefault("OUTLOOK_CLIENT_ID", "client")
os.environ.setdefault("OUTLOOK_CLIENT_SECRET", "secret")
os.environ.setdefault("WHATSAPP_TO_NUMBER", "+5511999999999")
