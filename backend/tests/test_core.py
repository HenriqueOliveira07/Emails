"""Testes unitários da lógica central (sem rede, sem banco)."""
import base64
from datetime import datetime, timezone

import pytest

from app.services.ai_classifier import AIClassifier
from app.services.attachment_handler import AttachmentHandler
from app.services.whatsapp_sender import WhatsAppSender


def _att(name: str, data: bytes) -> dict:
    return {"name": name, "contentType": "", "contentBytes": base64.b64encode(data).decode()}


# ---------- Classificação (fallback por palavras-chave) ----------

@pytest.fixture
def classifier():
    return AIClassifier.__new__(AIClassifier)  # evita criar cliente da API


def test_fallback_critical(classifier):
    r = classifier._fallback_classification(
        {"subject": "URGENTE: parada da linha 3", "body_preview": "falha no CLP"}
    )
    assert r["priority"] == "CRITICO"
    assert r["action_required"] is True
    assert r["is_spam"] is False


def test_fallback_low_when_no_keywords(classifier):
    r = classifier._fallback_classification({"subject": "Oi", "body_preview": "tudo bem?"})
    assert r["priority"] == "BAIXO"
    assert r["action_required"] is False


def test_fallback_spam(classifier):
    r = classifier._fallback_classification(
        {"subject": "Newsletter semanal", "body_preview": "clique aqui para descadastrar"}
    )
    assert r["is_spam"] is True


# ---------- Mensagem WhatsApp ----------

def test_whatsapp_format_matches_spec():
    sender = WhatsAppSender.__new__(WhatsAppSender)
    msg = sender.format_message(
        {
            "sender_email": "financeiro@empresa.com",
            "subject": "Aprovação urgente de pagamento",
            "received_at": datetime(2026, 5, 26, 11, 42, tzinfo=timezone.utc),
            "has_attachments": True,
            "attachment_count": 2,
        },
        {"priority": "CRITICO", "summary": "Fornecedor aguardando aprovação até 12h."},
    )
    lines = msg.splitlines()
    assert lines[0] == "[CRÍTICO]"
    assert "Remetente: financeiro@empresa.com" in msg
    assert "Horário: 26/05/2026 08:42" in msg  # 11:42 UTC = 08:42 Brasília
    assert "Anexos: 2 arquivo(s)" in msg


# ---------- Anexos ----------

@pytest.mark.asyncio
async def test_attachments_organized_and_deduplicated(tmp_path):
    h = AttachmentHandler(base_path=str(tmp_path))
    email = {
        "sender_name": "Fornecedor X",
        "sender_email": "nf@fornecedorx.com",
        # 01:30 UTC de 27/05 = 22:30 de 26/05 em Brasília -> pasta do dia 26
        "received_at": datetime(2026, 5, 27, 1, 30, tzinfo=timezone.utc),
    }
    saved = await h.save_attachments(
        email, [_att("nota.pdf", b"%PDF-1.4 a"), _att("nota.pdf", b"%PDF-1.4 b")]
    )
    assert len(saved) == 2
    expected_dir = tmp_path / "2026" / "05" / "26" / "Fornecedor_X"
    names = sorted(p.name for p in expected_dir.iterdir())
    assert len(names) == 2 and "nota.pdf" in names


@pytest.mark.asyncio
async def test_attachments_block_disallowed_and_disguised(tmp_path):
    h = AttachmentHandler(base_path=str(tmp_path))
    email = {"sender_email": "x@y.com", "received_at": datetime(2026, 1, 1, 12, tzinfo=timezone.utc)}
    saved = await h.save_attachments(
        email,
        [
            _att("virus.exe", b"MZ\x90\x00"),
            _att("fatura.pdf", b"MZ\x90\x00"),   # executável disfarçado
            _att("script.unknown", b"abc"),       # fora da lista permitida
            _att("planilha.xlsx", b"PK\x03\x04"),
        ],
    )
    assert [s["original_filename"] for s in saved] == ["planilha.xlsx"]


def test_dirname_cannot_escape_base():
    assert "/" not in AttachmentHandler._sanitize_dirname("../../etc")
    assert AttachmentHandler._sanitize_dirname("..") == "desconhecido"
