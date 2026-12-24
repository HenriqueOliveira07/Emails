from datetime import datetime, timezone

from app.services import email_filter as ef


def test_sender_matches_email_and_domain():
    assert ef.sender_matches("Diretoria@Empresa.com.br", ["diretoria@empresa.com.br"])
    assert ef.sender_matches("joao@vendas.cliente.com.br", ["@cliente.com.br"])
    assert ef.sender_matches("joao@cliente.com.br", ["cliente.com.br"])
    assert not ef.sender_matches("joao@naocliente.com.br", ["@cliente.com.br"])
    assert not ef.sender_matches("", ["@cliente.com.br"])


def test_pre_filter_blocks_blocked_sender_and_bulk_headers():
    assert ef.pre_filter({"sender_email": "promo@marketing.exemplo.com"}) == (True, "remetente_bloqueado")
    ignore, reason = ef.pre_filter({"sender_email": "x@y.com", "headers": {"list-unsubscribe": "<mailto:u@y.com>"}})
    assert ignore and reason.startswith("envio_em_massa")
    assert ef.pre_filter({"sender_email": "x@y.com", "headers": {"precedence": "normal"}}) == (False, "")


def test_vip_overrides_bulk_headers_and_spam():
    email = {"sender_email": "diretoria@empresa.com.br", "headers": {"list-id": "x"}}
    assert ef.pre_filter(email) == (False, "")
    out = ef.adjust_priority(email, {"priority": "BAIXO", "is_spam": True})
    assert out["priority"] == "ALTO" and out["is_spam"] is False


def test_after_hours_action_escalates_to_critical():
    # Sábado 23h UTC = 20h em São Paulo
    saturday = datetime(2026, 11, 28, 23, 0, tzinfo=timezone.utc)
    out = ef.adjust_priority(
        {"sender_email": "a@b.com", "received_at": saturday},
        {"priority": "ALTO", "action_required": True},
    )
    assert out["priority"] == "CRITICO"


def test_business_hours_keeps_priority():
    tuesday = datetime(2026, 11, 24, 13, 0, tzinfo=timezone.utc)  # 10h em SP
    out = ef.adjust_priority(
        {"sender_email": "a@b.com", "received_at": tuesday},
        {"priority": "ALTO", "action_required": True},
    )
    assert out["priority"] == "ALTO"


def test_outlook_high_importance_bumps_medium():
    out = ef.adjust_priority({"sender_email": "a@b.com", "importance": "high"}, {"priority": "MEDIO"})
    assert out["priority"] == "ALTO"


def test_should_notify_respects_minimum():
    assert ef.should_notify("CRITICO") and ef.should_notify("ALTO")
    assert not ef.should_notify("MEDIO") and not ef.should_notify("BAIXO")


def test_automatic_system_alerts_reach_the_ai():
    for headers in ({"auto-submitted": "auto-generated"}, {"x-auto-response-suppress": "All"}):
        assert ef.pre_filter({"sender_email": "zabbix@empresa.com", "headers": headers}) == (False, "")
    ignore, _ = ef.pre_filter({"sender_email": "x@y.com", "headers": {"auto-submitted": "auto-replied"}})
    assert ignore
