"""Testes unitários das regras centrais (sem dependências externas)."""
from datetime import datetime, timezone

from app.services.ai_classifier import AIClassifier
from app.services.attachment_handler import AttachmentHandler
from app.services.whatsapp_sender import WhatsAppSender


def _fallback(subject: str, body: str = "") -> dict:
    clf = AIClassifier.__new__(AIClassifier)  # não instancia cliente da API
    return clf._fallback_classification({"subject": subject, "body_preview": body})


def test_fallback_detecta_critico():
    assert _fallback("URGENTE: sistema parado", "falha na produção")["priority"] == "CRITICO"


def test_fallback_email_neutro_eh_baixo():
    r = _fallback("Olá", "tudo bem?")
    assert r["priority"] == "BAIXO"
    assert r["action_required"] is False


def test_whatsapp_formato_e_fuso_local():
    sender = WhatsAppSender.__new__(WhatsAppSender)
    msg = sender.format_message(
        {
            "sender_email": "financeiro@empresa.com",
            "subject": "Aprovação urgente de pagamento",
            "received_at": datetime(2026, 5, 26, 11, 42, tzinfo=timezone.utc),
            "has_attachments": True,
            "attachment_count": 2,
        },
        {"priority": "CRITICO", "summary": "Fornecedor aguardando aprovação."},
    )
    assert msg.startswith("[CRÍTICO]\nNovo e-mail importante recebido")
    assert "Remetente: financeiro@empresa.com" in msg
    assert "26/05/2026 08:42" in msg  # 11:42 UTC = 08:42 BRT
    assert "Anexos: 2 arquivo(s)" in msg


def test_pasta_anexos_por_data_local_e_remetente(tmp_path):
    h = AttachmentHandler(base_path=str(tmp_path))
    # 01:30 UTC do dia 27 = 22:30 do dia 26 em São Paulo
    path = h._build_path({
        "received_at": datetime(2026, 5, 27, 1, 30, tzinfo=timezone.utc),
        "sender_email": "x@fornecedor.com",
        "sender_name": "Fornecedor X",
    })
    assert path.relative_to(tmp_path).as_posix() == "2026/05/26/Fornecedor X"


def test_nome_unico_evita_sobrescrita(tmp_path):
    h = AttachmentHandler(base_path=str(tmp_path))
    (tmp_path / "nota.pdf").write_bytes(b"x")
    novo = h._unique_filename(tmp_path, "nota.pdf")
    assert novo != "nota.pdf" and novo.endswith(".pdf")


def test_sanitiza_path_traversal():
    assert "/" not in AttachmentHandler._sanitize_filename("../../etc/passwd")
