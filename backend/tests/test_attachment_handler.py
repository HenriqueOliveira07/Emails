"""Organização, renomeação e bloqueio de anexos."""
import asyncio
import base64
from datetime import datetime, timezone

import pytest

from app.services.attachment_handler import AttachmentHandler


@pytest.fixture
def handler(tmp_path):
    return AttachmentHandler(base_path=str(tmp_path))


EMAIL = {
    "received_at": datetime(2026, 5, 26, 8, 42, tzinfo=timezone.utc),
    "sender_email": "contato@fornecedorx.com",
    "sender_name": "Fornecedor X",
}


def _att(name, data=b"conteudo"):
    return {"name": name, "contentBytes": base64.b64encode(data).decode()}


def test_path_by_date_and_sender(handler, tmp_path):
    path = handler._build_path(EMAIL)
    assert path == tmp_path / "2026" / "05" / "26" / "Fornecedor X"
    assert path.is_dir()


def test_sender_name_sanitized(handler):
    assert "/" not in handler._sanitize_dirname("../../etc/passwd")
    assert handler._sanitize_dirname("...") == "desconhecido"


@pytest.mark.parametrize(
    "name,allowed",
    [
        ("nota.pdf", True),
        ("planilha.XLSX", True),
        ("foto.jpeg", True),
        ("nfe.xml", True),
        ("lote.zip", True),
        ("boleto.pdf.exe", False),
        ("script.ps1", False),
        ("pagina.html", False),
        ("macro.xlsm", False),
        ("atalho.lnk", False),
        ("semextensao", False),
    ],
)
def test_extension_allowlist(handler, name, allowed):
    assert handler._is_extension_allowed(name)[0] is allowed


def test_save_dedupes_and_blocks(handler, monkeypatch):
    monkeypatch.setattr(handler, "_extract_pdf_text", lambda p: "")
    atts = [_att("nota.pdf", b"1"), _att("nota.pdf", b"2"), _att("virus.exe")]
    saved = asyncio.run(handler.save_attachments(EMAIL, atts))
    names = [s["filename"] for s in saved]
    assert len(saved) == 2
    assert names[0] == "nota.pdf"
    assert names[1] != "nota.pdf" and names[1].endswith(".pdf")
    for s in saved:
        assert "/2026/05/26/Fornecedor X/" in s["file_path"]
