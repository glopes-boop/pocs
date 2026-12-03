# Databricks notebook source
# MAGIC %md
# MAGIC Creates a Delta Sync index over cwt_chunks (hybrid search: vector + keyword, with doc_id filters).
# MAGIC **Confirm in your workspace**: endpoint type, embedding endpoint name, and the product/SDK naming
# MAGIC (Vector Search / AI Search). The names below follow the databricks-vectorsearch SDK.

# COMMAND ----------
# %pip install databricks-vectorsearch   (then restart the Python process)
from databricks.vector_search.client import VectorSearchClient
CATALOG, SCHEMA = "<CATALOG>", "<SCHEMA>"
ENDPOINT = "<VS_ENDPOINT>"                 # an existing endpoint, or create one (see below)
EMBED_ENDPOINT = "<EMBEDDING_ENDPOINT>"    # a Foundation Model embedding endpoint available in your workspace
INDEX = f"{CATALOG}.{SCHEMA}.cwt_chunks_idx"

vsc = VectorSearchClient()
# vsc.create_endpoint(name=ENDPOINT, endpoint_type="STANDARD")   # only if you do not have one; wait until ONLINE
vsc.create_delta_sync_index(
    endpoint_name=ENDPOINT, index_name=INDEX, source_table_name=f"{CATALOG}.{SCHEMA}.cwt_chunks",
    pipeline_type="TRIGGERED", primary_key="chunk_id", embedding_source_column="chunk_text",
    embedding_model_endpoint_name=EMBED_ENDPOINT)

# COMMAND ----------
# Wait until ONLINE, then smoke-test hybrid search with a doc filter (the SQL WHERE of the lakehouse):
idx = vsc.get_index(endpoint_name=ENDPOINT, index_name=INDEX)
idx.sync()
print(idx.similarity_search(query_text="how long are quarantined rows kept", columns=["chunk_id", "doc_id"],
                            num_results=3, query_type="HYBRID", filters={"topic": ["quality"]}))
# Use it from the local scripts: export CWT_VS_INDEX="<VS_ENDPOINT>::<CATALOG>.<SCHEMA>.cwt_chunks_idx"
