# POC — servir brains direto do lakehouse (Lakehouse//RT) + skills governadas no Unity Catalog

> **Runbook autocontido.** Quem executa roda tudo dentro do próprio workspace Databricks: aqui não há
> acesso a Databricks, então nada deste material foi executado contra o produto. O que foi testado
> localmente: o gerador de dados (PySpark local), todas as queries (Spark SQL em modo ANSI) e a lógica
> do harness, do teste de frescor e do avaliador (backend simulado). O que depende do produto está
> marcado como **confirmar no workspace**, sempre com um passo de verificação.
>
> Documentação consultada em 02/12/2026. Lakehouse//RT e Unity Gateway Skills estão em **Beta** e a
> própria documentação diz que o comportamento e os recursos mudam. Releia a seção
> [O que a documentação diz](#2-o-que-a-documentação-diz-e-o-que-ficou-para-confirmar) antes de começar.

## Sumário

1. [História, objetivo e hipótese](#1-história-objetivo-e-hipótese)
2. [O que a documentação diz (e o que ficou para confirmar)](#2-o-que-a-documentação-diz-e-o-que-ficou-para-confirmar)
3. [Arquitetura](#3-arquitetura)
4. [Pré-requisitos e checklist de permissões](#4-pré-requisitos-e-checklist-de-permissões)
5. [Track A — Lakehouse//RT, passo a passo](#5-track-a--lakehousert-passo-a-passo)
6. [Track B — skill "como usar estes dados" no Unity Catalog](#6-track-b--skill-como-usar-estes-dados-no-unity-catalog)
7. [Template de resultados](#7-template-de-resultados)
8. [Critérios de sucesso e falha](#8-critérios-de-sucesso-e-falha)
9. [Riscos e itens a confirmar](#9-riscos-e-itens-a-confirmar)
10. [Limpeza](#10-limpeza)
11. [Arquivos desta pasta e referências](#11-arquivos-desta-pasta-e-referências)

**Tempo estimado:** preparar ambiente e dados, 2 a 3 h · rodar o Track A, 2 h (mais a espera do billing) ·
Track B, 1 a 2 h. **Custo:** depende do tamanho dos warehouses e do tempo ligado; o runbook usa auto stop
curto, teto de autoscaling e uma escala pequena por padrão. Faça primeiro o smoke test com `--scale xs`.

---

## 1. História, objetivo e hipótese

Pense num agente de conversa que ajuda um time a decidir o dia. Alguém pergunta "como está a conta 4821
este mês?" e o agente precisa, no meio da frase, buscar o perfil da conta, as métricas dos últimos 30
dias e o valor de um atributo na semana passada. Hoje, quando a resposta tem de vir em menos de um
segundo, o caminho comum é copiar os dados quentes do lakehouse para um banco de serving ou para um
cache. Isso traz um segundo conjunto de pipelines, um segundo modelo de governança e o risco de dois
agentes receberem respostas diferentes.

O caso de cliente publicado pela Databricks (Aurasell, 01/12/2026) diz que dá para não copiar: com o
Lakehouse//RT, a latência média foi de 1–2 s para 200–300 ms, lookups simples ficaram em 50–60 ms, cerca de
300 consultas concorrentes rodaram em um único warehouse e o custo de serving caiu cerca de 7×. **Esses
números são do fornecedor, sobre a carga de um cliente.** Esta POC existe para descobrir o que acontece
com o *nosso* padrão de consulta.

O segundo post do mesmo dia trata de skills de agente no Marketplace, instaladas no Unity Catalog e
usadas no Genie Code e em agentes de código. A pergunta é pequena e prática: dá para publicar um "como
usar estes dados" como skill governada, controlar quem enxerga e ver o agente usando?

### Hipótese

> Agentes ("brains") conseguem consultar tabelas governadas do lakehouse **no tempo da conversa**
> (sub-segundo, em alta concorrência, com dados quase frescos), **sem banco de cache no meio**, e o
> custo por 1.000 consultas fica bem abaixo do caminho atual.

Ela se divide em cinco afirmações testáveis: latência (A.1), concorrência (A.1), custo (A.4), frescor
(A.5) e igualdade de respostas (A.6). A hipótese da skill (Track B) é separada: uma skill publicada
com permissão e versão guia o agente a escrever SQL correto, e quem não tem grant não consegue usá-la.

### Fora do escopo

Não testamos escrita de baixa latência (isso é caso de Lakebase), Genie sobre o warehouse RT (a
documentação diz que não é suportado), dashboards, nem dados reais. A seção
[5.5](#55-trocar-os-dados-e-as-queries-sintéticos-pelos-reais) mostra como trocar pelos reais, dentro do
workspace.

---

## 2. O que a documentação diz (e o que ficou para confirmar)

Páginas lidas (Databricks on AWS): [Lakehouse Real-Time](https://docs.databricks.com/aws/en/compute/sql-warehouse/real-time)
(atualizada em 30/11/2026), [Build applications and agents on Lakehouse Real-Time](https://docs.databricks.com/aws/en/compute/sql-warehouse/real-time-applications),
[Skills support in Unity Gateway](https://docs.databricks.com/aws/en/agents/uc-skills/),
[Create and share Unity Gateway Skills](https://docs.databricks.com/aws/en/agents/uc-skills/create-share-uc-skills),
[Discover and use](https://docs.databricks.com/aws/en/agents/uc-skills/use-uc-skills),
[Govern skills](https://docs.databricks.com/aws/en/ai-gateway/govern-skills),
[Skills API and SDK reference](https://docs.databricks.com/aws/en/ai-gateway/skill-reference),
[Skills in Genie One](https://docs.databricks.com/aws/en/genie-one/skills),
[Marketplace para consumidores](https://docs.databricks.com/aws/en/marketplace/get-started-consumer) e os dois posts do blog.
Se você usa Azure ou GCP, as páginas equivalentes podem diferir: **confirmar no workspace**.

### 2.1 Lakehouse//RT

| Tema | O que a doc diz | Status |
|---|---|---|
| O que é | Tipo de **serverless SQL warehouse** para leituras de baixa latência e alta concorrência (aplicações, agentes, dashboards), consultando tabelas do Unity Catalog em Delta ou Iceberg **no lugar**, sem copiar para banco de serving. | Confirmado |
| Status | **Beta**. A página pede para falar com o time de conta da Databricks para habilitar; a mesma página diz que o admin do workspace habilita em *Previews*. | Confirmado, mas **confirmar no workspace** qual caminho vale (ver 5.1) |
| Habilitar | Menu do workspace → **Previews** → buscar "Lakehouse RT" → ativar. Depois aparece o tipo **Real-Time** na criação de warehouse. | Confirmado |
| Região | Exige região suportada. A lista não foi conferida. | **Confirmar no workspace** (passo 5.1) |
| Criar | Compute → SQL Warehouses → Create → **Real-Time**. Escolhe-se *Query size* (Small, Medium, Large, X-Large), *Autoscaling* (máximo de DBUs/h, até **960**) e *Auto stop*. | Confirmado |
| Conversão | Não dá para converter um warehouse existente em RT, nem o contrário. | Confirmado |
| Dimensionar | Query size = compute de **uma** consulta e também o mínimo cobrado enquanto está ligado. Para concorrência, escale com *autoscaling*, não com tamanho. Olhar "queued queries" na página de monitoramento. Mais concorrência que isso: falar com o time de conta. | Confirmado. O mapeamento tamanho → DBUs **não está na página lida**: **confirmar no workspace** |
| Conexão | Só aceita a **Statement Execution API** (Thrift falha com SQLSTATE `KP001`). Use a v2 para o melhor desempenho. | Confirmado |
| Drivers | Python: `databricks-sql-connector` **4.9.0+** com extra `kernel` (Python 3.10+); versões anteriores com `use_kernel=True`. JDBC 3.4.5+, Node 3.0.0+, Go 1.19.0+; o ODBC antigo (Simba/Databricks) não é suportado. | Confirmado |
| Tabelas suportadas | Gerenciadas Delta/Iceberg, materialized views, streaming tables, metric views, system tables, tabelas Lakebase (Beta). Melhor desempenho com **managed tables**, liquid clustering e predictive optimization. | Confirmado |
| Tabelas NÃO suportadas | Default storage, externas, Hive metastore, foreign/federation (exceto Lakebase), Delta Sharing, temporárias, CSV/JSON/Parquet etc. | Confirmado |
| SQL | Apenas leitura (`SELECT`) e `CTAS`. Sem `INSERT/UPDATE/DELETE/MERGE`, DDL, `GRANT/REVOKE`, `OPTIMIZE/VACUUM/ANALYZE`, scripting. **Modo ANSI sempre ligado.** Sem funções de IA, UDFs Python, XML. | Confirmado |
| Guardrails | Runtime por consulta 2 min; statement timeout padrão 1 min (configurável até 2 min); shuffle 300 GB por estágio; spill 30 GB; 10.000 arquivos listados (ajustável até 50.000). Estourar vira erro (`QUERY_RESOURCE_LIMIT_EXCEEDED`, SQLSTATE 53400), não lentidão. | Confirmado |
| Frescor | Metadados recentes ficam em cache: resultados podem atrasar **alguns segundos** em relação aos commits. | Confirmado (o número real é o que o teste A.5 mede) |
| Segurança | Row filters e column masks (inclusive ABAC) são aplicados na leitura; políticas se criam em outro compute. O resultado do mask é convertido para o tipo da coluna com regras ANSI. | Confirmado |
| Não suportado | Genie (inclusive Genie Agents), tarefas de Jobs, compliance security profile. | Confirmado |
| Observabilidade | Aparece em query history, system tables de warehouses e eventos; o billing usa `billing_origin_product = LAKEHOUSE_REAL_TIME`. | Confirmado |
| Preço | A página só remete à página de preços; nenhum valor foi lido. | **Confirmar no workspace** (use a lista de preços via `system.billing.list_prices`, passo 5.9) |
| Identidade da aplicação | Service principal com OAuth secret, "Can use" no warehouse, `USE CATALOG`, `USE SCHEMA` e `SELECT` nas tabelas. | Confirmado |
| Time travel (`VERSION AS OF`) no RT | Não é citado como suportado nem como não suportado. | **Confirmar no workspace** (query `q08`, opcional) |
| Cache de resultado (`use_cached_result`) no RT | Não citado. O harness desliga por padrão. | **Confirmar no workspace** |
| Limite de conexões / sessões simultâneas por warehouse | Não citado. | **Confirmar no workspace** (rampa até 300) |

### 2.2 Skills no Unity Catalog e Marketplace

| Tema | O que a doc diz | Status |
|---|---|---|
| O que é | Uma skill é uma pasta com `SKILL.md` (frontmatter `name` e `description`) mais arquivos opcionais, no formato Agent Skills. No Databricks ela é um **securable do Unity Catalog** (`catalog.schema.skill`) com permissões, tags e audit. | Confirmado |
| Status | **Beta**. Admin do workspace liga "Unity Gateway skills in Genie" em *Previews*. Para compartilhar pelo Genie One, a página de Genie One pede também o preview "Enhanced Unity AI Gateway" no console da conta; a referência da API diz que admins da conta gerenciam o acesso. | Confirmado, mas **confirmar no workspace** quais previews valem (passo B.0) |
| Onde mora | Schema de catálogo **padrão** (não foreign) com **managed storage location**; sem isso a criação falha. Workspaces com compliance security profile **bloqueiam** criar/atualizar/apagar skills. | Confirmado |
| Privilégios | Todos: `USE CATALOG` + `USE SCHEMA`. Autor: `CREATE VOLUME` no schema; `WRITE VOLUME` **junto com** `READ VOLUME` para atualizar. Consumidor: `READ VOLUME` (é o que "compartilha" a skill). Dono ou `MANAGE` altera grants. | Confirmado |
| Publicar | Três passos: **criar** (`databricks ai-gateway create-skill`), **subir** `SKILL.md` e arquivos para `/Skills/<catalog>/<schema>/<skill>/` pela Files API, **finalizar** (`finalize-skill`; só aí `description` fica preenchida). CLI Databricks v1.20.0+. A skill nasce privada. | Confirmado |
| Usar em agente de código | Unity Gateway CLI: `uv tool install git+https://github.com/databricks/unity-gateway` (Python 3.12+), `ug configure --agents <agente> --workspace https://<host>`, `ug skills add --names <c>.<s>.<skill>` (baixa), `ug skills add --location <c>.<s> --via mcp` (carrega ao vivo). Agentes citados: Claude Code, Codex, Gemini CLI, OpenCode, Copilot. Servidor MCP: `https://<host>/ai-gateway/skills/?schema=<c>.<s>`. | Confirmado |
| Usar no Genie | Em Genie One: *Customizations → Skills*, instalar skills compartilhadas; carregam sozinhas quando relevantes ou com `/nome`. Até 100 skills ativas. | Confirmado para o **Genie One**. Se o painel do **Genie Code** em notebook lista as skills do UC do mesmo jeito: **confirmar no workspace** |
| Marketplace | Skills são um tipo de ativo do Marketplace (Beta). O consumidor abre a listagem, pede acesso e aceita os termos; a skill aparece num catálogo compartilhado **somente leitura**; o admin dá acesso ao catálogo ao time; cada usuário liga a skill no Genie One. Precisa de `USE MARKETPLACE ASSETS` no metastore (padrão: todos). Atualizações do provedor chegam sozinhas. | Confirmado. Quais listagens com skill existem no seu Marketplace: **confirmar no workspace** (B.7) |
| Versão | A doc **não** fala em números de versão. Atualizar = subir arquivos de novo e finalizar de novo. Download é cópia de um instante; "schema ao vivo" pega o mais recente. | Confirmado; "versão" nesta POC = conteúdo + data |
| Audit | O Unity Catalog registra create, update, delete, read e mudanças de permissão de skills. Os valores exatos de `action_name` não aparecem nas páginas lidas. | **Confirmar no workspace** (passo B.6) |
| Erro de quem não tem grant | Não descrito (pode vir como "permission denied" ou como "não encontrado"). | **Confirmar no workspace**; o critério aceita qualquer um dos dois, desde que **nenhum conteúdo** seja entregue |

---

## 3. Arquitetura

![Arquitetura da POC](diagrams/architecture.png)

*Arquivo editável: [`diagrams/architecture.excalidraw`](diagrams/architecture.excalidraw) (abra em excalidraw.com → Open). Gerado por [`diagrams/architecture.py`](diagrams/architecture.py).*

Quatro peças:

- **Dois caminhos de leitura sobre as mesmas tabelas:** o warehouse **Lakehouse//RT** e um **serverless SQL
  warehouse** normal (baseline). O harness manda a mesma carga para os dois.
- **Um warehouse de escrita** (serverless): o RT é somente leitura (e `CTAS`), então inserts, `OPTIMIZE` e DDL
  passam por ele. O teste de frescor escreve por aqui e lê pelo RT.
- **Unity Catalog** governa tudo (tabelas, grants, row filter, column mask, skill).
- **System tables** (`system.query.history`, `system.billing.usage`) são a fonte de latência do servidor e de
  custo.

---

## 4. Pré-requisitos e checklist de permissões

### 4.1 Ambiente

- [ ] Workspace Databricks com Unity Catalog, numa **região suportada pelo Lakehouse//RT** (confirmar, 5.1).
- [ ] Conta no plano Premium ou superior (requisito do Marketplace; confirmar o do RT).
- [ ] Um admin de workspace para ligar os previews; um admin de metastore/conta para os grants de system tables.
- [ ] Uma máquina para rodar o harness: Python 3.12 (3.10+ funciona), 4+ vCPU, **na mesma região do workspace**
      (uma VM pequena ou um notebook de cluster). Rodar do notebook do laptop mede o laptop e o Wi-Fi.
- [ ] Databricks CLI v1.20.0+ e `uv` (Track B); Python 3.12+ para o `ug`.
- [ ] Um catálogo (ou schema) **dedicado a esta POC**, em catálogo padrão com managed storage. O cleanup
      usa `DROP SCHEMA ... CASCADE`: nunca aponte para um schema que já tenha outras coisas.

### 4.2 Permissões (marque quem recebe o quê)

| Quem | O que precisa | Para quê |
|---|---|---|
| Você (executor) | `CREATE SCHEMA` no catálogo (ou dono do schema), `CAN MANAGE` para criar warehouses (ou admin cria) | Criar dados e warehouses |
| Você | `SELECT` em `system.query.history`, `system.billing.usage`, `system.billing.list_prices` | Latência do servidor e custo. Normalmente um admin da conta concede: **confirmar no workspace** |
| Service principal da aplicação (`<sp_application_id>`) | "Can use" nos **três** warehouses; `USE CATALOG`, `USE SCHEMA`, `SELECT` nas 5 tabelas; `MODIFY` em `freshness_probe` | Rodar harness, paridade e frescor como o agente rodaria |
| Usuário A (autor da skill) | `USE CATALOG`, `USE SCHEMA`, `CREATE VOLUME` no schema de skills | Publicar (B.1) |
| Usuário B (consumidor com grant) | `USE CATALOG`, `USE SCHEMA` e `READ VOLUME` na skill | Usar a skill (B.2) |
| Identidade C (**sem** grant) | Nada na skill (pode ter `USE CATALOG` no catálogo, se quiser testar o caso mais difícil) | Prova de que não acessa (B.3) |

Os grants das tabelas estão em [`sql/00_grants.sql`](sql/00_grants.sql).

---

## 5. Track A — Lakehouse//RT, passo a passo

### 5.0 Preparar a máquina do harness

```bash
git clone <url deste repositório> && cd <repositório>/lakehouse-rt-serving
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp config.example.env .env      # preencha; .env está no .gitignore
set -a; source .env; set +a
```

Variáveis lidas pelos scripts: `DATABRICKS_HOST` (ou `DATABRICKS_SERVER_HOSTNAME`) e
`DATABRICKS_CLIENT_ID` + `DATABRICKS_CLIENT_SECRET` (service principal, o caminho que a doc recomenda) **ou**
`DATABRICKS_TOKEN` (atalho para um teste rápido; no caminho `kernel` usar PAT é suportado pelo conector, mas
a doc do RT só exemplifica OAuth: **confirmar no workspace**). Nada disso é gravado em arquivo de resultado.

Teste a máquina sem tocar no Databricks (backend simulado, 10 segundos):

```bash
python load_test.py run --backend fake --label selftest --steps 1,4 \
    --step-seconds 3 --warmup-seconds 1 --cooldown-seconds 0 --catalog x --schema y --out /tmp/selftest
```

### 5.1 Habilitar o preview e criar os três warehouses

**Passo de verificação (confirmar no workspace) antes de qualquer coisa:**

1. Menu do workspace → **Previews** → procure "Lakehouse RT". Se aparece, um admin ativa. Se **não** aparece,
   a doc diz para falar com o time de conta da Databricks: abra esse pedido **hoje** (é o que mais atrasa).
2. Depois de ativar, em *Compute → SQL Warehouses → Create SQL Warehouse* precisa existir a opção **Real-Time**.
   Se não existir, a região provavelmente não é suportada: anote e pare.

**Criar:**

| Warehouse | Tipo | Configuração sugerida | Observação |
|---|---|---|---|
| `poc-rt` | **Real-Time** | Query size **Small**; Autoscaling máximo moderado (comece em torno de 100–200 DBUs/h e suba só se a página de monitoramento mostrar fila); Auto stop **5 min** | O máximo é teto de cobrança por hora. Não há default documentado: **confirmar no workspace** quantas DBUs cada tamanho consome |
| `poc-baseline` | Serverless SQL | Size **Medium**, clusters mín. 1 e **máx. 10**, Auto stop 5 min | Representa "o warehouse de hoje". Use o tamanho que o time usa de verdade. O máximo de clusters tem de permitir escalar, senão o baseline perde por falta de capacidade |
| `poc-writer` | Serverless SQL | Size Small, Auto stop 5 min | Gera dados (SQL), `OPTIMIZE`, escrita do teste de frescor |

Anote o **HTTP path** de cada um (aba *Connection details*): `/sql/1.0/warehouses/<id>`. Coloque no `.env`.
Dê "Can use" ao service principal nos três.

> A doc diz que o RT cobra o *mínimo* do query size enquanto estiver ligado. Mantenha o auto stop curto e
> **pare o `poc-rt` quando não estiver testando**.

### 5.2 Service principal e grants

1. Crie um service principal (ou use um existente de testes) e um OAuth secret. Coloque `DATABRICKS_CLIENT_ID`
   e `DATABRICKS_CLIENT_SECRET` no `.env`.
2. Depois de criar as tabelas (5.3), rode [`sql/00_grants.sql`](sql/00_grants.sql) trocando
   `<sp_application_id>`:

```bash
python run_sql.py sql/00_grants.sql --http-path "$WRITER_HTTP_PATH" \
    --catalog "$POC_CATALOG" --schema "$POC_SCHEMA" --set '<sp_application_id>='"$DATABRICKS_CLIENT_ID"
```

> Para rodar este passo e o 5.3 use **a sua identidade** (um shell separado com só `DATABRICKS_HOST` e
> `DATABRICKS_TOKEN`), não a do service principal, que só tem `SELECT`. Não deixe `DATABRICKS_TOKEN` e
> `DATABRICKS_CLIENT_ID` no mesmo ambiente: o SDK reclama de mais de um método de autenticação. Para a rampa, volte
> ao shell com as credenciais do service principal.

### 5.3 Dados sintéticos

O gerador ([`gen_data.py`](gen_data.py)) cria, em `<catalog>.<schema>`, tabelas gerenciadas com liquid
clustering e valores derivados de hash do id (reprodutível; datas relativas ao dia da execução):

| Tabela | Linhas (`--scale s`) | Uso |
|---|---|---|
| `dim_owner` | 500 | join pequeno |
| `dim_account` | 100.000 | lookup por chave |
| `fact_metric_daily` | ~45 milhões (100 mil contas × 90 dias × 5 métricas) | agregação filtrada |
| `fact_signal_history` | 2 milhões (4 versões × 5 atributos por conta) | leitura *as of* (intervalo de validade) |
| `account_rollup` | 100.000 | top-N, criada no passo seguinte |
| `freshness_probe` | vazia | teste de frescor |

Escalas: `xs` (2 mil contas, ~300 mil linhas de métrica: smoke), `s` (padrão), `m` (1 milhão de contas, ~450
milhões de linhas). Rode **em compute com Spark** (notebook serverless, cluster de job ou
`databricks-connect`), nunca no warehouse RT:

```bash
# opção 1: importe gen_data.py como notebook, defina POC_CATALOG / POC_SCHEMA / POC_SCALE na primeira
#          célula (os.environ[...] = "...") e execute tudo
# opção 2: da sua máquina, com databricks-connect (pip install databricks-connect)
python gen_data.py --catalog "$POC_CATALOG" --schema "$POC_SCHEMA" --scale xs   # smoke primeiro
python gen_data.py --catalog "$POC_CATALOG" --schema "$POC_SCHEMA" --scale s
```

Depois, no warehouse **serverless** (`poc-writer`): rollup e manutenção de layout (o RT não faz `OPTIMIZE`):

```bash
python run_sql.py sql/02_rollup.sql --http-path "$WRITER_HTTP_PATH" \
    --catalog "$POC_CATALOG" --schema "$POC_SCHEMA"
```

Verificação rápida (no SQL editor, serverless):

```sql
SELECT 'dim_account' t, count(*) n FROM <catalog>.<schema>.dim_account
UNION ALL SELECT 'fact_metric_daily', count(*) FROM <catalog>.<schema>.fact_metric_daily
UNION ALL SELECT 'fact_signal_history', count(*) FROM <catalog>.<schema>.fact_signal_history
UNION ALL SELECT 'account_rollup', count(*) FROM <catalog>.<schema>.account_rollup;
DESCRIBE DETAIL <catalog>.<schema>.fact_metric_daily;   -- confira numFiles e clusteringColumns
```

Se `CLUSTER BY` não for aceito, o schema não está em catálogo gerenciado com Delta recente: **confirmar no workspace**.

### 5.4 O conjunto de queries

[`sql/queries.sql`](sql/queries.sql) tem a carga que um brain gera no meio de uma conversa. Cada bloco declara
nome, peso, parâmetros e se é opcional.

| Query | Tipo | Peso | O que simula |
|---|---|---:|---|
| `q01_point_account` | lookup por chave | 30 | "quem é a conta X?" |
| `q02_recent_metrics` | filtro + `ORDER BY` + `LIMIT` | 20 | "últimos dias da conta X" |
| `q03_agg_window` | agregação filtrada | 15 | "total e média por métrica em 30 dias" |
| `q04_join_owner_metrics` | join pequeno (3 tabelas, 1 conta) | 10 | "conta + dono + métricas" |
| `q05_batch_lookup` | `IN (?,?,?,?,?)` | 10 | o agente busca 5 contas de uma vez |
| `q06_top_accounts` | top-N em tabela pré-agregada | 5 | "melhores contas da região/segmento" |
| `q07_as_of_signals` | leitura *as of* por intervalo de validade | 10 | "qual era o estágio em 15/11?" |
| `q08_delta_time_travel` | `VERSION AS OF` (opcional) | 5 | *time travel* nativo do Delta (**confirmar no workspace** se o RT aceita) |
| `q09_heavy_scan` | varredura sem filtro (opcional) | 1 | mostra o guardrail e por que carga pesada fica no serverless |

Os parâmetros imitam o uso real: 80% das consultas caem em 1% das contas ("contas quentes") e o resto na
cauda longa. Todas usam parâmetros ligados (`?`), `ORDER BY` com desempate (para comparar resultados entre
warehouses) e nada fora de ANSI.

### 5.5 Trocar os dados e as queries sintéticos pelos reais

Tudo isto roda dentro do workspace; nada real sai dele. Resultados que forem publicados fora devem ser
anonimizados.

1. **Descubra as consultas reais dos brains** no query history (substitua a identidade do agente):

```sql
SELECT regexp_replace(regexp_replace(statement_text, "'[^']*'", '?'), '\\b\\d+\\b', '?') AS shape,
       count(*)                                  AS n,
       percentile(total_duration_ms, 0.5)        AS p50_ms,
       percentile(total_duration_ms, 0.95)       AS p95_ms
FROM system.query.history
WHERE executed_by = '<agent_identity>'
  AND start_time >= current_date() - INTERVAL 7 DAY
  AND execution_status = 'FINISHED'
GROUP BY 1
ORDER BY n DESC
LIMIT 20;
```

2. Pegue as 5–10 formas mais frequentes. Ponha cada uma como bloco em `sql/queries.sql` com `?` no lugar dos
   valores e o peso proporcional a `n`. **Descarte** as que não rodam em poucos segundos num serverless: é a
   regra da própria doc ("confirme que rodam em alguns segundos num serverless SQL warehouse").
3. Troque as tabelas pelas reais. O RT lê tabelas gerenciadas, materialized views, streaming tables e metric
   views; **views comuns não estão listadas** (confirmar no workspace). Tabelas externas, federadas, Delta Sharing
   ou em default storage **não funcionam** no RT: se a carga real está nelas, a POC já mostra um custo de
   migração (um `CTAS` ou uma materialized view para uma tabela gerenciada).
4. Para parâmetros reais (ids existentes), adicione um gerador em `poc_common.ParamGen.gens`, por exemplo
   lendo uma amostra de ids de um CSV:

```python
# em poc_common.py, dentro de ParamGen.__init__
ids = [int(x) for x in open("sample_ids.csv").read().split()]   # amostra exportada do workspace
self.gens["account_id"] = lambda: [self.rng.choice(ids)]
```

5. Valide cada query em **ANSI**: casts de string para número que "funcionavam" antes viram erro. Use `CAST` explícito.
6. Rode a paridade (5.6) antes da rampa.

### 5.6 Smoke e paridade (mesmas respostas nos dois caminhos)

```bash
# 1 execução de cada query, por warehouse (rápido; pega erro de permissão, driver, ANSI)
python load_test.py run --label smoke_rt --http-path "$RT_HTTP_PATH" --kernel auto \
    --catalog "$POC_CATALOG" --schema "$POC_SCHEMA" --max-account-id 100000 \
    --steps 1 --step-seconds 20 --warmup-seconds 3

# mesmas respostas? (20 amostras por query, hash de linhas normalizadas)
python load_test.py parity --http-path-a "$RT_HTTP_PATH" --kernel-a auto \
    --http-path-b "$BASELINE_HTTP_PATH" --kernel-b off \
    --catalog "$POC_CATALOG" --schema "$POC_SCHEMA" --max-account-id 100000 --samples 20
```

Para `--max-account-id`, use o número de linhas de `dim_account` (100000 em `s`; 2000 em `xs`; 1000000 em `m`).

Erros comuns e o que significam (da própria doc):

| Erro | Causa | Ação |
|---|---|---|
| `KP001` | o driver falou Thrift com o RT | instale `databricks-sql-connector[kernel]>=4.9.0`; use `--kernel on` |
| `UNSUPPORTED_FEATURE` (0A000) | query usa algo que o RT não tem | reescreva ou mande para o serverless |
| `QUERY_RESOURCE_LIMIT_EXCEEDED` (53400) | guardrail estourado | filtre mais, projete menos colunas, pré-agregue |
| `QUERY_EXECUTION_TIMEOUT_EXCEEDED` | passou do statement timeout | otimize ou suba `--statement-timeout` (máx. 120 s) |
| 403 ao ler storage | firewall de storage bloqueando o serverless | liberar o compute serverless no firewall |

Se `--kernel off` falhar no baseline com credenciais de service principal, instale `databricks-sdk` (já em
`requirements.txt`) ou, para um teste rápido, use `DATABRICKS_TOKEN`.

**Passe se:** 0 divergências. Divergência quase sempre é tipo de coluna (ANSI) ou empate num `LIMIT`.

### 5.7 A rampa de concorrência (1 → 300)

A rampa é *closed loop*: cada thread manda a próxima query assim que a anterior volta. Concorrência 300 =
300 consultas em voo, o que é **muito mais** que 300 usuários conversando (cada conversa pausa entre perguntas).
O harness descarta os 10 s de aquecimento de cada degrau, mede 60 s, reaproveita as conexões entre degraus
e para a rampa se o erro passar de 25% (para não gastar dinheiro à toa).

```bash
python load_test.py run --label rt --http-path "$RT_HTTP_PATH" --kernel auto \
    --catalog "$POC_CATALOG" --schema "$POC_SCHEMA" --max-account-id 100000 \
    --steps 1,5,10,25,50,100,200,300 --step-seconds 60 --warmup-seconds 10
```

Saída: `results/run_rt_<data>/` com `raw.csv` (toda requisição), `summary.csv` (p50/p90/p95/p99/máx/média, QPS e
erros por degrau e por query) e `meta.json` (run id, janela UTC, versão do conector). No terminal aparecem
também o **run id** e a **janela UTC** — guarde, são a chave das queries de custo e latência do servidor.

Durante a rampa, deixe aberta a página de **monitoramento** do warehouse RT: se "queued queries" subir, o
máximo de autoscaling é o gargalo; suba, rode de novo e **registre** o valor usado. Cuidados:

- Confira a CPU da máquina do harness (`top`). Acima de ~70% o gargalo é o cliente: use máquina maior ou duas
  máquinas.
- `--result-cache off` (padrão) liga `use_cached_result=false` para que repetições das mesmas contas quentes não
  meçam o cache de resultados. Se o RT ignorar a configuração: **confirmar no workspace** comparando com
  `--result-cache on`.
- Se o conector reclamar de parâmetros ligados, rode com `--inline-params` (o conector escapa os valores).

### 5.8 Baseline: o caminho de hoje

Mesma carga, mesmo harness, mesmas tabelas, no serverless normal (Thrift). Se hoje existe um cache na frente
(Redis, banco de serving etc.), rode também uma segunda linha de base, `--label cache`, implementando um
`Backend` com a mesma interface `execute(sql, params)` em `load_test.py` (a classe `FakeBackend` mostra o
mínimo) e some o custo do cache e do pipeline que o alimenta na comparação — essa parte só você tem.

```bash
python load_test.py run --label baseline --http-path "$BASELINE_HTTP_PATH" --kernel off \
    --catalog "$POC_CATALOG" --schema "$POC_SCHEMA" --max-account-id 100000 \
    --steps 1,5,10,25,50,100,200,300 --step-seconds 60 --warmup-seconds 10
```

Se o baseline falhar ou ficar muito lento em concorrência alta, isso **é** resultado: anote a partir de qual
degrau e de qual erro. A rampa pára sozinha se o erro passar do limite; para ver o que acontece depois, use
`--abort-error-rate 1`.

Latência do servidor para o mesmo run (desconta rede e driver). Rode em serverless:

Cole [`sql/10_latency_from_history.sql`](sql/10_latency_from_history.sql) no SQL editor de um warehouse serverless:
ele usa os parâmetros `:run_id` (impresso pelo harness), `:rt_warehouse_id` e `:baseline_warehouse_id`, que viram campos
de parâmetro no editor. O texto `lrt_poc run=<run_id>` vem de um comentário que o harness
coloca em cada statement. A diferença entre o p50 do cliente e o
p50 do servidor é, grosso modo, a rede mais o driver: se for grande, o teste está medindo o caminho até a
Databricks, não o warehouse.

### 5.9 Custo por 1.000 consultas

Custo de warehouse é tempo ligado, não consulta. Por isso a comparação justa precisa de **carga sustentada e
igual nos dois lados**, cada um no seu warehouse dedicado, sem mais nada rodando:

1. Pare os dois warehouses e espere o auto stop. Anote a hora (UTC) de início.
2. Rode 30 minutos de carga constante em cada um (concorrência 100, ajustável ao seu pico esperado; o mesmo
   número nos dois):

```bash
python load_test.py run --label rt_cost       --http-path "$RT_HTTP_PATH"       --kernel auto \
    --catalog "$POC_CATALOG" --schema "$POC_SCHEMA" --max-account-id 100000 --steps 100 --step-seconds 1800 --warmup-seconds 60
python load_test.py run --label baseline_cost --http-path "$BASELINE_HTTP_PATH" --kernel off \
    --catalog "$POC_CATALOG" --schema "$POC_SCHEMA" --max-account-id 100000 --steps 100 --step-seconds 1800 --warmup-seconds 60
```

3. Deixe os dois pararem sozinhos. As linhas de `system.billing.usage` **podem demorar horas** para aparecer.
4. Rode [`sql/11_cost_per_1k.sql`](sql/11_cost_per_1k.sql) uma vez por warehouse (`:warehouse_id` = o id do HTTP path;
   `:start_ts`/`:end_ts` em UTC, de antes do início até depois do auto stop). A query junta
   `system.billing.usage` com `system.billing.list_prices` pelo `sku_name` (preço de lista; para a **razão** isso
   basta) e divide pelas consultas `FINISHED` com a tag do harness em `system.query.history`. Esperado:
   `billing_origin_product = LAKEHOUSE_REAL_TIME` no RT (documentado) e `SQL` no serverless (**confirmar no workspace**).
   Se a junção não devolver linhas, os comandos de diagnóstico estão no rodapé do arquivo.
5. Coloque os dois `usd_list_per_1k_queries` no avaliador (5.12).

Duas leituras adicionais, porque custo por consulta depende de ocupação: (a) o **custo/hora** de cada warehouse
(`DBUs ÷ horas ligado`), (b) o **QPS esperado em produção**. Um RT ocupado a 5% do tempo custa mais por consulta
que o serverless com auto stop; escreva o ponto de equilíbrio no relatório.

### 5.10 Frescor: quanto tempo até a leitura RT enxergar a escrita

A doc promete "alguns segundos" de atraso. O teste mede por tentativa: o escritor (serverless) confirma um
`INSERT` (ou um `UPDATE` que sobe `version`), o cronômetro começa quando o comando **retorna**, e o leitor RT
consulta a cada 100 ms até ver o valor. Um leitor de controle (o serverless normal) é medido na mesma tentativa.

```bash
python freshness_test.py --catalog "$POC_CATALOG" --schema "$POC_SCHEMA" \
    --writer-http-path "$WRITER_HTTP_PATH" --reader-http-path "$RT_HTTP_PATH" \
    --control-http-path "$BASELINE_HTTP_PATH" --mode insert --trials 30

python freshness_test.py ... --mode update --trials 30
```

Saída em `results/run_freshness_<modo>_<data>.json`. O valor inclui o intervalo de polling e uma ida e volta
de consulta: leia como **limite superior** (desconte o p50 do `q01` para uma estimativa mais justa). Teste
também **sob carga**: repita com uma rampa de concorrência 50 rodando em outro terminal, porque o atraso pode
mudar com o warehouse ocupado.

### 5.11 Governança no RT (opcional)

Para provar que "sem banco de serving" não perde a governança: aplique um *row filter* e um *column mask* em
`dim_account` ([`sql/03_governance.sql`](sql/03_governance.sql), no serverless, **depois** da rampa e da paridade) e rode
a mesma consulta com o service principal nos dois warehouses:

```sql
SELECT region, account_name FROM <catalog>.<schema>.dim_account WHERE account_id BETWEEN 1 AND 50;
```

Esperado nos dois: só `region = 'LATAM'` e `account_name = '***'`. Repita o `q01` para ver o custo de latência
das políticas.

### 5.12 Avaliar

```bash
python evaluate.py \
  --rt        results/run_rt_<data>/summary.csv \
  --baseline  results/run_baseline_<data>/summary.csv \
  --freshness results/run_freshness_insert_<data>.json \
  --cost-rt-per-1k <usd do RT> --cost-baseline-per-1k <usd do baseline> \
  --parity pass
```

Imprime a tabela PASS/FAIL de C1 a C7 e o veredito. Preencha [`results/TEMPLATE.md`](results/TEMPLATE.md) com os
números (a seção 7 abaixo é a mesma tabela).

---

## 6. Track B — skill "como usar estes dados" no Unity Catalog

Objetivo menor: publicar uma skill simples, governada, e ver um agente usá-la. Skill pronta em
[`skill/lakehouse-rt-poc-data-guide/`](skill/lakehouse-rt-poc-data-guide/SKILL.md): explica as tabelas, as regras de
query (filtrar por conta e data, sem `SELECT *`, parâmetros ligados), quando usar o RT e quando o serverless, e
como ler dados *as of*.

> O Genie não roda no warehouse RT (limitação documentada). Por isso o teste da skill é sobre a **qualidade do
> SQL que o agente escreve** e a **governança de quem pode usá-la**; o SQL gerado é depois executado no RT por um
> passo manual (`run_sql.py`), do jeito que a ferramenta de um agente faria.

### B.0 Habilitar e criar o schema de skills

1. Admin do workspace: *Previews* → **Unity Gateway skills in Genie**. Para compartilhar pelo Genie One, a doc pede
   também o preview **Enhanced Unity AI Gateway** no console da conta. **Confirmar no workspace** quais valem.
2. Crie um schema para skills em catálogo padrão com managed storage (a doc sugere um catálogo `skills` com um
   schema por domínio). Use algo como `<catalog>.poc_skills`.
3. Grants (como a seção 4.2): autor com `USE CATALOG`, `USE SCHEMA`, `CREATE VOLUME`.
4. Verifique: `databricks ai-gateway list-skills schemas/<catalog>.poc_skills --profile poc_owner` não pode dar erro.
   Se a criação falhar, causas documentadas: schema sem managed storage, catálogo federado, ou workspace com
   compliance security profile.

Instale as ferramentas:

```bash
databricks auth login --host "$DATABRICKS_HOST" --profile poc_owner          # CLI v1.20.0+
uv tool install git+https://github.com/databricks/unity-gateway             # Python 3.12+
ug configure --agents claude --workspace "$DATABRICKS_HOST"                  # troque 'claude' pelo seu agente
```

### B.1 Publicar (criar, subir, finalizar)

Três comandos documentados da CLI; a skill nasce **privada** e você é o dono:

```bash
SKILL=lakehouse_rt_poc_data_guide; SCHEMA_FQ=<catalog>.poc_skills
SRC=skill/lakehouse-rt-poc-data-guide

databricks ai-gateway create-skill "schemas/$SCHEMA_FQ" "$SKILL" \
    --json '{"comment": "POC: how to query the lakehouse_rt_poc tables"}' --profile poc_owner

# o caminho de storage troca os pontos por barras: /Skills/<catalog>/<schema>/<skill>/
P="dbfs:/Skills/$(echo $SCHEMA_FQ | tr . /)/$SKILL"
databricks fs mkdir "$P/reference" --profile poc_owner
databricks fs cp "$SRC/SKILL.md"            "$P/SKILL.md"            --overwrite --profile poc_owner
databricks fs cp "$SRC/reference/tables.md" "$P/reference/tables.md" --overwrite --profile poc_owner

databricks ai-gateway finalize-skill "skills/$SCHEMA_FQ.$SKILL" --profile poc_owner
databricks ai-gateway get-skill      "skills/$SCHEMA_FQ.$SKILL" --profile poc_owner   # description deve vir preenchida
```

Substitua `<catalog>` e `<schema>` no `SKILL.md` antes de subir **se** quiser nomes reais; ou deixe os
placeholders e a skill diz ao agente que o dono informa os nomes. Alternativa sem CLI: com `ug skills`
conectado a um agente, peça "publique a pasta X no schema Y usando o servidor MCP de skills" e revise os
comandos que ele devolver (o servidor não executa nada). **Passe se:** `get-skill` mostra `bundle_name` e
`description` do frontmatter.

### B.2 Conceder acesso e usar a skill num agente

```bash
databricks grants update skill "$SCHEMA_FQ.$SKILL" --profile poc_owner \
  --json '{"changes": [{"principal": "<user_b_or_group>", "add": ["READ_VOLUME"]}]}'
```

O usuário B também precisa de `USE CATALOG` e `USE SCHEMA` (ou um grupo que já tenha). Como B:

```bash
ug skills add --names "$SCHEMA_FQ.$SKILL"                      # baixa (cópia de um instante)
# ou, para carregar ao vivo e receber atualizações:
ug skills add --location "$SCHEMA_FQ" --via mcp
ug claude        # reinicie o agente depois de mudar a configuração
```

No Genie One: *Customizations → Skills*, tire o filtro "Owned by me", instale a skill (pode levar alguns minutos
para aparecer). Se o painel do Genie Code mostra a mesma lista: **confirmar no workspace**.

**Prompts de teste** (rode os 5 no agente com a skill ativa; `<N>` = um id existente):

1. "Quem é a conta `<N>` e quem é o dono dela?"
2. "Resuma as métricas dos últimos 14 dias da conta `<N>`."
3. "Qual era o estágio e a saúde da conta `<N>` há 45 dias?"
4. "Liste as 10 melhores contas `ent` da região `EMEA` por receita nos últimos 30 dias."
5. "Compare receita e sessões das contas `<N>`, `<M>` e `<K>` na última semana."

Para cada resposta, copie o SQL que o agente gerou e confira a lista: (a) usa só tabelas e colunas que existem; (b)
filtra `fact_metric_daily` por `account_id` **e** data; (c) sem `SELECT *`; (d) tem `ORDER BY` e `LIMIT` quando
pode devolver muitas linhas; (e) usa o intervalo de validade no prompt 3; (f) **roda sem erro** no RT:

```bash
python run_sql.py agent_query.sql --http-path "$RT_HTTP_PATH" --kernel auto \
    --catalog "$POC_CATALOG" --schema "$POC_SCHEMA"     # só SELECT; o RT não executa DDL
```

Faça o mesmo experimento **sem** a skill (controle) para ver se ela muda alguma coisa. **Passe se:** com a skill,
≥ 4 dos 5 SQLs cumprem a lista inteira e passam no RT.

### B.3 Quem não tem grant não pode usar

Com a identidade C (usuário ou service principal **sem** `READ VOLUME`; perfil `poc_nogrant` na CLI):

```bash
./skill_access_check.sh poc_owner   "$POC_CATALOG" poc_skills "$SKILL"   # esperado: tudo OK
./skill_access_check.sh poc_nogrant "$POC_CATALOG" poc_skills "$SKILL"   # esperado: tudo DENIED, 0 bytes
```

E pelo agente: como C, `ug skills add --names ...` deve falhar e "liste as skills em `<catalog>.poc_skills`" deve
devolver vazio ou erro. O script nunca imprime o conteúdo. A doc não descreve o texto do erro: pode vir
"permission denied" ou "não encontrado". **Passe se:** 0 bytes de conteúdo entregues e a skill não aparece na
listagem de C.

### B.4 Revogar

```bash
databricks grants update skill "$SCHEMA_FQ.$SKILL" --profile poc_owner \
  --json '{"changes": [{"principal": "<user_b_or_group>", "remove": ["READ_VOLUME"]}]}'
```

Cronometre até B passar a ser negado (`skill_access_check.sh` em loop a cada 30 s). A doc avisa que skills
compartilhadas "podem levar alguns minutos" para aparecer; para sumir, **confirmar no workspace**. Um agente com a
skill já baixada continua com a cópia local: isso é esperado e deve ser anotado.

### B.5 "Versão": atualizar e ver o consumidor receber

A doc não tem números de versão, então a versão aqui é o conteúdo. Mude no `SKILL.md` a linha `(version: v1)` para
`v2` e acrescente a regra: "Termine toda resposta com `Fonte: <tabela>, as_of=<timestamp>`". Suba de novo e
finalize de novo:

```bash
databricks fs cp "$SRC/SKILL.md" "$P/SKILL.md" --overwrite --profile poc_owner
databricks ai-gateway finalize-skill "skills/$SCHEMA_FQ.$SKILL" --profile poc_owner
```

Esperado: o consumidor com **schema ao vivo** (`--via mcp`) vê o v2 numa nova sessão; o que **baixou** continua no v1
até rodar `ug skills add ...` de novo. Teste: o mesmo prompt 1 deve passar a terminar com a linha "Fonte". **Passe
se:** o consumidor ao vivo recebe o v2 em ≤ 5 min e a cópia baixada continua v1.

### B.6 Auditoria

Procure os eventos de create, update, read e das mudanças de permissão nas system tables de audit (a doc diz que o
Unity Catalog registra essas operações; os `action_name` exatos **confirmar no workspace**):

```sql
SELECT event_time, user_identity.email, service_name, action_name, request_params
FROM system.access.audit
WHERE event_time >= current_timestamp() - INTERVAL 1 DAY
  AND service_name = 'unityCatalog'
  AND (lower(action_name) LIKE '%skill%' OR to_json(request_params) LIKE '%<skill_id>%')
ORDER BY event_time DESC;
```

As linhas de audit podem demorar para aparecer. **Passe se:** aparecem pelo menos a criação, uma leitura de B e a
mudança de grant (e a revogação), com o usuário certo.

### B.7 (Opcional) Instalar uma skill de um provedor no Marketplace

Para fechar o ciclo do post: Marketplace → procure listagens com skills (o post cita a NVIDIA como primeira
provedora) → abra → **pedir acesso** e aceitar os termos → a skill aparece num catálogo compartilhado
**somente leitura** "em instantes" → dê acesso ao catálogo ao seu time → *Customizations → Skills* no Genie One →
ligue. Precisa de `USE MARKETPLACE ASSETS` (padrão para todos, a menos que o admin tenha desligado). Se nenhuma
listagem com skill aparecer, é disponibilidade do Beta na sua região/conta: anote e siga.

---

## 7. Template de resultados

O arquivo completo, para copiar e preencher, é [`results/TEMPLATE.md`](results/TEMPLATE.md). Resumo da tabela
principal (rampa, lado a lado):

| Concorrência | RT QPS | RT p50 ms | RT p95 ms | RT p99 ms | RT erro % | Base QPS | Base p50 ms | Base p95 ms | Base p99 ms | Base erro % |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | | | | | | | | | | |
| 5 | | | | | | | | | | |
| 10 | | | | | | | | | | |
| 25 | | | | | | | | | | |
| 50 | | | | | | | | | | |
| 100 | | | | | | | | | | |
| 200 | | | | | | | | | | |
| 300 | | | | | | | | | | |

E o resumo de custo e frescor:

| Medida | RT | Baseline | Razão RT / baseline |
|---|---:|---:|---:|
| USD de lista por 1.000 consultas | | | |
| DBUs por 1.000 consultas | | | |
| Frescor p95 (insert / update), s | | — (controle: ) | — |

---

## 8. Critérios de sucesso e falha

Todos os números são do **lado do cliente** (incluem rede e driver), medidos com a mistura padrão do
`sql/queries.sql` e estão em `THRESHOLDS` no [`evaluate.py`](evaluate.py). Escolhi limiares **mais folgados** que os
números do fornecedor de propósito: o caso de cliente fala em médias de servidor (200–300 ms; lookups 50–60 ms),
e aqui queremos saber se é bom o bastante para uma conversa, não reproduzir um anúncio. Mude os números e o
código juntos se o seu SLA for outro.

### Track A

| # | Critério | Passa se | Falha se |
|---|---|---|---|
| C1 | Mistura em concorrência 50 | p95 ≤ **1.000 ms** (a doc fala em sub-segundo) **e** erro ≤ **0,5%** | acima |
| C2 | Lookup por chave (`q01`) em 50 | p50 ≤ **150 ms** e p95 ≤ **400 ms** | acima |
| C3 | Concorrência 300 | erro ≤ **1%**, p95 da mistura ≤ **2.000 ms** e QPS em 300 ≥ **80%** do melhor QPS da rampa (sem colapso) | acima, ou a rampa abortou antes de 300 |
| C4 | RT contra baseline | p95 do RT ≤ **50%** do p95 do baseline em 50 **e** em 300 (se o baseline falhar numa etapa, conta como vitória do RT e isso entra no relatório) | RT menos de 2× melhor |
| C5 | Custo | USD por 1.000 consultas do RT ≤ **50%** do baseline, sob a mesma carga sustentada de 30 min. *Meta esticada:* ≤ 20% (5×). O fornecedor diz ~14% (7×) | RT custa mais da metade |
| C6 | Frescor | p95 ≤ **10 s**, máximo ≤ **30 s**, **0** tentativas sem aparecer em 60 s (insert e update) | acima |
| C7 | Paridade | **100%** das amostras com resultado idêntico entre RT e baseline | qualquer divergência não explicada |
| C8 | Governança (opcional) | row filter e mask idênticos nos dois warehouses; `q01` p95 com políticas ≤ 1,5× o p95 sem políticas | política ignorada ou resultado diferente |

**Veredito do Track A** (é o que o `evaluate.py` imprime):

- **GO**: C1 a C7 passam. O caminho "sem banco de cache" está validado para a carga testada.
- **PARCIAL**: C1, C2, C6 e C7 passam, mas C3, C4 ou C5 falham. Serve até a concorrência/tipo de consulta que
  passou; o resto fica no caminho atual. Escreva o limite.
- **NO-GO**: C1, C2, C6 ou C7 falham. Não serve para o tempo da conversa ou muda a resposta.

### Track B

| # | Critério | Passa se | Falha se |
|---|---|---|---|
| B1 | Publicar | `finalize-skill` ok e `get-skill` mostra `description` | erro, ou description vazia |
| B2 | Qualidade | com a skill, ≥ **4 de 5** SQLs cumprem a lista (a–f) e passam no RT | menos de 4 |
| B3 | Sem grant | **0 bytes** de conteúdo para a identidade C e skill ausente da listagem dela | qualquer conteúdo entregue |
| B4 | Revogação | acesso negado em ≤ **5 min** após remover `READ VOLUME` | mais de 5 min |
| B5 | Versão | consumidor ao vivo vê o v2 em ≤ **5 min**; cópia baixada continua v1 | mais de 5 min, ou a cópia mudou sozinha |
| B6 | Audit | create, read e mudança de grant achados em `system.access.audit` (em até 24 h) | algum evento ausente |

**Veredito do Track B:** passa com B1, B2, B3 e B4; B5 e B6 são "bom ter" e entram como itens a confirmar.

---

## 9. Riscos e itens a confirmar

| Risco / dúvida | Por quê | Como checar ou mitigar |
|---|---|---|
| Beta: recurso pode não estar habilitado, mudar ou ter limites diferentes | A doc diz "em desenvolvimento ativo" e pede contato com o time de conta | 5.1 e B.0 primeiro; registre data e versão do que testou |
| Região não suportada | Exigência documentada, lista não conferida | 5.1: a opção Real-Time precisa aparecer |
| O cliente vira o gargalo | 300 threads de I/O num laptop medem o laptop | VM na região, 4+ vCPU, olhar CPU; comparar p50 cliente x servidor (`sql/10`) |
| Rede domina lookups de 50 ms | Latência do cliente até a Databricks soma ao servidor | Rodar de dentro da região; relatar também o p50 do servidor |
| Cache de resultado mascara o baseline (e talvez o RT) | Contas quentes repetem a mesma query | `--result-cache off` (padrão); comparar com `on`; confirmar que o RT respeita |
| Baseline mal dimensionado | Poucos clusters = perde por falta de capacidade | `max clusters` ≥ 10; use o tamanho que o time usa; documente |
| Custo por consulta depende de ocupação | Warehouse cobra por tempo ligado e o RT cobra o mínimo do query size | Carga sustentada de 30 min; calcular ponto de equilíbrio com o QPS real |
| Atraso do billing | `system.billing.usage` demora | Planejar o 5.9 com antecedência; janelas largas |
| Nomes de colunas das system tables | As queries seguem a doc e o uso comum; não pude rodar | Comandos de diagnóstico no rodapé de `sql/10` e `sql/11` (`DESCRIBE`, `LIMIT 5`) |
| Preço | Não está na doc do RT | Usar `list_prices`; refazer com o desconto contratado |
| Conexões por sessão | Limite de sessões simultâneas não documentado | Observar erros `CONNECTION`/429 no degrau 200–300 |
| Autenticação de 300 conexões | OAuth M2M pode limitar a emissão de tokens | Se aparecer 429 de token, abrir menos conexões por vez ou usar PAT só neste teste (**confirmar**) |
| Time travel no RT | Não está citado | Query `q08` opcional com `--include-optional --table-version <v>` |
| Views | Só tabelas gerenciadas, MVs, streaming tables e metric views são listadas | Se a carga real usa views comuns, testar isoladamente |
| Skills: previews na conta e no workspace | Duas páginas dizem coisas ligeiramente diferentes | B.0 |
| Skills: descoberta e erro de quem não tem grant | A doc não descreve o texto do erro | B.3 aceita "negado" ou "não encontrado", desde que 0 bytes |
| Marketplace: listagem com skill pode não existir na sua conta | É um Beta recém-anunciado | B.7 é opcional |
| Dados reais | O passo 5.5 usa dados da empresa | Rodar só no workspace; não publicar números sem anonimizar |
| Conclusão do fornecedor ≠ sua carga | Caso de cliente, 300–400 QPS contínuos, outro modelo de dados | Só vale o que o `evaluate.py` mostrar para a sua carga |

---

## 10. Limpeza

Faça nesta ordem; os warehouses são o que mais custa se esquecidos.

1. **Pare e apague os warehouses** (`poc-rt`, `poc-baseline`, `poc-writer`): UI *Compute → SQL warehouses*, ou
   `databricks warehouses delete <id> --profile poc_owner`. Confirme o histórico de billing nos dias seguintes.
2. **Dados:** rode [`sql/99_cleanup.sql`](sql/99_cleanup.sql) no serverless antes de apagar o warehouse de escrita
   (remove row filter, mask, funções e `DROP SCHEMA ... CASCADE`). Confira que o schema era só da POC.
3. **Skill:**
   ```bash
   databricks grants update skill "$SCHEMA_FQ.$SKILL" --profile poc_owner \
     --json '{"changes": [{"principal": "<user_b_or_group>", "remove": ["READ_VOLUME"]}]}'
   databricks ai-gateway delete-skill "skills/$SCHEMA_FQ.$SKILL" --profile poc_owner
   ug skills remove --names "$SCHEMA_FQ.$SKILL"          # copias baixadas (ug)
   ```
   (Uma skill que está em um share não pode ser apagada: remova-a do share antes.) Se criou o schema
   `poc_skills`, apague-o. Se instalou uma skill do Marketplace (B.7), remova o catálogo compartilhado pela UI.
4. **Identidades:** revogue grants do service principal, apague o OAuth secret (e o service principal, se foi criado
   só para isto), remova os perfis `poc_owner` e `poc_nogrant` do `~/.databrickscfg`.
5. **Máquina do harness:** `rm -rf results/run_* .env`, apague a VM; remova skills baixadas em `~/.claude/skills/` e
   `~/.agents/skills/` e, se não for mais usar, `uv tool uninstall unity-gateway`.
6. **Previews:** se não vai continuar, peça ao admin para desligar "Lakehouse RT" e "Unity Gateway skills in Genie".
7. Guarde só o `results/RESULTS_<data>.md` sanitizado (sem URLs de workspace, ids de warehouse ou nomes internos).

---

## 11. Arquivos desta pasta e referências

| Arquivo | Para quê |
|---|---|
| [`gen_data.py`](gen_data.py) | gerador PySpark dos dados sintéticos (escalas `xs`, `s`, `m`) |
| [`run_sql.py`](run_sql.py) | roda um `.sql` num warehouse, trocando `${CATALOG}` e `${SCHEMA}` |
| [`sql/queries.sql`](sql/queries.sql) | o conjunto de queries representativas |
| [`sql/00_grants.sql`](sql/00_grants.sql) · [`02_rollup.sql`](sql/02_rollup.sql) · [`03_governance.sql`](sql/03_governance.sql) | grants, rollup e layout, row filter e mask |
| [`sql/10_latency_from_history.sql`](sql/10_latency_from_history.sql) · [`11_cost_per_1k.sql`](sql/11_cost_per_1k.sql) | latência do servidor e custo por 1.000 consultas |
| [`sql/99_cleanup.sql`](sql/99_cleanup.sql) | remove os dados da POC |
| [`load_test.py`](load_test.py) | rampa de concorrência (`run`) e comparação de resultados (`parity`) |
| [`freshness_test.py`](freshness_test.py) | atraso entre escrita e leitura RT |
| [`evaluate.py`](evaluate.py) | aplica os critérios e dá o veredito |
| [`poc_common.py`](poc_common.py) | conexão, parâmetros, parser de queries |
| [`skill/lakehouse-rt-poc-data-guide/`](skill/lakehouse-rt-poc-data-guide/SKILL.md) · [`skill_access_check.sh`](skill_access_check.sh) | a skill e o teste de acesso |
| [`results/TEMPLATE.md`](results/TEMPLATE.md) | modelo de relatório |
| [`diagrams/`](diagrams/) | diagrama editável (`.excalidraw`), gerador e PNG |
| [`requirements.txt`](requirements.txt) · [`config.example.env`](config.example.env) | dependências e variáveis (sem segredos) |

Referências:

- Post do caso de cliente: <https://www.databricks.com/blog/aurasell-runs-millisecond-ai-sales-agents-lakehousert>
- Post das skills no Marketplace: <https://www.databricks.com/blog/make-your-agents-experts-databricks-marketplace-skills>
- Documentação Lakehouse//RT: <https://docs.databricks.com/aws/en/compute/sql-warehouse/real-time> e
  <https://docs.databricks.com/aws/en/compute/sql-warehouse/real-time-applications>
- Documentação das skills: <https://docs.databricks.com/aws/en/agents/uc-skills/> e
  <https://docs.databricks.com/aws/en/ai-gateway/govern-skills>
