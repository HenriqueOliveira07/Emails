import base64
import io
import zipfile
from datetime import datetime, timezone

import pytest

from app.services.attachment_handler import AttachmentHandler


def att(name: str, data: bytes) -> dict:
    return {"name": name, "contentBytes": base64.b64encode(data).decode()}


def make_zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for n, d in files.items():
            zf.writestr(n, d)
    return buf.getvalue()


@pytest.fixture
def handler(tmp_path):
    return AttachmentHandler(base_path=str(tmp_path))


EMAIL = {
    "sender_email": "contas@fornecedor-x.com",
    "sender_name": "Fornecedor X",
    "received_at": datetime(2026, 5, 26, 11, 42, tzinfo=timezone.utc),
}


async def test_saves_in_year_month_day_sender(handler, tmp_path):
    saved = await handler.save_attachments(EMAIL, [att("nota.xml", b"<nfe/>")])
    assert len(saved) == 1
    assert (tmp_path / "2026" / "05" / "26" / "Fornecedor X" / "nota.xml").exists()


async def test_duplicate_names_are_renamed(handler):
    first = await handler.save_attachments(EMAIL, [att("boleto.pdf", b"a")])
    second = await handler.save_attachments(EMAIL, [att("boleto.pdf", b"b")])
    assert first[0]["filename"] == "boleto.pdf"
    assert second[0]["filename"] != "boleto.pdf"
    assert second[0]["filename"].endswith(".pdf")


@pytest.mark.parametrize("name", ["virus.exe", "fatura.pdf.exe", "macro.xlsm", "script.ps1", "sem_extensao"])
async def test_blocks_dangerous_or_unknown(handler, name):
    assert await handler.save_attachments(EMAIL, [att(name, b"x")]) == []


async def test_blocks_zip_with_executable(handler):
    data = make_zip({"leia.txt": "oi", "setup.exe": "MZ"})
    assert await handler.save_attachments(EMAIL, [att("docs.zip", data)]) == []


async def test_accepts_clean_zip(handler):
    data = make_zip({"planilha.csv": "a,b\n1,2"})
    saved = await handler.save_attachments(EMAIL, [att("docs.zip", data)])
    assert len(saved) == 1


async def test_path_traversal_in_filename_is_neutralised(handler, tmp_path):
    saved = await handler.save_attachments(EMAIL, [att("../../etc/passwd.csv", b"x")])
    assert len(saved) == 1
    from pathlib import Path

    saved_path = Path(saved[0]["file_path"]).resolve()
    assert saved_path.parent == (tmp_path / "2026" / "05" / "26" / "Fornecedor X").resolve()
    assert "/" not in saved[0]["filename"]
