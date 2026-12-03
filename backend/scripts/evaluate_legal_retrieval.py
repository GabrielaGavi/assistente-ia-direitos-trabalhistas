"""Mede acertos no top-5 do recuperador real contra o banco de desenvolvimento."""

import asyncio

from app.documents.repository import DocumentRepository
from app.embeddings.sentence_transformer_provider import get_embedding_provider
from app.shared.database import dispose_engine, get_session_factory

CASES = [
    ("Quantos dias de férias tenho se faltei quatro dias no ano?", "clt", "130"),
    ("Posso dividir minhas férias em três períodos?", "clt", "134"),
    ("Qual é a duração normal do trabalho por dia?", "clt", "58"),
    ("Quantas horas extras posso fazer por dia?", "clt", "59"),
    ("Quando a empresa paga as verbas rescisórias depois da demissão?", "clt", "477"),
    ("Como se calcula o décimo terceiro salário proporcional?", "decimo-terceiro", "1"),
    ("Até que dia de dezembro deve ser paga a gratificação de Natal?", "pagamento-13", "1"),
    ("Quantos dias de aviso prévio recebo por ano de serviço?", "aviso-previo", "1"),
    ("Qual a indenização de FGTS na despedida sem justa causa?", "fgts", "18"),
    ("Como é remunerado o trabalho em feriados sem folga compensatória?", "repouso", "9"),
]


async def evaluate():
    score = 0
    try:
        async with get_session_factory()() as session:
            repo = DocumentRepository(session)
            for question, key, article in CASES:
                hits = await repo.search_similar_chunks(
                    embedding=await get_embedding_provider().embed(question), limit=5
                )
                found = [(h.metadata_extra.get("id"), h.article) for h in hits if h.metadata_extra]
                ok = (key, "Art. " + article) in found
                score += ok
                print(f"{'OK' if ok else 'FALHA'} | {question} | {found}", flush=True)
    finally:
        await dispose_engine()
    print(f"{score}/{len(CASES)} no top-5")
    return score == len(CASES)


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(evaluate()) else 1)
