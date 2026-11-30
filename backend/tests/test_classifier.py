from unittest.mock import patch

import anthropic

from app.services.ai_classifier import AIClassifier


def _fallback(subject, body=""):
    return AIClassifier()._fallback_classification({"subject": subject, "body_preview": body})


def test_fallback_detects_critical_keywords():
    result = _fallback("URGENTE: falha na produção", "Linha parada desde 08h")
    assert result["priority"] == "CRITICO"
    assert result["is_spam"] is False


def test_fallback_low_priority_for_neutral_email():
    assert _fallback("Almoço sexta?", "Vamos?")["priority"] == "BAIXO"


def test_api_error_falls_back_to_keywords():
    clf = AIClassifier()
    err = anthropic.APIConnectionError(request=None)
    with patch.object(clf._client.messages, "create", side_effect=err):
        result = clf.classify_email({"subject": "Aprovação urgente de pagamento", "body_preview": ""})
    assert result["priority"] in ("CRITICO", "ALTO")
