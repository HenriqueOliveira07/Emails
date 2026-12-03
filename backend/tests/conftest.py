import os

# Ambiente isolado para os testes — nada de credenciais reais.
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("ATTACHMENTS_BASE_PATH", "/tmp/emails-tests-attachments")
os.environ.setdefault("LOGS_BASE_PATH", "/tmp/emails-tests-logs")
