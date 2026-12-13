from unittest.mock import patch

from app.services.ai_classifier import AIClassifier


def _clf():
    with patch("app.services.ai_classifier.anthropic.Anthropic"):
        return AIClassifier()


def test_fallback_critical_keyword():
    r = _clf()._fallback_classification(
        {"subject": "URGENTE: sistema parado", "body_preview": "A produção parou"}
    )
    assert r["is_spam"] is False
    assert r["priority"] in ("CRITICO", "ALTO")
    assert r["action_required"] is True


def test_fallback_low_when_no_keywords():
    r = _clf()._fallback_classification({"subject": "Olá", "body_preview": "tudo bem?"})
    assert r["priority"] == "BAIXO"
