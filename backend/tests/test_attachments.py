import asyncio
import base64
from datetime import datetime, timezone

from app.services.attachment_handler import AttachmentHandler


def _att(name, data):
    return {"name": name, "contentType": "", "contentBytes": base64.b64encode(data).decode()}


def test_blocks_dangerous_unknown_and_disguised(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    email = {
        "received_at": datetime(2026, 5, 26, 8, 42, tzinfo=timezone.utc),
        "sender_email": "contato@fornecedor.com",
        "sender_name": "Fornecedor X",
    }
    atts = [
        _att("planilha.xlsx", b"PK\x03\x04dados"),
        _att("virus.exe", b"MZ..."),
        _att("macro.docm", b"PK\x03\x04"),
        _att("nota.pdf", b"MZ disfarcado"),
        _att("../../etc/passwd.csv", b"a,b\n1,2"),
    ]
    saved = asyncio.run(handler.save_attachments(email, atts))
    names = sorted(s["filename"] for s in saved)
    assert len(saved) == 2
    assert "planilha.xlsx" in names
    for s in saved:
        assert str(tmp_path / "2026" / "05" / "26" / "Fornecedor X") in s["file_path"]
