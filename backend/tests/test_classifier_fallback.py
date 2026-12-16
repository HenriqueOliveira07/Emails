"""Classificação por palavras-chave usada quando a Claude API falha."""
import pytest

from app.services.ai_classifier import AIClassifier


@pytest.fixture
def classifier():
    return AIClassifier()


def _email(subject, body=""):
    return {"subject": subject, "body_preview": body, "sender_email": "x@empresa.com"}


@pytest.mark.parametrize(
    "subject,body,expected",
    [
        ("URGENTE: sistema parado", "", "CRITICO"),
        ("Aprovação de pagamento", "Favor aprovar até 12h", "ALTO"),
        ("Contrato para assinatura", "", "ALTO"),
        ("Retorno do fornecedor", "segue posição", "MEDIO"),
        ("Bom dia", "tudo certo por aqui", "BAIXO"),
    ],
)
def test_priority_by_keyword(classifier, subject, body, expected):
    result = classifier._fallback_classification(_email(subject, body))
    assert result["priority"] == expected
    assert result["is_spam"] is False
    assert result["action_required"] == (expected in ("CRITICO", "ALTO"))


def test_newsletter_is_spam(classifier):
    result = classifier._fallback_classification(
        _email("Newsletter semanal", "clique para descadastrar")
    )
    assert result["is_spam"] is True
    assert result["priority"] == "BAIXO"


def test_api_error_falls_back(classifier, monkeypatch):
    import anthropic
    import httpx

    def boom(**_):
        raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://x"))

    monkeypatch.setattr(classifier._client.messages, "create", boom)
    result = classifier.classify_email(_email("Falha crítica no servidor"))
    assert result["priority"] == "CRITICO"
