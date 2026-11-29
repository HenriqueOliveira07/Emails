import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ATTACHMENTS_BASE_PATH", "/tmp/emails_test_attachments")
os.environ.setdefault("VIP_SENDERS", '["diretoria@empresa.com.br","@cliente.com.br"]')
os.environ.setdefault("BLOCKED_SENDERS", '["@marketing.exemplo.com"]')
os.environ.setdefault("TIMEZONE", "America/Sao_Paulo")
