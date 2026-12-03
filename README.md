# pocs

Provas de conceito sobre dados, IA e agentes. Cada pasta é uma POC autocontida, com README próprio explicando contexto, como reproduzir e limitações.

| POC | Resumo |
|---|---|
| [cosmos-semantic-vs-metric-views](cosmos-semantic-vs-metric-views/) | Cosmos Semantic (rodado em DuckDB) x Databricks Metric Views (no papel): equivalência de métricas, hashes de evidência, row filter e replay. |
| [lakehouse-rt-serving](lakehouse-rt-serving/) | Runbook para validar o Databricks Lakehouse//RT (serving direto do lakehouse, sem banco de cache) e skills governadas no Unity Catalog: dados sintéticos, harness de carga 1→300, custo por 1.000 consultas, frescor e critérios de sucesso. Para executar dentro de um workspace. |
| [compiled-wiki-and-web-to-table](compiled-wiki-and-web-to-table/) | Wiki compilada por LLM contra RAG vetorial e híbrido (mesmo orçamento de tokens, perguntas de um tema e de vários) e preenchimento de tabelas tipadas a partir de documentos (busca por célula, por registro e adaptativa), com fonte por célula. Scripts locais testados em amostra pequena e runbook para Delta e AI Search no Databricks (não executado). |

## Digests diários

[digests/](digests/) — resumo diário (pt-BR) de IA, ML, MCP, RAG e dados, com fontes e diagrama editável. Publicado a partir de 23/11/2026.

Licença: MIT (veja [LICENSE](LICENSE)), salvo quando a pasta indicar outra.
