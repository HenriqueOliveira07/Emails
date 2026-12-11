"""
Controle de acesso da API.

Se API_ACCESS_TOKEN estiver definido, todas as rotas (exceto /api/health)
exigem o cabeçalho `Authorization: Bearer <token>` ou `X-API-Key: <token>`.
A comparação é feita em tempo constante para evitar timing attacks.
"""
import hmac
from typing import Optional

from fastapi import Header, HTTPException, status

from app.config import settings


async def require_api_token(
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
) -> None:
    expected = settings.API_ACCESS_TOKEN
    if not expected:
        # Sem token configurado: acesso liberado (apenas para desenvolvimento)
        if settings.ENVIRONMENT == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="API_ACCESS_TOKEN não configurado em produção",
            )
        return

    provided = x_api_key or ""
    if authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()

    if not provided or not hmac.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de acesso inválido ou ausente",
            headers={"WWW-Authenticate": "Bearer"},
        )
