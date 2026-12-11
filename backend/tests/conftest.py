"""Configuração de testes: SQLite em arquivo temporário, sem serviços externos."""
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="emails_test_")
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_tmp}/test.db")
os.environ.setdefault("ATTACHMENTS_BASE_PATH", f"{_tmp}/Emails_Importantes")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("ANTHROPIC_API_KEY", "")
os.environ.setdefault("WHATSAPP_TO_NUMBER", "+5511999999999")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
