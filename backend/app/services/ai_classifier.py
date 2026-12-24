"""
Classificação inteligente de e-mails usando Claude API.
"""
import json
from typing import Any, Dict, Optional

import anthropic
import structlog

from app.config import settings
from app.utils.sanitizer import html_to_text

logger = structlog.get_logger(__name__)

CLASSIFICATION_SCHEMA = {
    "type": "object",
    "properties": {
        "priority": {
            "type": "string",
            "enum": ["CRITICO", "ALTO", "MEDIO", "BAIXO"],
            "description": "Nível de prioridade do e-mail",
        },
        "category": {
            "type": "string",
            "description": "Categoria do e-mail (ex: Pagamento, Contrato, Suporte, Alerta Operacional)",
        },
        "summary": {
            "type": "string",
            "description": "Resumo objetivo em 2-3 frases do conteúdo principal",
        },
        "keywords_found": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Palavras-chave críticas encontradas no e-mail",
        },
        "is_spam": {
            "type": "boolean",
            "description": "True se for spam, newsletter, resposta automática ou marketing",
        },
        "action_required": {
            "type": "boolean",
            "description": "True se o e-mail exige ação imediata do destinatário",
        },
        "action_description": {
            "type": "string",
            "description": "Descrição breve da ação necessária, se houver",
        },
    },
    "required": [
        "priority", "category", "summary", "keywords_found",
        "is_spam", "action_required", "action_description",
    ],
    "additionalProperties": False,
}

FINANCIAL_SCHEMA = {
    "type": "object",
    "properties": {
        "tipo": {"type": "string", "enum": ["boleto", "nota_fiscal", "contrato", "outro"]},
        "valor": {"type": "string"},
        "vencimento": {"type": "string"},
        "emitente": {"type": "string"},
        "numero_documento": {"type": "string"},
        "cnpj_cpf": {"type": "string"},
    },
    "required": ["tipo"],
    "additionalProperties": False,
}

# O raciocínio do modelo também consome max_tokens: um teto baixo corta a resposta
MIN_MAX_TOKENS = 4096
MAX_BODY_CHARS = 12_000

SYSTEM_PROMPT = """Você é um assistente especializado em classificar e-mails corporativos brasileiros.

REGRAS DE PRIORIDADE:
- CRITICO: sistemas parados, falhas críticas, emergências, vencimento HOJE, palavras como URGENTE/SOS/emergência
- ALTO: aprovações pendentes, contratos para assinar, pagamentos, decisões importantes de diretoria
- MEDIO: fornecedores, clientes, pendências gerais, solicitações, relatórios, orçamentos
- BAIXO: informativos, newsletters, respostas automáticas, atualizações rotineiras

SPAM/IGNORAR:
- Newsletters e marketing
- Respostas automáticas ("Fora do escritório", "Auto-reply")
- Promoções e ofertas comerciais
- E-mails de noreply sem conteúdo acionável

Analise o e-mail fornecido e classifique seguindo estritamente as regras acima.
Responda sempre em português."""


