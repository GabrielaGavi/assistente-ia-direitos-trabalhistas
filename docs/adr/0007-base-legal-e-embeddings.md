# ADR 0007 — Indexação da legislação federal

**Decisão de 3 de dezembro de 2026.** A carga usa o mesmo provedor Sentence-Transformers da consulta, com o modelo padrão `paraphrase-multilingual-MiniLM-L12-v2`, vetores normalizados de 384 dimensões e distância de cosseno. O modelo atende às perguntas em português e à dimensão que a migration existente já definiu.

A unidade de evidência é o texto literal de um artigo ou de uma subdivisão. Para formar o vetor, o importador inclui o tema, a seção e o contexto do caput. Na geração, cada evidência identifica a norma e o artigo. Entre os candidatos mais próximos, o recuperador prioriza artigos distintos para reduzir a repetição do mesmo caput entre os cinco resultados. A qualidade é medida com dez perguntas contra o PostgreSQL.

A carga administrativa registra a origem e a versão nas entidades da spec 001 e preserva os documentos substituídos. Após trocar o modelo de embeddings, é necessário regenerar a base com o mesmo modelo usado nas consultas. Uma troca de dimensão também requer migration. [Guia da base](../fontes-legais/README.md)
