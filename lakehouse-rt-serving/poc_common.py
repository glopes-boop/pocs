"""Shared helpers: environment/auth handling, query-file parsing, parameter generators, connections."""
import datetime as dt
import os
import random
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

# Keep in sync with gen_data.py
REGIONS = ["LATAM", "NA", "EMEA", "APAC"]
SEGMENTS = ["smb", "mid", "ent"]


# --------------------------------------------------------------------------- environment
def server_hostname() -> str:
    """DATABRICKS_SERVER_HOSTNAME, or the host part of DATABRICKS_HOST."""
    host = os.getenv("DATABRICKS_SERVER_HOSTNAME") or os.getenv("DATABRICKS_HOST") or ""
    host = re.sub(r"^https?://", "", host).rstrip("/")
    if not host:
        raise SystemExit("Set DATABRICKS_HOST (or DATABRICKS_SERVER_HOSTNAME) in the environment.")
    return host


def auth_kwargs(kernel: Optional[bool]) -> Dict[str, Any]:
    """OAuth M2M (service principal) if DATABRICKS_CLIENT_ID/SECRET are set, else DATABRICKS_TOKEN.

    Service principal is what the RT docs recommend for applications and agents.
    """
    cid, secret = os.getenv("DATABRICKS_CLIENT_ID"), os.getenv("DATABRICKS_CLIENT_SECRET")
    token = os.getenv("DATABRICKS_TOKEN")
    if cid and secret:
        if kernel:  # documented for the kernel (Statement Execution API) path
            return {"oauth_client_id": cid, "oauth_client_secret": secret}
        from databricks.sdk.core import Config, oauth_service_principal  # lazy: only on Thrift path

        host = "https://" + server_hostname()
        cfg = Config(host=host, client_id=cid, client_secret=secret)
        return {"credentials_provider": lambda: oauth_service_principal(cfg)}
    if token:
        return {"access_token": token}
    raise SystemExit("Set DATABRICKS_CLIENT_ID + DATABRICKS_CLIENT_SECRET (preferred) or DATABRICKS_TOKEN.")


def connect(http_path: str, kernel: str = "auto", statement_timeout_s: int = 30, extra: Optional[dict] = None,
            session_conf: Optional[Dict[str, str]] = None):
    """Open a databricks-sql-connector connection.

    kernel: 'on'  -> use_kernel=True  (Statement Execution API path; required for RT on connector < 4.9)
            'off' -> use_kernel=False (Thrift; the classic path for a normal serverless/pro warehouse)
            'auto'-> let the connector decide (4.9.0+ detects Lakehouse//RT by itself)
    """
    from databricks import sql  # lazy import so --backend fake works without the package

    kw: Dict[str, Any] = dict(
        server_hostname=server_hostname(),
        http_path=http_path,
        session_configuration={"STATEMENT_TIMEOUT": str(statement_timeout_s), **(session_conf or {})},
    )
    k = {"on": True, "off": False, "auto": None}[kernel]
    kw.update(auth_kwargs(k))
    if k is not None:
        kw["use_kernel"] = k
    if extra:
        kw.update(extra)
    return sql.connect(**kw)


# --------------------------------------------------------------------------- query file
@dataclass
class Query:
    name: str
    weight: int
    params: List[str]
    optional: bool
    sql: str
    n_markers: int = field(init=False)

    def __post_init__(self):
        self.n_markers = self.sql.count("?")


