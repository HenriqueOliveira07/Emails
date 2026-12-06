"""
Controle de acesso à API REST via chave (header X-API-Key).

- Defina API_ACCESS_KEY no .env (gere com: python -c "import secrets;print(secrets.token_urlsafe(32))").
- Em ENVIRONMENT=production sem chave configurada, a API recusa as requisições (fail-closed).
- Em development sem chave, o acesso é liberado com aviso no log.
"""
import hmac

import structlog
from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.config import settings

logger = structlog.get_logger(__name__)

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def require_api_key(api_key: str | None = Security(_api_key_header)) -> None:
    expected = settings.API_ACCESS_KEY
    if not expected:
        if settings.ENVIRONMENT == "production":
            logger.error("api_access_key_not_configured")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="API_ACCESS_KEY não configurada no servidor",
            )
        logger.warning("api_access_unprotected", environment=settings.ENVIRONMENT)
        return
    if not api_key or not hmac.compare_digest(api_key.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Chave de API inválida ou ausente",
            headers={"WWW-Authenticate": "ApiKey"},
        )
