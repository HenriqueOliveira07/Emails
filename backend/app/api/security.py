"""
Controle de acesso da API REST via token Bearer.

Defina API_TOKEN (ou API_TOKENS, lista JSON) no .env. A comparação é feita em tempo constante.
Em ENVIRONMENT=development sem token configurado, o acesso é liberado (com aviso no log).
"""
import hmac

import structlog
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings

logger = structlog.get_logger(__name__)
_bearer = HTTPBearer(auto_error=False)


def _valid_tokens() -> list[str]:
    tokens = [t for t in settings.API_TOKENS if t]
    if settings.API_TOKEN:
        tokens.append(settings.API_TOKEN)
    return tokens


async def require_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    tokens = _valid_tokens()
    if not tokens:
        if settings.ENVIRONMENT == "development":
            return
        logger.error("api_token_not_configured")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "API_TOKEN não configurado")
    supplied = credentials.credentials if credentials else ""
    if not any(hmac.compare_digest(supplied, t) for t in tokens):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Token inválido ou ausente",
            headers={"WWW-Authenticate": "Bearer"},
        )
