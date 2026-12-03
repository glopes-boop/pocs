"""OpenAI-compatible chat/embeddings client (stdlib only), disk cache, usage counters and a mock backend.

Environment
  LLM_BASE_URL   e.g. http://localhost:8080/v1 (llama.cpp, vLLM, Ollama) or https://<workspace>/serving-endpoints
  LLM_API_KEY    bearer token (any string for local servers)
  LLM_MODEL      model / endpoint name
  JUDGE_*        same three, optional, for a judge from a different model (falls back to LLM_*)
  EMBED_*        same three, optional; without them a hashed bag-of-words vector stands in for embeddings
  LLM_BACKEND    "mock" forces the deterministic offline backend (plumbing tests only, numbers are meaningless)
  CWT_CACHE_DIR  response cache folder (default .cache); CWT_NO_CACHE=1 disables it
"""
import hashlib
import json
import math
import os
import re
import time
import urllib.error
import urllib.request
from typing import Dict, List, Optional

from .text import tokenize

STATS: Dict[str, int] = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cache_hits": 0}


def snapshot() -> Dict[str, int]:
    return dict(STATS)


def diff(a: Dict[str, int], b: Dict[str, int]) -> Dict[str, int]:
    return {k: b[k] - a[k] for k in b}


def _cache_path(key: str) -> str:
    d = os.getenv("CWT_CACHE_DIR", ".cache")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, key + ".json")


def _post(url: str, key: str, payload: dict, timeout: int = 600) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            last = RuntimeError(f"HTTP {e.code}: {e.read()[:300]!r}")
            if e.code not in (429, 500, 502, 503, 504):
                break
        except Exception as e:  # network blips
            last = e
        time.sleep(2 ** attempt)
    raise RuntimeError(f"LLM request failed: {last}")


def _cfg(prefix: str):
    base = os.getenv(f"{prefix}_BASE_URL") or (os.getenv("LLM_BASE_URL") if prefix == "JUDGE" else None)
    key = os.getenv(f"{prefix}_API_KEY") or os.getenv("LLM_API_KEY") or "none"
    model = os.getenv(f"{prefix}_MODEL") or os.getenv("LLM_MODEL") or "default"
    return (base.rstrip("/") if base else None), key, model


def backend() -> str:
    if os.getenv("LLM_BACKEND") == "mock" or not os.getenv("LLM_BASE_URL"):
        return "mock"
    return "openai"


def chat(task: str, system: str, user: str, json_mode: bool = False, max_tokens: int = 700,
         temperature: float = 0.0, judge: bool = False) -> str:
    """One chat completion. `task` names the step (used by the cache, the logs and the mock)."""
    STATS["calls"] += 1
    if backend() == "mock":
        from .mock import respond
        out = respond(task, system, user)
        STATS["prompt_tokens"] += len(tokenize(system + user))
        STATS["completion_tokens"] += len(tokenize(out))
        return out
    base, key, model = _cfg("JUDGE" if judge else "LLM")
    payload = {"model": model, "temperature": temperature, "max_tokens": max_tokens,
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    ck = hashlib.sha256(json.dumps([base, payload], sort_keys=True).encode()).hexdigest()[:40]
    path = _cache_path(ck)
    if os.getenv("CWT_NO_CACHE") != "1" and os.path.exists(path):
        c = json.load(open(path))
        STATS["cache_hits"] += 1
        STATS["prompt_tokens"] += c["pt"]
        STATS["completion_tokens"] += c["ct"]
        return c["text"]
    r = _post(base + "/chat/completions", key, payload)
    text = r["choices"][0]["message"]["content"] or ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()  # reasoning models
    u = r.get("usage", {})
    pt, ct = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
    STATS["prompt_tokens"] += pt
    STATS["completion_tokens"] += ct
    if os.getenv("CWT_NO_CACHE") != "1":
        json.dump({"text": text, "pt": pt, "ct": ct}, open(path, "w"))
    return text


# ------------------------------------------------------------------ embeddings
_EMB_CACHE: Dict[str, List[float]] = {}


def _hash_vec(text: str, dim: int = 512) -> List[float]:
    v = [0.0] * dim
    toks = tokenize(text)
    for t in toks + [a + "_" + b for a, b in zip(toks, toks[1:])]:
        h = int(hashlib.md5(t.encode()).hexdigest(), 16)
        v[h % dim] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def embed_texts(texts: List[str]) -> List[List[float]]:
    base, key, model = _cfg("EMBED")
    if not base:
        return [_hash_vec(t) for t in texts]  # lexical stand-in: set EMBED_BASE_URL for real embeddings
    out: List[Optional[List[float]]] = [None] * len(texts)
    todo = []
    for i, t in enumerate(texts):
        ck = hashlib.sha256((model + t).encode()).hexdigest()
        if ck in _EMB_CACHE:
            out[i] = _EMB_CACHE[ck]
        else:
            todo.append(i)
    for s in range(0, len(todo), 16):
        batch = todo[s:s + 16]
        r = _post(base + "/embeddings", key, {"model": model, "input": [texts[i][:6000] for i in batch]})
        for i, d in zip(batch, sorted(r["data"], key=lambda d: d["index"])):
            v = d["embedding"]
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            v = [x / n for x in v]
            _EMB_CACHE[hashlib.sha256((model + texts[i]).encode()).hexdigest()] = v
            out[i] = v
    return out  # type: ignore


def cosine(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
