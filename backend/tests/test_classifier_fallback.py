"""Testes da classificação por palavras-chave (usada quando a API do Claude falha)."""
from app.services.ai_classifier import AIClassifier


def classify(subject: str, body: str = "") -> dict:
    return AIClassifier()._fallback_classification({"subject": subject, "body_preview": body})


def test_critical_keyword():
    r = classify("URGENTE: produção parada na linha 3")
    assert r["priority"] == "CRITICO"
    assert r["action_required"] is True


def test_high_keyword():
    assert classify("Aprovação de pagamento do fornecedor")["priority"] == "ALTO"


def test_medium_keyword():
    assert classify("Relatório semanal", "segue o relatório do cliente")["priority"] == "MEDIO"


def test_low_when_no_keywords():
    assert classify("Olá", "tudo bem?")["priority"] == "BAIXO"


def test_spam_detected():
    r = classify("Newsletter de dezembro", "clique aqui para descadastrar")
    assert r["is_spam"] is True
    assert r["priority"] == "BAIXO"


def test_no_substring_false_positive():
    # "sos" está contido em "processos" e "agora" não deve casar com "agorafobia"
    r = classify("Revisão de processos internos", "documentação de processos")
    assert r["priority"] != "CRITICO"
    assert "sos" not in r["keywords_found"]
