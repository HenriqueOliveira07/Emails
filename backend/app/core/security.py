"""
Controle de acesso à API REST via header X-API-Key.

Se settings.API_KEY estiver vazio a verificação é desativada (somente
desenvolvimento) — em produção a aplicação registra um aviso na inicialização.
"""
import hmac

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.config import settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def require_api_key(api_key: str | None = Security(api_key_header)) -> None:
    expected = settings.API_KEY
    if not expected:
        return
    if not api_key or not hmac.compare_digest(api_key.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key inválida ou ausente",
            headers={"WWW-Authenticate": "API-Key"},
        )
