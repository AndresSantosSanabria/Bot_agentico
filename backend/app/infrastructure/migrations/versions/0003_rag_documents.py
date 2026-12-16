"""Índice persistente de documentos para RAG."""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE IF NOT EXISTS documentos_rag (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(), filename TEXT NOT NULL,
        chunk_index INTEGER NOT NULL, content TEXT NOT NULL, embedding vector(1536),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE(filename, chunk_index))""")
    op.execute("CREATE INDEX IF NOT EXISTS idx_documentos_rag_hnsw ON documentos_rag USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    raise NotImplementedError("Migracion forward-only")
