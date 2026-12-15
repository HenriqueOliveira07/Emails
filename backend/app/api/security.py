"""
Controle de acesso da API REST via header X-API-Key.
"""
import hmac

import structlog
from fastapi import HTTPException, Request, status

from app.config import settings

logger = structlog.get_logger(__name__)


async def require_api_key(request: Request) -> None:
    """Valida o header X-API-Key quando API_KEY está configurada."""
    expected = settings.API_KEY
    if not expected:
        return  # Desativado (somente desenvolvimento)
    provided = request.headers.get("X-API-Key", "")
    if not hmac.compare_digest(provided.encode(), expected.encode()):
        logger.warning("api_unauthorized", path=request.url.path,
                       client=request.client.host if request.client else "")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key inválida")
