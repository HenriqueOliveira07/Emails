from app.services.ai_classifier import AIClassifier


def test_fallback_keywords():
    c = AIClassifier.__new__(AIClassifier)
    assert c._fallback_classification({"subject": "Sistema PARADO - falha geral", "body_preview": ""})["priority"] == "CRITICO"
    assert c._fallback_classification({"subject": "Newsletter de novembro", "body_preview": ""})["is_spam"]
    assert c._fallback_classification({"subject": "Bom dia", "body_preview": "tudo bem?"})["priority"] == "BAIXO"
