"""Schema inicial (e-mails, anexos, notificações, logs de processamento)

Revision ID: 0001
Revises:
Create Date: 2026-12-17
"""
from alembic import op

from app.db.database import Base
import app.models  # noqa: F401

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Baseline: cria todas as tabelas definidas nos modelos (idempotente).
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind(), checkfirst=True)