def parse_queries(path: str, catalog: str, schema: str, table_version: Optional[int] = None) -> List[Query]:
    text = open(path, encoding="utf-8").read()
    blocks = re.split(r"(?m)^-- name:\s*", text)[1:]
    out: List[Query] = []
    for b in blocks:
        lines = b.splitlines()
        name = lines[0].strip()
        meta = {"weight": "1", "params": "", "optional": "false"}
        body: List[str] = []
        for ln in lines[1:]:
            m = re.match(r"--\s*(weight|params|optional):\s*(.*)$", ln)
            if m:
                meta[m.group(1)] = m.group(2).strip()
            elif ln.strip().startswith("--") or not ln.strip():
                continue
            else:
                body.append(ln)
        sql = "\n".join(body).strip().rstrip(";")
        sql = sql.replace("${CATALOG}", catalog).replace("${SCHEMA}", schema)
        if "{table_version}" in sql:
            if table_version is None:
                continue  # cannot run without a version
            sql = sql.replace("{table_version}", str(int(table_version)))
        out.append(Query(
            name=name,
            weight=int(meta["weight"]),
            params=[p.strip() for p in meta["params"].split(",") if p.strip()],
            optional=meta["optional"].lower() == "true",
            sql=sql,
        ))
    return out


# --------------------------------------------------------------------------- parameters
class ParamGen:
    """Generates realistic parameters: agents hit a hot set of accounts much more than the long tail."""

    def __init__(self, seed: int, max_account_id: int, hot_fraction: float = 0.01, hot_share: float = 0.8,
                 as_of_days_back: int = 90):
        self.rng = random.Random(seed)
        self.max_id = max_account_id
        self.hot_n = max(1, int(max_account_id * hot_fraction))
        self.hot_share = hot_share
        self.today = dt.date.today()
        self.as_of_days_back = as_of_days_back
        self.gens: Dict[str, Callable[[], list]] = {
            "account_id": lambda: [self._account()],
            "account_ids5": lambda: [self._account() for _ in range(5)],
            "since_date": lambda: [self.today - dt.timedelta(days=self.rng.randint(7, 30))],
            "date_from": lambda: [self.today - dt.timedelta(days=30)],
            "date_to": lambda: [self.today],
            "region": lambda: [self.rng.choice(REGIONS)],
            "segment": lambda: [self.rng.choice(SEGMENTS)],
            "as_of_ts": lambda: [self._as_of()],
        }
        self._as_of_cache: Optional[dt.datetime] = None

    def _account(self) -> int:
        if self.rng.random() < self.hot_share:
            return self.rng.randint(1, self.hot_n)
        return self.rng.randint(1, self.max_id)

    def _as_of(self) -> dt.datetime:
        return dt.datetime.now() - dt.timedelta(days=self.rng.randint(1, self.as_of_days_back),
                                                hours=self.rng.randint(0, 23))

    def for_query(self, q: Query) -> list:
        # as_of_ts appears twice in q07 and must be the SAME instant both times
        cache: Dict[str, list] = {}
        vals: list = []
        for p in q.params:
            if p == "as_of_ts" and "as_of_ts" in cache:
                vals.extend(cache[p])
                continue
            v = self.gens[p]()
            cache[p] = v
            vals.extend(v)
        return vals


def weighted_choice(rng: random.Random, queries: List[Query]) -> Query:
    total = sum(q.weight for q in queries)
    r = rng.uniform(0, total)
    acc = 0.0
    for q in queries:
        acc += q.weight
        if r <= acc:
            return q
    return queries[-1]


def percentile(sorted_vals: List[float], p: float) -> float:
    """Nearest-rank percentile on an already sorted list (p in 0..100)."""
    if not sorted_vals:
        return float("nan")
    k = max(0, min(len(sorted_vals) - 1, int(round(p / 100.0 * len(sorted_vals) + 0.5)) - 1))
    return sorted_vals[k]


def classify_error(msg: str) -> str:
    m = msg or ""
    for key in ("QUERY_RESOURCE_LIMIT_EXCEEDED", "QUERY_EXECUTION_TIMEOUT_EXCEEDED", "KP001", "UNSUPPORTED_FEATURE",
                "PERMISSION_DENIED", "INSUFFICIENT_PERMISSIONS", "TABLE_OR_VIEW_NOT_FOUND", "429", "403", "503", "502"):
        if key in m:
            return key
    low = m.lower()
    if "timeout" in low or "timed out" in low:
        return "TIMEOUT"
    if "connection" in low or "session" in low:
        return "CONNECTION"
    return "OTHER"
