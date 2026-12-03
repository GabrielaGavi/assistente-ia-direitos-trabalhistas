# Base de legislação trabalhista

O chat consulta os trechos ativos no PostgreSQL. Esta pasta contém os originais, a transcrição organizada por artigo e os dados necessários para preparar outro banco. A coleta de 3 de dezembro de 2026 contém **12 normas, 1.249 artigos catalogados e 80 artigos selecionados para o MVP**, divididos em 412 trechos de 10 normas. A data de publicação de cada norma vem da ficha da Câmara, no campo de publicação original do Diário Oficial da União.

| Fonte | Artigos no índice | Cobertura |
|---|---:|---|
| Constituição Federal | 7 | Arts. 5º a 11 |
| CLT | 31 | Jornada, férias, rescisão e aviso prévio |
| Lei 8.036/1990 | 4 | Depósitos, indenização e movimentação do FGTS |
| Leis 4.090/1962 e 4.749/1965 | 6 | Gratificação de Natal e pagamento |
| Lei 12.506/2011 | 1 | Aviso prévio proporcional |
| Lei 605/1949 | 5 | Repouso semanal e feriados |
| Lei 7.998/1990 | 7 | Seguro-desemprego |
| LC 150/2015 | 11 | Trabalho doméstico |
| Lei 11.788/2008 | 8 | Estágio |
| Lei 13.467/2017 e LC 110/2001 | 0 | Consulta documental à reforma e às contribuições históricas do FGTS |

Os números correspondem ao recorte da aplicação. O manifesto registra o total por norma, as datas, o endereço oficial e os hashes das três representações. O catálogo lista individualmente os artigos habilitados. [Manifesto](manifest.json) · [Catálogo](fontes.json)

## Carregar no banco do chat

Na raiz, execute `docker compose up -d --wait`. Se a porta 5432 estiver ocupada, configure `POSTGRES_PORT` no `.env` da raiz e use a mesma porta nas duas URLs de banco em `backend/.env`. Dentro de `backend`, com o ambiente configurado conforme o guia do projeto, execute:

```shell
uv sync --group dev
uv run alembic upgrade head
uv run python -m scripts.ingest_legal_corpus --ativar
uv run python -m scripts.evaluate_legal_retrieval
```

O comando importa no banco definido em `DATABASE_URL`. A primeira carga baixa o modelo de embeddings. As próximas usam o cache local. O carregador verifica os hashes e usa uma transação por norma. A opção `--ativar` disponibiliza a versão completa para o chat e preserva os IDs das citações anteriores. Sem essa opção, uma nova versão fica em `READY` para inspeção. Repetir a mesma carga preserva as versões e os trechos existentes.

A avaliação usa dez perguntas em português e o mesmo recuperador do chat. Na base desta coleta, as dez retornaram o artigo esperado entre os cinco primeiros. Essa medida avalia a busca. A geração da resposta em linguagem natural usa a `GROQ_API_KEY` configurada no backend. O importador lê os arquivos locais e dispensa credenciais do Supabase Storage.

## Conferir e atualizar a coleta

- `raw/` guarda os HTMLs com os bytes recebidos da Câmara. Eles incluem as notas editoriais, os anexos presentes na página e os detalhes que ficam fora do índice.
- `normalized/` organiza o corpo das normas por artigo, com espaços normalizados. Na Constituição, a transcrição cobre os arts. 5º a 11. Na CLT, começa na Consolidação anexa ao decreto de aprovação.
- `chunks/` contém JSONL com transcrição literal, contexto do caput, subdivisões, hierarquia, notas editoriais e elegibilidade para busca. O texto fornecido ao modelo identifica a norma e o artigo e inclui o contexto das subdivisões recuperadas.

Em `backend`, use `uv run python -m scripts.build_legal_corpus` para reconstruir a partir dos originais versionados. Para buscar novas edições, use `uv run python -m scripts.build_legal_corpus --atualizar`, confira as alterações nas normas e no catálogo e execute `uv run pytest` antes de ativar a nova carga. Se o download falhar, a atualização termina antes de publicar os novos arquivos. Datas de coleta são preservadas para originais idênticos.

## Limites do recorte

Dispositivos revogados ou vetados ficam fora da recuperação. As notas editoriais ficam nos metadados. A seleção preserva na íntegra documental os incisos do art. 487 da CLT e a remissão do art. 488. Para questões de prazo, o índice privilegia a CF e a Lei 12.506/2011. Da Lei 13.467/2017, as alterações pertinentes são consultadas na redação consolidada da CLT. A LC 110/2001 fica no acervo histórico para evitar confundir contribuições ao fundo com a indenização do trabalhador. [CLT na Câmara](https://www2.camara.leg.br/legin/fed/declei/1940-1949/decreto-lei-5452-1-maio-1943-415500-normaatualizada-pe.html)

Súmulas do TST e cartilhas do Ministério do Trabalho ainda estão fora do acervo. Novas leis, decisões judiciais, vigência temporal e regras de categorias específicas exigem revisão do recorte. Uma nova coleta só chega ao chat depois da carga no banco escolhido.
