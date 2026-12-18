from app.utils.sanitizer import html_to_text, is_spam_sender, sanitize_email_address, truncate
from app.utils.file_utils import human_readable_size


def test_html_to_text():
    assert html_to_text("<p>Olá <b>mundo</b></p>") == "Olá mundo"
    assert html_to_text("") == ""


def test_sanitize_email_address():
    assert sanitize_email_address("  Financeiro@Empresa.com ") == "financeiro@empresa.com"
    assert sanitize_email_address("invalido") is None


def test_is_spam_sender_default_and_custom():
    assert is_spam_sender("noreply@loja.com")
    assert not is_spam_sender("diretoria@empresa.com")
    assert is_spam_sender("promo@ofertas.com", ["ofertas.com"])


def test_truncate():
    assert truncate("abc", 10) == "abc"
    assert truncate("a" * 20, 10) == "aaaaaaa..."


def test_human_readable_size():
    assert human_readable_size(512) == "512.0 B"
    assert human_readable_size(2048) == "2.0 KB"
