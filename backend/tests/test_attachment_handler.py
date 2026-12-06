"""Testes da organização de pastas e nomes de anexos."""
from datetime import datetime, timezone

from app.services.attachment_handler import AttachmentHandler


def test_build_path_year_month_day_sender(tmp_path):
    h = AttachmentHandler(base_path=str(tmp_path))
    p = h._build_path({
        "received_at": datetime(2026, 5, 26, 8, 42, tzinfo=timezone.utc),
        "sender_email": "contato@fornecedor.com",
        "sender_name": "Fornecedor X",
    })
    assert p == tmp_path / "2026" / "05" / "26" / "Fornecedor X"
    assert p.is_dir()


def test_sender_name_cannot_escape_base_dir(tmp_path):
    h = AttachmentHandler(base_path=str(tmp_path))
    p = h._build_path({"sender_email": "x@y.com", "sender_name": "../../etc"})
    assert tmp_path in p.resolve().parents


def test_unique_filename_avoids_overwrite(tmp_path):
    h = AttachmentHandler(base_path=str(tmp_path))
    (tmp_path / "nota.pdf").write_bytes(b"1")
    first = h._unique_filename(tmp_path, "nota.pdf")
    assert first != "nota.pdf" and first.endswith(".pdf")
    (tmp_path / first).write_bytes(b"2")
    second = h._unique_filename(tmp_path, "nota.pdf")
    assert second not in ("nota.pdf", first)


def test_dangerous_extension_blocked(tmp_path):
    h = AttachmentHandler(base_path=str(tmp_path))
    assert h._is_extension_allowed("fatura.exe")[0] is False
    assert h._is_extension_allowed("fatura.pdf")[0] is True
