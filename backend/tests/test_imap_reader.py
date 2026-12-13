from email.message import EmailMessage

from app.services.attachment_handler import AttachmentHandler
from app.services.imap_reader import IMAPEmailReader


def _msg():
    m = EmailMessage()
    m["From"] = "Financeiro <financeiro@empresa.com>"
    m["To"] = "Henrique <user@empresa.com>, outro@empresa.com"
    m["Subject"] = "Aprovação urgente de pagamento"
    m["Date"] = "Tue, 26 May 2026 08:42:00 -0300"
    m["Message-ID"] = "<abc@empresa.com>"
    m.set_content("Fornecedor aguardando aprovação do pagamento até hoje às 12h.")
    m.add_attachment(b"%PDF-1.4 fake", maintype="application", subtype="pdf", filename="boleto.pdf")
    m.add_attachment(b"MZ", maintype="application", subtype="octet-stream", filename="virus.exe")
    return m


def test_parse_email_fields():
    reader = IMAPEmailReader(host="h", username="u", password="p")
    parsed = reader.parse_email({"uid": "42", "message": _msg()})
    assert parsed["message_id"] == "imap:42"
    assert parsed["sender_email"] == "financeiro@empresa.com"
    assert parsed["sender_name"] == "Financeiro"
    assert parsed["recipients"] == ["user@empresa.com", "outro@empresa.com"]
    assert parsed["has_attachments"] is True
    assert "aguardando aprovação" in parsed["body_preview"]
    assert parsed["received_at"].hour == 8


async def test_attachments_saved_by_date_and_sender(tmp_path):
    reader = IMAPEmailReader(host="h", username="u", password="p")
    msg = _msg()
    reader._cache["42"] = msg
    parsed = reader.parse_email({"uid": "42", "message": msg})
    atts = await reader.get_attachments("imap:42")
    assert {a["name"] for a in atts} == {"boleto.pdf", "virus.exe"}

    handler = AttachmentHandler(base_path=str(tmp_path))
    saved = await handler.save_attachments(parsed, atts)
    # .exe é bloqueado como perigoso
    assert [s["original_filename"] for s in saved] == ["boleto.pdf"]
    expected_dir = tmp_path / "2026" / "05" / "26" / "Financeiro"
    assert (expected_dir / "boleto.pdf").exists()

    # Segundo salvamento não sobrescreve: renomeia
    saved2 = await handler.save_attachments(parsed, atts)
    assert saved2[0]["filename"] != "boleto.pdf"
    assert len(list(expected_dir.iterdir())) == 2
