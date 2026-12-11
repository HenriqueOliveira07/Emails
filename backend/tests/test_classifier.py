from app.services.ai_classifier import AIClassifier


def classify(subject, body="", sender="pessoa@empresa.com", importance="normal"):
    return AIClassifier()._fallback_classification(
        {"subject": subject, "body_preview": body, "sender_email": sender, "importance": importance}
    )


def test_urgente_e_critico():
    r = classify("URGENTE: produção parada na linha 3")
    assert r["priority"] == "CRITICO"
    assert r["action_required"] is True


def test_pagamento_e_alto():
    assert classify("Aprovação de pagamento do fornecedor")["priority"] == "ALTO"


def test_fornecedor_e_medio():
    assert classify("Atualização do fornecedor", "segue o relatório")["priority"] == "MEDIO"


def test_palavra_parcial_nao_dispara():
    # "sos" dentro de "processos" não pode tornar o e-mail crítico
    assert classify("Revisão dos processos internos")["priority"] == "BAIXO"


def test_remetente_noreply_e_spam():
    assert classify("Seu pedido", sender="no-reply@loja.com")["is_spam"] is True


def test_newsletter_e_spam():
    assert classify("Newsletter semanal", "clique aqui")["is_spam"] is True


def test_importancia_alta_eleva_prioridade():
    assert classify("Relatório mensal", importance="high")["priority"] == "ALTO"
