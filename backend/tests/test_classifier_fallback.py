from app.services.ai_classifier import AIClassifier


def classify(subject: str, body: str = "") -> dict:
    return AIClassifier()._fallback_classification({"subject": subject, "body_preview": body})


def test_critical_keyword():
    r = classify("URGENTE: sistema parado na produção")
    assert r["priority"] == "CRITICO"
    assert r["action_required"] is True
    assert r["is_spam"] is False


def test_high_keyword():
    r = classify("Contrato para assinatura")
    assert r["priority"] in {"ALTO", "CRITICO"}


def test_newsletter_is_spam():
    r = classify("Newsletter semanal", "clique aqui para descadastrar")
    assert r["is_spam"] is True
    assert r["priority"] == "BAIXO"


def test_plain_message_is_low():
    r = classify("Bom dia", "Segue foto do almoço de ontem")
    assert r["priority"] == "BAIXO"
    assert r["action_required"] is False
