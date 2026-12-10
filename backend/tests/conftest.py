import os

# Configuração mínima para importar a aplicação sem serviços externos.
os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://test:test@localhost:5432/test_db"
)
os.environ.setdefault("ANTHROPIC_API_KEY", "")
os.environ.setdefault("TIMEZONE", "America/Sao_Paulo")
