# POC — wiki compilada na ingestão e preenchimento de tabelas a partir de documentos

> **Runbook autocontido.** Aqui não há acesso a Databricks: o que roda localmente foi testado numa amostra
> pequena (seção [Resultado do teste local](#10-resultado-do-teste-local-e-limites)); a parte Databricks
> ([seção 8](#8-databricks-passo-a-passo)) **não foi executada** e traz placeholders (`<CATALOG>`, `<SCHEMA>`,
> `<CHAT_ENDPOINT>`...). As queries SQL foram validadas em Spark local (modo ANSI); os nomes de SDK e
> endpoints marcados como **confirmar no workspace** dependem da versão do produto.
>
> Base: dois artigos de 01–02/12/2026 — *LLM-Compiled Wiki vs. Vector RAG* (arXiv 2612.02851) e
> *Web-to-Table* (arXiv 2612.03623). Leia as limitações deles na [seção 2](#2-o-que-os-artigos-mostram-e-o-que-não-mostram).

## Sumário

1. [História, objetivo e hipóteses](#1-história-objetivo-e-hipóteses)
2. [O que os artigos mostram (e o que não mostram)](#2-o-que-os-artigos-mostram-e-o-que-não-mostram)
3. [Arquitetura](#3-arquitetura)
4. [Estrutura da pasta](#4-estrutura-da-pasta)
5. [Rodar localmente (5 minutos)](#5-rodar-localmente)
6. [Track A — wiki compilada contra RAG](#6-track-a--wiki-compilada-contra-rag)
7. [Track B — preencher tabela a partir de documentos](#7-track-b--preencher-tabela-a-partir-de-documentos)
8. [Databricks, passo a passo](#8-databricks-passo-a-passo)
9. [Critérios de sucesso e falha](#9-critérios-de-sucesso-e-falha)
10. [Resultado do teste local e limites](#10-resultado-do-teste-local-e-limites)
11. [Riscos e itens a confirmar](#11-riscos-e-itens-a-confirmar)
12. [Usar o seu corpus e as suas tabelas](#12-usar-o-seu-corpus-e-as-suas-tabelas)

---

## 1. História, objetivo e hipóteses

Imagine um brain que responde sobre políticas, runbooks e tabelas da plataforma de dados. Hoje ele usa busca
híbrida (vetor + BM25 + filtros SQL) sobre chunks. Duas coisas incomodam.

1. **Perguntas que cruzam temas.** "Para uma mudança que quebra o schema de um dataset Tier-1, o que anexo antes
   e quanto dura o aviso?" precisa de um fato de *observabilidade* e outro de *contratos*. O top-k por
   similaridade tende a trazer chunks do tema que domina a frase. A pergunta é se organizar o corpus **na
   ingestão** (páginas de conceito ligadas entre si, com citações) ajuda a escolher as fontes certas com o mesmo
   orçamento de tokens, sem perder o detalhe e a citação do texto bruto.
2. **Tabelas que dependem de documentos.** Preencher "dono, frequência de refresh, retenção, upstream" para
   centenas de datasets a partir de catálogos, runbooks e release notes é trabalho de analista. A pergunta é
   qual estratégia de busca enche mais células certas, com menos buscas, mantendo **fonte por célula** e deixando
   vazio o que não tem evidência.

### Hipóteses (testáveis)

- **A (wiki).** Com o mesmo orçamento de tokens, navegar a wiki para escolher fontes (e buscar o chunk bruto nelas)
  traz mais fatos necessários para o contexto em perguntas de dois temas do que a busca híbrida, sem piorar as
  perguntas de um tema, sem fabricar e com citações válidas.
- **B (tabela).** Um pipeline adaptativo (busca por entidade e depois buscas dirigidas só onde falta evidência)
  é pelo menos tão preciso quanto uma busca por célula, com bem menos buscas, e muito melhor que uma busca única
  por entidade; cada valor preenchido aponta para o documento que o sustenta.
- **A + B.** A wiki serve de mapa para a Track B: restringir a busca aos documentos do tema da entidade.

## 2. O que os artigos mostram (e o que não mostram)

**arXiv 2612.02851 (Wright, Virginia).** Corpus de um curso de ML: 81 documentos, cerca de 235 mil tokens, 14 temas.
Wiki no formato proposto por Karpathy (abril/2026): uma página de conceito por tema (14 páginas), `index.md`,
links entre páginas e citação de cada página para as fontes brutas. Cinco condições: sem contexto, RAG limitado
(top-k=10, chunks de 1.500 tokens, orçamento de 15.000 tokens), corpus inteiro no contexto, navegação limitada na
wiki (ferramenta `read_page`, índice de 765 tokens cobrado do orçamento, máximo de 12 turnos) e wiki inteira.
100 perguntas: 45 de um tema, 45 de dois ou três temas, 10 sem resposta; juiz de outro provedor (nota 1–10 e
flag de *groundedness*), revisão humana de 184 respostas. Resultados: com o mesmo orçamento, nas perguntas que
cruzam temas a wiki vai a **9,96 contra 9,49** (diferença +0,47, IC 95% [0,24; 0,73]) e tem todas as fontes no
contexto em **87% contra 71%**; nas perguntas de um tema o RAG vai a **9,93 contra 9,73** (diferença não
significativa). Com metade do orçamento (k=5), *grounded* nas perguntas cruzadas: **93% contra 73%**. A
navegação iguala a wiki inteira lendo cerca de 14% dela. Com tudo no contexto os dois empatam. Limites: um
curso, um modelo, cada condição rodou uma vez, juiz revisado por uma pessoa, custo de ingestão não medido, o
RAG de referência embute só os primeiros 384 *word-pieces* de cada chunk de 1.500 tokens.

**arXiv 2612.03623 (Vu e Bizer, Mannheim).** Preencher tabelas a partir da web. Três pipelines com matching de
entidade, extração só com evidência e fusão determinística em comum: **P1** uma busca por célula, **P2** uma busca
por entidade, **P3** adaptativo (começa como P2 e faz buscas dirigidas, com a query escrita pelo LLM, só para
atributos cuja evidência ainda é insuficiente; orçamento de 6 buscas por entidade). W2T-Bench: 1.200 células
(produtos, cidades, atletas olímpicos), fontes de referência excluídas, 3 rodadas. **Acurácia de célula: P3 89,9%,
P1 85,1%, P2 70,4%**; P3 com 41% menos buscas que P1 (704 contra 1.200) e cerca de 26% menos custo; linhas
totalmente corretas: 56,0% contra 36,0% e 7,3%. Precisão das células preenchidas igual nos três (cerca de 95%): a
diferença está em quantas células ficam vazias. Em atributos difíceis (comparações com uma segunda entidade),
P3 75,0%, P1 60,1%, P2 25,5%. Onde o P3 perde: fatos que mudam (prefeito: P1 94% contra P3 82%), porque a regra de
suficiência aceita uma fonte recente e não busca mais. Limites: três domínios bem documentados, uma API de busca,
um LLM, influência do conhecimento paramétrico não estudada.

Nenhum dos dois estudos usa dados de banco, português ou governança. **Trate como hipótese a testar**, não como
regra.

## 3. Arquitetura

![wiki](diagrams/wiki_compilada.png)

![tabela](diagrams/web_to_table.png)

Nomes simples, sem jargão de política: a *wiki* é o conjunto de páginas por tema, o *index* é a lista de uma
linha por página, o *lint* confere links, citações e números, o *índice de chunks* é a busca híbrida que o brain já usa.

Condições comparadas na Track A (mesmo orçamento de tokens, contado igual em todas):

| condição | o que entra no contexto |
|---|---|
| `closed` | nada (piso) |
| `vector` | chunks por similaridade de embedding até encher o orçamento |
| `bm25` | idem, por BM25 |
| `hybrid` | BM25 + vetor com RRF (linha de base forte) |
| `wiki_nav` | o modelo lê o index e abre páginas (`read_page`) até gastar o orçamento (como no artigo) |
| `wiki_raw` | navega com `1 - raw_share` do orçamento e busca chunks brutos (híbrido) só nos documentos que as páginas lidas citam |
| `wiki_pick` | a wiki só **roteia**: o modelo escolhe páginas pelo index, as citações das páginas mapeiam para documentos, e o contexto são chunks brutos desses documentos |
| `wiki_full`, `raw_full` | tudo no contexto (limite superior, ignora o orçamento) |

Pipelines da Track B:

| pipeline | buscas | extração | para que serve |
|---|---|---|---|
| `p1` valor | 1 por célula | 1 célula, pode derivar entre fontes | lê "mais recente" melhor; custo cresce com as células |
| `p2` registro | 1 por entidade | todos os atributos, deriva só dentro de 1 fonte | o mais barato; deixa muita célula vazia |
| `p3` adaptativo | 1 a 6 por entidade | entidade primeiro, depois por célula | busca só onde falta evidência |

## 4. Estrutura da pasta

```
compiled-wiki-and-web-to-table/
  README.md                  este runbook
  cwt/                       biblioteca (só biblioteca padrão): cliente OpenAI-compatível, cache, BM25, vetor, RRF, mock
  track_a/compile_wiki.py    corpus -> wiki (páginas, links, citações) + lint
  track_a/run_eval.py        responde cada pergunta em cada condição, com o mesmo orçamento
  track_a/score_report.py    tabelas, IC por bootstrap pareado, checagens GO / NO-GO
  track_a/make_questions.py  rascunho de perguntas com LLM (revisão humana obrigatória)
  track_b/fill_table.py      P1, P2, P3 + matching + extração + fusão por código + procedência
  track_b/score_table.py     acurácia, precisão, null recall, calibração, checagens GO / NO-GO
  sample/                    corpus A (18 docs), perguntas (24), corpus B (43 docs), schema, verdade-terreno
  databricks/                SQL e notebooks (não executados): tabelas Delta, AI Search, execução, análise
  diagrams/                  os dois desenhos (.excalidraw, .py e .png)
  results/TEMPLATE.md        modelo para registrar os resultados
```

## 5. Rodar localmente

Python 3.10+ e nenhuma dependência além da biblioteca padrão.

**Smoke test, sem modelo** (backend simulado: só prova que o encanamento roda; os números não significam nada):

```bash
cd compiled-wiki-and-web-to-table
export LLM_BACKEND=mock
python3 track_a/compile_wiki.py --out out/wiki
python3 track_a/run_eval.py --wiki out/wiki --conditions closed,hybrid,wiki_nav,wiki_raw,wiki_pick --limit 2 --out out/run_a
python3 track_a/score_report.py --run out/run_a --wiki out/wiki
python3 track_b/fill_table.py --match rule --out out/run_b
python3 track_b/score_table.py --run out/run_b
```

**Com um modelo de verdade.** Qualquer endpoint compatível com a API de chat da OpenAI serve: llama.cpp
(`llama-server`), vLLM, Ollama, ou um endpoint do seu workspace. Embeddings são opcionais (sem eles, um vetor
de palavras com hash faz o papel do vetor, e o `vector` fica parecido com o `bm25`).

```bash
# exemplo com llama.cpp (modelo pequeno, CPU) e um modelo de embedding
llama-server -m qwen2.5-3b-instruct-q4_k_m.gguf --port 8080 -c 8192 &
llama-server -m bge-small-en-v1.5-q8_0.gguf --port 8081 --embeddings --pooling cls &
export LLM_BASE_URL=http://127.0.0.1:8080/v1 LLM_API_KEY=none LLM_MODEL=qwen2.5-3b-instruct
export EMBED_BASE_URL=http://127.0.0.1:8081/v1 EMBED_API_KEY=none EMBED_MODEL=bge-small-en-v1.5
# opcional: juiz de outra família de modelo
# export JUDGE_BASE_URL=... JUDGE_API_KEY=... JUDGE_MODEL=...
```

As respostas do modelo ficam em cache em `.cache/` (variável `CWT_CACHE_DIR`; `CWT_NO_CACHE=1` desliga), então
repetir uma rodada não gasta chamadas e o resultado é reproduzível.

## 6. Track A — wiki compilada contra RAG

### Passo a passo

1. **Compilar a wiki.** `python3 track_a/compile_wiki.py --corpus sample/corpus_a --out out/wiki`
   - Modo `sections` (padrão): uma chamada pequena por documento (2 a 4 bullets, mantendo todo número e nome) e
     uma chamada por página para escolher links (`[[tema]]`). A citação `[src:doc_id]` é colocada por construção.
     Funciona com modelos pequenos. Modo `topic`: uma chamada por página inteira (menos chamadas, exige modelo melhor).
   - Saídas: `<slug>.md` por tema, `index.md` (uma linha por página), `pages.json`, `lint.json`.
   - **Lint** (vira critério): links quebrados, citações inválidas, bullets sem citação, bullets cujo número não aparece
     no documento citado, e a *recall* de números (quantos números das fontes chegaram à wiki).
2. **Responder e medir.** `python3 track_a/run_eval.py --corpus sample/corpus_a --wiki out/wiki --questions sample/questions_a.jsonl --conditions closed,vector,bm25,hybrid,wiki_nav,wiki_raw,wiki_pick --budget-tokens 700 --out out/run_a`
   - O orçamento é em tokens (estimativa igual em todas as condições) e **inclui o index** da wiki.
   - Rode de novo com `--budget-tokens 450` (sensibilidade, como o k=5 do artigo).
   - Para cada resposta são guardados: unidades de contexto, tokens, chamadas, tokens faturados, navegação.
3. **Pontuar.** `python3 track_a/score_report.py --run out/run_a --wiki out/wiki --design wiki_raw --baseline hybrid`
   (repita com `--design wiki_pick` e `--design wiki_nav`).

### O que é medido

| métrica | como |
|---|---|
| nota (1–10) | juiz LLM contra a resposta de referência; recusa em pergunta respondível vale 1 (como no artigo) |
| fatos no contexto (recall estrito) | fração dos fatos-chave (regex por fato) que aparecem no texto do contexto; equivale ao *claim-level recall* do artigo, sem LLM |
| fatos na resposta | a mesma conta no texto da resposta |
| documentos-ouro no contexto | para wiki, uma página cobre os documentos do tema dela |
| grounded / fabricação | flags do juiz; fabricação = resposta não ancorada, sem aviso e sem recusa |
| precisão e recall de citação | citações `[doc_id]` da resposta contra os documentos-ouro; ids inválidos; ids fora do contexto |
| números sustentados | números de uma frase citada precisam aparecer no documento citado |
| custo | tokens de contexto, chamadas de LLM e tokens faturados por pergunta |

Classes de pergunta: `single` (um tema), `cross` (dois temas), `none` (sem resposta no corpus; certo é recusar).

## 7. Track B — preencher tabela a partir de documentos

### Passo a passo

1. **Schema** (`sample/schema_b.json`): por atributo, tipo (`numeric`, `boolean`, `date`, `categorical`), formato/unidade,
   descrição, `resolver` (`vote` ou `most_recent`), dificuldade, se muda no tempo e palavras-dica.
2. **Preencher.** `python3 track_b/fill_table.py --corpus sample/corpus_b --schema sample/schema_b.json --pipelines p1,p2,p3 --out out/run_b`
   - `--match llm` (padrão) usa uma chamada para rotular cada fonte como `match`, `conflict` (outra entidade,
     versão aposentada) ou `no_signal`; `--match rule` usa regra e economiza uma chamada por busca.
   - `--k` resultados por busca (4), P3: `--budget` 6, `--qe` 2, `--qc` 2.
   - `--ts-guard`: atributos que mudam no tempo só contam como suficientes com 2 documentos distintos (a correção
     para a falha do "prefeito" descrita no artigo; rode com e sem).
3. **Pontuar.** `python3 track_b/score_table.py --run out/run_b`

### Como cada pipeline decide (resumo do código)

- **Busca**: híbrida (BM25 + vetor) sobre os chunks; cada busca é contada por pipeline (o cache de recuperação é
  compartilhado para reprodutibilidade, mas a contagem não).
- **Matching**: só remove uma fonte em conflito explícito (confiança ≥ `--tau`, 0,6). Manter uma página que não
  menciona a entidade custa pouco, descartar uma relevante custa caro. Em P1 e nos turnos por célula o modo é
  *query-aware* (uma fonte sobre o upstream é mantida se a pergunta precisa dela).
- **Extração**: o modelo devolve JSON com `attribute`, `value`, número da fonte, `derived` e uma justificativa. URL, data e
  autoridade vêm do índice, nunca do modelo, então toda fonte citada foi de fato recuperada. Regras: só evidência,
  normalizar ("quatro vezes por dia" vira 6 horas), derivar só quando todos os fatos estão escritos.
- **Fusão (código, não LLM)**: `vote` (desempate por autoridade e depois data) ou `most_recent`; o valor passa por conversão
  de tipo; sem candidato, a célula fica vazia.
- **Suficiência (P3)**: `|candidatos| ≥ 3` ou `autoridade ≥ 0,5` ou (muda no tempo e ano ≥ ano da data-base − 1).
  Mede apoio, não correção; só decide quando parar de buscar.
- **Controle (P3)**: antes de cada turno, cada atributo vira *suficiente*, *nível entidade* (menos de `qe` queries de entidade),
  *nível célula* (menos de `qc` queries de célula) ou *esgotado*. Turno de entidade repete o P2 para os atributos em nível entidade
  (o segundo turno exclui os documentos que já deram candidato). Turno de célula: o LLM escreve uma query
  (decompõe multi-hop, não repete, não afirma fatos que só acredita, não cita arquivo).
- **Confiança por célula**: `high` (2+ documentos concordam), `medium` (critério de suficiência), `low` (resto).
  O relatório mostra a acurácia por faixa. No artigo, atributos suficientes acertaram 96% contra 43% dos esgotados.

A amostra (`make_corpus_b.py`) tem 12 datasets × 8 atributos = 96 células, das quais 20 não têm valor (certo é deixar vazio):
valores velhos contra novos (retenção mudou), catálogo, runbook e release notes com fatos espalhados, "namesakes"
(`orders_daily_legacy`), comentários de chat que discordam, frases que pedem normalização e dois atributos que exigem
fatos de uma segunda entidade (o upstream).

### O que é medido

Acurácia de célula (média por atributo; célula vazia conta como errada; números com tolerância de 1%), densidade,
precisão das células preenchidas, *null recall*, linhas totalmente corretas, acurácia por dificuldade e por atributo
que muda no tempo, buscas, chamadas de LLM, tokens, **fonte por célula** e **valor literalmente presente no documento
citado** (categóricos, datas e retenção), calibração por confiança. Nenhum LLM faz papel de juiz: a verdade-terreno está em `sample/truth_b.csv`.

## 8. Databricks, passo a passo

**Nada desta seção foi executado.** Tempo estimado: 1 h de preparação, 1 a 2 h de execução com a amostra.

| # | passo | arquivo | confirmar no workspace |
|---|---|---|---|
| 0 | substituir os placeholders: `sed -i 's/<CATALOG>/SEU_CATALOG/g; s/<SCHEMA>/SEU_SCHEMA/g' databricks/*` | | permissão `USE CATALOG`, `CREATE SCHEMA`/`CREATE TABLE`/`CREATE VOLUME` |
| 1 | criar tabelas Delta (docs, chunks com change data feed, páginas da wiki, resultados, células com `sources ARRAY<STRING>`) | `00_setup.sql` | CDF habilitado na tabela de chunks |
| 2 | subir `sample/` para o volume `/Volumes/<CATALOG>/<SCHEMA>/cwt_files/` e carregar corpus, chunks e verdade-terreno | `01_load_corpus.py` (rode para `corpus_a` e para `corpus_b`) | caminho do volume |
| 3 | criar o índice Delta Sync de busca híbrida sobre `cwt_chunks` | `02_ai_search_index.py` | nome do produto/SDK (Vector Search / AI Search), tipo de endpoint, endpoint de embedding, filtros em `doc_id` e `topic` |
| 4 | rodar os mesmos scripts contra endpoints de modelo do workspace (rota compatível com OpenAI) e o índice, e gravar em Delta | `03_run_and_persist.py` | nomes `<CHAT_ENDPOINT>`, `<JUDGE_ENDPOINT>`, `<EMBEDDING_ENDPOINT>`; cluster com acesso de saída ao workspace; token via secret scope, nunca em texto |
| 5 | acurácia contra a verdade, fila de revisão, promoção a tabela tipada com procedência, staleness da wiki | `10_analysis.sql` | |

Pontos de atenção:

- **Mesmo chunking dos dois lados.** O índice é criado sobre `cwt_chunks` (chunk de 100 tokens para o corpus A, 250 para o B) e os
  scripts montam o contexto com os mesmos chunks locais lidos do volume; use os mesmos `--chunk-tokens`.
- **Filtro antes do ranking.** `CWT_VS_INDEX="<VS_ENDPOINT>::<CATALOG>.<SCHEMA>.cwt_chunks_idx"` faz o `wiki_raw`, o `wiki_pick` e o
  P3 aplicarem o filtro por `doc_id` na própria busca (o papel do `WHERE` de permissão e de `as_of` no lakehouse).
  O modo `bm25` mapeia para texto completo (`FULL_TEXT`): **confirmar** se está disponível.
- **Procedência por célula em Delta.** `cwt_table_cells.sources` guarda os ids dos documentos; `10_analysis.sql` mostra como promover
  células aceitas para uma tabela tipada com um `MAP<atributo, fontes>` e como montar a fila de revisão (baixa confiança, valor derivado).
- **Staleness da wiki.** `cwt_wiki_stale` lista páginas cujas fontes mudaram depois da compilação (o "knowledge shift" que o artigo deixou para trabalho futuro).
- **Escala.** Para o seu corpus real, troque o `--corpus` pelo volume com os documentos, ajuste `--chunk-tokens` e o orçamento
  (veja a seção 12) e rode `03_run_and_persist.py` como job. O custo de ingestão da wiki (uma chamada por documento e por página)
  **não foi medido nos artigos**: meça em `compile_wiki.py` (`lint.json` traz chamadas e tokens).
- **Governança.** Wiki e células são dados derivados de documentos: herdam a classificação do documento mais restrito que citam.
  Antes de expor a wiki a um brain, confira que o `GRANT` dela não é mais amplo que o dos documentos citados (a regra de
  `10_analysis.sql`, item 7, é só um exemplo).

## 9. Critérios de sucesso e falha

Os limiares são checados por `score_report.py` e `score_table.py` (tabela PASS/FAIL e decisão). **Defina n antes de rodar**: com
menos de 60 perguntas (30 `single` e 30 `cross`) e menos de 150 células não-nulas, os intervalos ficam largos demais para decidir.

### Track A (design = `wiki_raw` ou `wiki_pick`; linha de base = `hybrid`; mesmo orçamento)

| id | critério | limiar |
|---|---|---|
| A1 | perguntas `cross`: fatos no contexto contra a linha de base | ≥ +10 pontos (e IC 95% pareado acima de 0 no corpus real) |
| A1b | `cross`: nota do juiz contra a linha de base | ≥ −0,2 (não inferior) |
| A2 | `single`: nota do juiz contra a linha de base | ≥ −0,3 (sem regressão) |
| A3 | respostas ancoradas (respondíveis) | ≥ 95% |
| A3b | fabricação (todas as perguntas) | ≤ 2% |
| A3c | recusa correta nas sem resposta | ≥ 90% |
| A4 | precisão de citação | ≥ 90% |
| A4b | ids de citação inválidos | 0 |
| A4c | números de frases citadas presentes no documento citado | ≥ 95% |
| A5 | tokens de contexto | ≤ linha de base + 10% |
| A5b | tokens faturados por pergunta | ≤ 1,5× a linha de base |
| A6 | lint: links quebrados | 0 |
| A6b | lint: citações inválidas | ≤ 2% |
| A6c | lint: bullets sem citação | ≤ 5% |
| A6d | lint: bullets com número que não está no documento citado | ≤ 5% |
| A6e | lint: números das fontes presentes nas páginas | ≥ 80% |

**GO** (adotar a estrutura na ingestão) se passarem A1, A2, A3, A3b, A4, A6 e A6d. Se A1 passar e A2 falhar, use a wiki só como
roteador (`wiki_pick`). Se A1 falhar, fique com `hybrid` e use o tempo em reranker e filtros. Rode também o orçamento menor.

### Track B (design = `p3`; linhas de base `p1` e `p2`)

| id | critério | limiar |
|---|---|---|
| B1 | acurácia do P3 contra P1 | ≥ P1 − 1,0 ponto (no artigo: +4,8) |
| B1b | acurácia do P3 contra P2 | ≥ P2 + 8 pontos (no artigo: +19,5) |
| B2 | buscas do P3 | ≤ 75% das do P1 (no artigo: 59%) |
| B3 | precisão das células preenchidas | ≥ 93% (no artigo: cerca de 95%) |
| B3b | *null recall* | ≥ 90% (no artigo: 101 de 102 em P-todos) |
| B4 | toda célula preenchida tem fonte | 100% |
| B4b | valor literalmente no documento citado (categórico, data, retenção) | ≥ 97% |
| B5 | linhas totalmente corretas do P3 contra P1 | ≥ P1 |
| B6 | chamadas de LLM do P3 | ≤ P1 |
| B7 | acurácia em atributos que mudam no tempo | ≥ P1 − 10 pontos (no artigo o P3 ficou 12 pontos abaixo no "prefeito") |
| B8 | acurácia das células de confiança `high` | ≥ 95% |

**GO** (usar o P3 como pipeline de extração para Delta) se passarem B1, B2, B3, B3b, B4 e B4b. Se B7 falhar, ligue `--ts-guard`
ou deixe os atributos que mudam no tempo no P1. Células `low` ou derivadas vão sempre para revisão humana.

## 10. Resultado do teste local e limites

Rodada local de validação do encanamento (não é evidência sobre wiki contra RAG). Ambiente: `llama.cpp` com Qwen2.5-3B-Instruct q4_k_m (resposta, juiz, extração, compilação e navegação, **todos o mesmo modelo**) e bge-small-en-v1.5 para embeddings, em CPU. Corpus A: 18 documentos (cerca de 2 mil tokens no total), orçamento de 700 tokens, 5 perguntas `single`, 5 `cross` e 4 sem resposta. Corpus B: 43 documentos, 4 entidades × 8 atributos (32 células, 4 delas sem valor verdadeiro). Arquivos completos em `results/local_run/`.

**Compilação da wiki (6 páginas, 24 chamadas, 7,2 mil tokens de entrada):** 70 bullets, 70 citações, 0 citações inválidas, 0 links quebrados (3 links propostos pelo modelo foram descartados por apontarem para páginas que não existem), 0 bullets sem citação, 0 bullets com número fora da fonte, recall de números 83,3% (45 de 54). O lint funciona e o modo `sections` (citação por construção) é o que mantém um modelo de 3B dentro dos limites; o modo `topic` livre produziu páginas degeneradas e um número inventado.

**Track A (orçamento 700 tokens; média de 5 perguntas por classe):**

| condição | single: nota | single: fatos no contexto | cross: nota | cross: fatos no contexto | recusa correta |
|---|---|---|---|---|---|
| closed | 1,0 | 0% | 1,0 | 0% | 100% |
| vector | 10,0 | 100% | 9,4 | 100% | 100% |
| hybrid | 10,0 | 100% | 9,4 | 100% | 100% |
| wiki_nav | 8,2 | 80% | 3,6 | 50% | 100% |
| wiki_raw | 8,2 | 80% | 3,0 | 40% | 100% |
| wiki_pick | 8,2 | 80% | 6,4 | 70% | 100% |

Decisão do script para as três variantes da wiki: **NO-GO, manter o híbrido** (A1, A1b, A2, A3 e A4 falham; A3b, A3c, A4b, A5, A5b e A6 a A6e passam para `wiki_raw`). Fabricação 0% em todas as condições e citações com 0 ids inválidos.

**Track B (`--match rule`, P1, P2 e P3):** acurácia por célula 64,3% (P1), 21,4% (P2) e 46,4% (P3); P3 fez 15 buscas contra 32 do P1 (47%) e 23 chamadas de LLM contra 32; toda célula preenchida tem fonte (100%); precisão das células preenchidas 56,5% no P3; recall de nulos 75% no P3. Decisão do script: **NO-GO / investigar**; B2, B5, B6, B4 e B1b passam; B1, B3, B3b, B4b e B7 falham. Os atributos que mudam no tempo (retenção, versão do schema) foram o ponto fraco do P3 (0% contra 75% do P1), o que reproduz, em escala minúscula, o caso do prefeito do artigo; o `--ts-guard` existe para testar o remédio e não foi executado nesta rodada.

**Como ler isso:** (1) um modelo de 3B que também faz de juiz é um proxy fraco: ele erra a navegação e o formato de saída com frequência; (2) o corpus tem cerca de 2 mil tokens e o orçamento de 700 tokens cobre um terço dele, então o híbrido enxerga quase tudo e a wiki só perde (no artigo o corpus tem 235 mil tokens e o orçamento cobre cerca de 6%); (3) 5 perguntas por classe e 4 entidades dão intervalos enormes; (4) as notas e os `GO/NO-GO` provam que o harness mede, compara e reprova quando deve. A decisão real vem da rodada do passo 4 do runbook com modelos melhores, juiz de outra família e o corpus de verdade.

## 11. Riscos e itens a confirmar

- **Amostra sintética e pequena.** Os 18 documentos têm cerca de 2.100 tokens no total; os documentos da Track B são curtos e
  gerados por um script. Isso prova que o encanamento roda e dá uma primeira leitura, **não prova** que a wiki ganha do híbrido.
  O artigo trabalha com 81 documentos e 235 mil tokens; só um corpus do seu tamanho decide.
- **Juiz e modelo.** O juiz do teste local é o mesmo modelo pequeno que responde. No corpus real use um juiz de outra família
  (`JUDGE_*`), uma rodada só dá IC de amostragem de perguntas, não de variação do modelo; repita 3 vezes e revise à mão as
  respostas que o juiz marcar como erradas.
- **Custo de ingestão da wiki.** O artigo não mediu. Aqui, `compile_wiki.py` registra chamadas e tokens; some isso ao custo
  por pergunta antes de concluir que "compensa".
- **Perda de detalhe.** Uma página resume as fontes; pergunta que depende de um detalhe cortado se perde se a wiki for a única fonte
  (`wiki_nav`). É o motivo de `wiki_raw` e `wiki_pick` mandarem o texto bruto para o contexto.
- **Fatos que mudam.** A regra de suficiência do P3 pode aceitar um valor desatualizado (no artigo, prefeito: P1 94%, P3 82%). Teste `--ts-guard`.
- **Chaves.** Nunca grave tokens no repositório nem em células de notebook; use secret scope.
- **Confirmar no workspace:** nome e API do índice de busca, `FULL_TEXT`, endpoints de modelo e de embedding, rota compatível com OpenAI,
  `ai_query`/funções SQL de IA se quiser uma versão toda em SQL.

## 12. Usar o seu corpus e as suas tabelas

1. **Documentos.** Um arquivo `.md` por documento, com front matter `id`, `title`, `topic` (Track A) ou `id`, `title`, `date`, `authority`, `kind`
   (Track B; `authority` em 0–1 é a reputação da fonte: catálogo oficial alto, chat baixo). Os temas podem vir da ontologia que você já mantém.
2. **Perguntas.** `sample/questions_a.jsonl`: `id`, `class` (`single`, `cross`, `none`), `question`, `gold_docs`, `facts` (lista de listas de
   regex; cada fato aceita variantes), `reference`. Use `track_a/make_questions.py` só para rascunho e peça a quem conhece o domínio que revise cada linha:
   30 `single`, 30 `cross` (dois temas diferentes) e 8 sem resposta, no mínimo. Inclua perguntas reais de usuários.
3. **Orçamento.** Comece em cerca de 5% do corpus em tokens (o artigo usa 15.000 de 235.000) e repita com a metade.
   O orçamento precisa permitir ler o index e 2 a 3 páginas.
4. **Tabela.** Escreva o schema com descrições que fixam as convenções (cidade própria ou metropolitana, dono é o time e não a pessoa, retenção em dias),
   porque o artigo atribui boa parte dos erros a escopo mal definido. Separe 100 a 150 células com verdade confirmada por uma pessoa, e inclua células sem valor.
5. **Domínio.** Onde houver informação sensível, a wiki e as células herdam a classificação das fontes (seção 8).
