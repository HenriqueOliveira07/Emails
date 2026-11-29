import asyncio
import base64
from datetime import datetime, timezone

from app.services.attachment_handler import AttachmentHandler, check_content_signature

PDF = b"%PDF-1.4\n%fake\n"


def _att(name, content, **kw):
    return {"name": name, "contentBytes": base64.b64encode(content).decode(), **kw}


def test_saves_in_year_month_day_sender_and_dedupes(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    email = {
        "sender_name": "Fornecedor X",
        "sender_email": "fx@forn.com",
        # 01:30 UTC do dia 27 = 22:30 do dia 26 em São Paulo
        "received_at": datetime(2026, 5, 27, 1, 30, tzinfo=timezone.utc),
    }
    saved = asyncio.run(handler.save_attachments(email, [_att("nota.pdf", PDF), _att("nota.pdf", PDF)]))
    assert len(saved) == 2
    folder = tmp_path / "2026" / "05" / "26" / "Fornecedor X"
    names = sorted(p.name for p in folder.iterdir())
    assert names[0] != names[1] and "nota.pdf" in names


def test_blocks_dangerous_disguised_and_unlisted(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    email = {"sender_email": "a@b.com", "received_at": datetime.now(timezone.utc)}
    atts = [
        _att("fatura.pdf.exe", b"MZ\x90\x00"),
        _att("fatura.pdf", b"MZ\x90\x00"),          # executável disfarçado
        _att("planilha.xlsm", b"PK\x03\x04"),        # macro
        _att("script.ps1", b"Write-Host"),
        _att("logo.png", b"\x89PNG....", isInline=True),
        _att("dados.csv", b"a,b\n1,2\n"),
        _att("nfe.xml", b"<nfe/>"),
    ]
    saved = asyncio.run(handler.save_attachments(email, atts))
    assert sorted(s["original_filename"] for s in saved) == ["dados.csv", "nfe.xml"]


def test_signature_check():
    assert check_content_signature("a.pdf", PDF)[0]
    assert not check_content_signature("a.pdf", b"PK\x03\x04")[0]
    assert not check_content_signature("a.txt", b"\x7fELF")[0]
