import base64
from datetime import datetime, timezone

import pytest

from app.services.attachment_handler import AttachmentHandler


def _att(name, data=b"conteudo"):
    return {"name": name, "contentType": "", "contentBytes": base64.b64encode(data).decode()}


EMAIL = {
    "received_at": datetime(2026, 5, 26, 8, 42, tzinfo=timezone.utc),
    "sender_email": "contato@fornecedorx.com",
    "sender_name": "Fornecedor X",
}


@pytest.mark.asyncio
async def test_saves_in_year_month_day_sender_folder(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    saved = await handler.save_attachments(EMAIL, [_att("boleto.pdf")])
    assert len(saved) == 1
    expected_dir = tmp_path / "2026" / "05" / "26" / "Fornecedor X"
    assert (expected_dir / "boleto.pdf").exists()


@pytest.mark.asyncio
async def test_duplicate_names_are_not_overwritten(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    await handler.save_attachments(EMAIL, [_att("nota.xml", b"a")])
    await handler.save_attachments(EMAIL, [_att("nota.xml", b"b")])
    files = sorted(p.name for p in (tmp_path / "2026/05/26/Fornecedor X").iterdir())
    assert len(files) == 2 and "nota.xml" in files


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["virus.exe", "fatura.pdf.exe", "macro.docm", "atalho.lnk", "app.hta", "semextensao"])
async def test_dangerous_or_unknown_extensions_are_blocked(tmp_path, name):
    handler = AttachmentHandler(base_path=str(tmp_path))
    assert await handler.save_attachments(EMAIL, [_att(name)]) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["a.pdf", "a.xlsx", "a.docx", "a.csv", "a.zip", "a.png", "a.jpg", "a.xml"])
async def test_required_types_are_saved(tmp_path, name):
    handler = AttachmentHandler(base_path=str(tmp_path))
    handler._extract_pdf_text = lambda p: ""
    handler._ocr_image = lambda p: ""
    assert len(await handler.save_attachments(EMAIL, [_att(name)])) == 1


@pytest.mark.asyncio
async def test_path_traversal_in_filename_is_neutralised(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    saved = await handler.save_attachments(EMAIL, [_att("../../../etc/passwd.txt")])
    assert len(saved) == 1
    for path in tmp_path.rglob("*.txt"):
        assert tmp_path in path.parents
