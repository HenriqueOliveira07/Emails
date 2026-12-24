"""Contrato HTTP com a Claude API: o SDK real contra um transporte que imita as regras do servidor."""
import json

import anthropic
import httpx
import pytest

from app.services.ai_classifier import AIClassifier

RESULT = {
    "priority": "ALTO", "category": "Pagamento", "summary": "Aprovar pagamento.",
    "keywords_found": ["pagamento"], "is_spam": False, "action_required": True,
    "action_description": "Aprovar",
}


def _classifier(text, stop_reason="end_turn"):
    sent = []

    def handler(request):
        body = json.loads(request.content)
        sent.append(body)
        # Modelos atuais recusam tool_choice forçado
        if body.get("tool_choice", {}).get("type") in ("any", "tool"):
            return httpx.Response(400, json={"type": "error", "error": {
                "type": "invalid_request_error", "message": "tool_choice not supported"}})
        return httpx.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
            "content": [
                {"type": "thinking", "thinking": "", "signature": "x"},
                {"type": "text", "text": text},
            ],
            "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        })

    c = AIClassifier.__new__(AIClassifier)
    c._client = anthropic.Anthropic(
        api_key="teste", max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    return c, sent


def test_classify_uses_ai_result_and_full_body():
    c, sent = _classifier(json.dumps(RESULT))
    html = "<style>p{color:red}</style><p>" + "x " * 300 + "vence HOJE</p>"
    assert c.classify_email({"subject": "Oi", "body_preview": "x " * 100, "full_body": html}) == RESULT
    prompt = sent[0]["messages"][0]["content"]
    assert "vence HOJE" in prompt and "color:red" not in prompt
    schema = sent[0]["output_config"]["format"]["schema"]
    assert set(schema["required"]) == set(schema["properties"])


@pytest.mark.parametrize("text,stop", [("", "refusal"), ('{"priority": "AL', "max_tokens"), ("não é json", "end_turn")])
def test_unusable_answer_falls_back_to_keywords(text, stop):
    c, _ = _classifier(text, stop)
    out = c.classify_email({"subject": "Sistema parado", "body_preview": ""})
    assert out["priority"] == "CRITICO" and out["category"] == "Geral"


def test_pdf_summary_and_invoice_skip_thinking_block():
    c, _ = _classifier("Resumo do contrato.")
    assert c.summarize_pdf("contrato " * 20) == "Resumo do contrato."
    c, _ = _classifier('{"tipo": "boleto", "valor": "R$ 10,00"}')
    assert c.extract_invoice_data("boleto")["tipo"] == "boleto"
