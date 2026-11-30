import os

# Configuração mínima para importar a aplicação sem serviços externos.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/test")
os.environ.setdefault("ANTHROPIC_API_KEY", "test")
os.environ.setdefault("ATTACHMENTS_BASE_PATH", "/tmp/emails_test_attachments")
os.environ.setdefault("LOGS_BASE_PATH", "/tmp/emails_test_logs")
