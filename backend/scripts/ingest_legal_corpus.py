"""Carrega os artigos do MVP no PostgreSQL usado pelo chat."""

import argparse
import asyncio
import json
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

import app.models_registry  # noqa: F401
from app.documents.chunk_models import DocumentChunk
from app.documents.models import DocumentStatus
from app.documents.repository import DocumentRepository
from app.documents.service import DocumentService
from app.embeddings.sentence_transformer_provider import get_embedding_provider
from app.embeddings.settings import get_embedding_settings
from app.shared.audit.models import AuditAction, AuditLog
from app.shared.database import dispose_engine, get_engine
from app.sources.models import Source
from app.sources.repository import SourceRepository
from app.sources.service import SourceService
from scripts.build_legal_corpus import CORPUS, digest, json_bytes

THEMES = {
    "13o": "13º salário, décimo terceiro",
    "fgts": "Fundo de Garantia, FGTS",
    "jornada": "jornada de trabalho",
    "rescisao": "rescisão",
    "aviso_previo": "aviso prévio",
    "férias": "férias",
    "outros": "",
}


def read_corpus():
    sources = json.loads((CORPUS / "manifest.json").read_bytes())
    for source in sources:
        key = source["id"]
        for subdir, ext, checksum in [
            ("raw", "html", "sha256_do_raw"),
            ("normalized", "md", "sha256_normalized"),
            ("chunks", "jsonl", "sha256_chunks"),
        ]:
            data = (CORPUS / subdir / f"{key}.{ext}").read_bytes()
            if digest(data) != source[checksum]:
                raise ValueError(f"{key}: arquivo divergente em {subdir}")
        rows = [
            json.loads(line)
            for line in (CORPUS / "chunks" / f"{key}.jsonl").read_bytes().splitlines()
        ]
        active = [r for r in rows if r["indexavel"]]
        if len(active) != source["trechos_indexaveis"]:
            raise ValueError(f"{key}: quantidade de trechos divergente")
        if any(r["revogado"] or not r["texto"].strip() for r in active):
            raise ValueError(f"{key}: trecho inválido para indexação")
        yield source, active


async def import_source(session, source, rows, provider, model, activate):
    # Serializa inclusive a criação inicial da fonte entre duas cargas concorrentes.
    await session.execute(text("SELECT pg_advisory_xact_lock(730103)"))
    institution = await session.scalar(select(Source).where(Source.short_name == "Câmara"))
    if institution is None:
        institution = await SourceService(SourceRepository(session)).create_source(
            name="Câmara dos Deputados",
            short_name="Câmara",
            base_url="https://www2.camara.leg.br/legin/",
            description="Legislação Informatizada da Câmara dos Deputados",
        )
    repository = DocumentRepository(session)
    service = DocumentService(repository)
    key = "camara-" + source["id"]
    await repository.lock_source(institution.id)
    if not rows:
        if activate:
            for doc in await repository.list_versions(institution.id, key):
                if doc.is_active:
                    await service.deactivate(doc.id)
        return "somente acervo"

    # A identidade contempla a transcrição, o recorte e o modelo. Uma atualização
    # de layout ou de data de coleta, sozinha, não invalida as citações anteriores.
    evidence = [
        {
            k: r[k]
            for k in (
                "artigo",
                "texto",
                "contexto",
                "hierarquia",
                "tema",
                "norma",
                "url_oficial",
                "paragrafo",
                "inciso",
            )
        }
        for r in rows
    ]
    checksum = digest(json_bytes([source["sha256_normalized"], model, evidence]))
    doc = await service.create(
        source_id=institution.id,
        logical_name=key,
        title=source["norma"],
        checksum_sha256=checksum,
        published_at=datetime.fromisoformat(source["publicacao_dou"]).replace(tzinfo=timezone.utc),
    )
    if doc.status == DocumentStatus.PROCESSING:
        for i, row in enumerate(rows):
            section = row["hierarquia"].split(" > ")[-1]
            heading = " ".join(filter(None, [THEMES[row["tema"]], section]))
            # O trecho citado continua literal. O vetor inclui o contexto da norma.
            vector = await provider.embed("\n".join([heading, *row["contexto"], row["texto"]]))
            chunk = DocumentChunk(
                document_id=doc.id,
                source_id=institution.id,
                chunk_index=i,
                content=row["texto"],
                official_url=row["url_oficial"],
                article="Art. " + row["artigo"],
                section=section[:100] or None,
                paragraph=row["paragrafo"][0] if len(row["paragrafo"]) == 1 else None,
                embedding=vector,
                metadata_extra={
                    **{k: v for k, v in row.items() if k != "texto"},
                    "modelo_embedding": model,
                },
            )
            session.add(chunk)
        await session.flush()
        await repository.record_audit(
            AuditLog(
                action=AuditAction.DOCUMENT_EMBEDDED,
                entity_type="Document",
                entity_id=doc.id,
                details={"modelo": model, "trechos": len(rows)},
            )
        )
        await service.mark_ready(doc.id)
    if activate:
        await service.activate(doc.id)
    return f"v{doc.version} {doc.status} ({len(rows)} trechos)"


async def ingest(activate):
    corpus = list(read_corpus())
    provider = get_embedding_provider()
    model = get_embedding_settings().embedding_model
    try:
        for source, rows in corpus:
            # Os commits dos serviços liberam savepoints. A transação externa
            # publica cada norma inteira ou a reverte, inclusive seus registros de auditoria.
            async with (
                get_engine().begin() as conn,
                AsyncSession(
                    bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
                ) as session,
            ):
                status = await import_source(session, source, rows, provider, model, activate)
            print(f"{source['id']}: {status}", flush=True)
    finally:
        await dispose_engine()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ativar", action="store_true", help="disponibiliza as versões no chat")
    asyncio.run(ingest(parser.parse_args().ativar))
