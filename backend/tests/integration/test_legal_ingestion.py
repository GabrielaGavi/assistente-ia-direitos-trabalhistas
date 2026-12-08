import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.chunk_models import DocumentChunk
from app.documents.models import Document
from app.documents.repository import DocumentRepository
from scripts.ingest_legal_corpus import import_source, read_corpus


class LocalEmbedding:
    async def embed(self, text):
        return [1.0] + [0.0] * 383


class InterruptedEmbedding:
    async def embed(self, text):
        raise RuntimeError("interrupção de teste")


@pytest.mark.integration
async def test_import_preserva_ids_e_versao_ativa_apos_falha(engine):
    source, rows = next((s, r) for s, r in read_corpus() if s["id"] == "aviso-previo")
    # Simula a fronteira transacional do CLI dentro da transação descartada do teste.
    async with engine.connect() as conn:
        outer = await conn.begin()
        try:
            async with AsyncSession(
                bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
            ) as session:
                await import_source(session, source, rows, LocalEmbedding(), "teste", True)
                first = await session.scalar(select(DocumentChunk.id))
                assert first is not None
                await import_source(session, source, rows, LocalEmbedding(), "teste", True)
                assert await session.scalar(select(func.count()).select_from(DocumentChunk)) == 1
                assert await session.scalar(select(DocumentChunk.id)) == first
                with pytest.raises(RuntimeError, match="interrupção"):
                    async with (
                        conn.begin_nested(),
                        AsyncSession(
                            bind=conn,
                            expire_on_commit=False,
                            join_transaction_mode="create_savepoint",
                        ) as retry,
                    ):
                        await import_source(
                            retry, source, rows, InterruptedEmbedding(), "novo", True
                        )
                assert await session.scalar(select(func.count()).select_from(Document)) == 1
                hits = await DocumentRepository(session).search_similar_chunks(
                    embedding=await LocalEmbedding().embed("aviso prévio")
                )
                assert [chunk.id for chunk in hits] == [first]
        finally:
            await outer.rollback()