class AIClassifier:
    """Classifica e-mails usando Claude API com saída estruturada."""

    def __init__(self) -> None:
        self._client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)

    def _ask(self, prompt: str, system: str = "", schema: Optional[Dict[str, Any]] = None) -> str:
        """Chama o Claude e devolve só o texto da resposta.

        Usa output_config em vez de tool_choice forçado, que os modelos atuais
        recusam com HTTP 400. Vai em extra_body porque o SDK fixado não o conhece.
        """
        output_config: Dict[str, Any] = {"effort": "low"}
        if schema:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        kwargs: Dict[str, Any] = {"system": system} if system else {}
        response = self._client.messages.create(
            model=settings.CLAUDE_MODEL,
            max_tokens=max(settings.CLAUDE_MAX_TOKENS, MIN_MAX_TOKENS),
            messages=[{"role": "user", "content": prompt}],
            extra_body={"output_config": output_config},
            **kwargs,
        )
        if response.stop_reason != "end_turn":
            raise ValueError(f"resposta incompleta: stop_reason={response.stop_reason}")
        # A resposta pode começar com blocos de raciocínio (thinking)
        return "".join(b.text for b in response.content if b.type == "text")

    def classify_email(self, email_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Classifica um e-mail e retorna prioridade, categoria e resumo.

        Returns:
            Dict com priority, category, summary, keywords_found, is_spam, action_required
        """
        subject = email_data.get("subject", "(Sem assunto)")
        sender = email_data.get("sender_email", "")
        sender_name = email_data.get("sender_name", "")
        # bodyPreview da Graph API tem só 255 caracteres: a IA precisa do corpo completo
        body = html_to_text(email_data.get("full_body") or "") or email_data.get("body_preview") or ""
        body_trimmed = body[:MAX_BODY_CHARS]
        has_attachments = email_data.get("has_attachments", False)
        importance = email_data.get("importance", "normal")

        user_message = f"""E-mail para classificar:

Remetente: {sender_name} <{sender}>
Assunto: {subject}
Importância (sistema): {importance}
Possui anexos: {"Sim" if has_attachments else "Não"}

Corpo:
{body_trimmed}

Classifique este e-mail."""

        try:
            result = json.loads(self._ask(user_message, SYSTEM_PROMPT, CLASSIFICATION_SCHEMA))
            logger.info(
                "email_classified",
                sender=sender,
                subject=subject[:60],
                priority=result["priority"],
                is_spam=result["is_spam"],
            )
            return result
        except (anthropic.APIError, ValueError, KeyError) as e:
            # Continua por palavras-chave, mas em nível de erro: a IA está fora do ar
            logger.error("claude_classification_failed", error=str(e))

        return self._fallback_classification(email_data)

    def _fallback_classification(self, email_data: Dict[str, Any]) -> Dict[str, Any]:
        """Classificação por palavras-chave caso a API falhe."""
        text = (
            (email_data.get("subject", "") + " " + email_data.get("body_preview", "")).lower()
        )

        spam_kws = [kw.lower() for kw in settings.SPAM_KEYWORDS]
        if any(kw in text for kw in spam_kws):
            return {
                "priority": "BAIXO",
                "category": "Spam/Newsletter",
                "summary": "E-mail identificado como spam ou newsletter.",
                "keywords_found": [],
                "is_spam": True,
                "action_required": False,
                "action_description": "",
            }

        critical_kws = [kw.lower() for kw in settings.PRIORITY_CRITICAL_KEYWORDS]
        high_kws = [kw.lower() for kw in settings.PRIORITY_HIGH_KEYWORDS]
        medium_kws = [kw.lower() for kw in settings.PRIORITY_MEDIUM_KEYWORDS]

        found_critical = [kw for kw in critical_kws if kw in text]
        found_high = [kw for kw in high_kws if kw in text]
        found_medium = [kw for kw in medium_kws if kw in text]

        if found_critical:
            priority = "CRITICO"
            keywords = found_critical
        elif found_high:
            priority = "ALTO"
            keywords = found_high
        elif found_medium:
            priority = "MEDIO"
            keywords = found_medium
        else:
            priority = "BAIXO"
            keywords = []

        return {
            "priority": priority,
            "category": "Geral",
            "summary": email_data.get("body_preview", "")[:300],
            "keywords_found": keywords,
            "is_spam": False,
            "action_required": priority in ("CRITICO", "ALTO"),
            "action_description": "",
        }

    def summarize_pdf(self, pdf_text: str) -> str:
        """Gera um resumo de texto extraído de PDF."""
        if not pdf_text or len(pdf_text) < 50:
            return ""
        trimmed = pdf_text[:4000]
        try:
            return self._ask(
                f"Resuma em até 3 frases objetivas o seguinte documento corporativo:\n\n{trimmed}"
            )
        except (anthropic.APIError, ValueError) as e:
            logger.warning("pdf_summary_failed", error=str(e))
            return ""

    def extract_invoice_data(self, text: str) -> Dict[str, Any]:
        """Extrai dados estruturados de boletos e notas fiscais."""
        if not text:
            return {}
        trimmed = text[:3000]
        try:
            return json.loads(
                self._ask(
                    f"Extraia os dados financeiros deste documento:\n\n{trimmed}",
                    schema=FINANCIAL_SCHEMA,
                )
            )
        except (anthropic.APIError, ValueError) as e:
            logger.warning("invoice_extraction_failed", error=str(e))
            return {}
