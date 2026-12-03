"""Comparable lexical, dense and RRF retrieval over one caller-selected corpus.

The default lexical path has no model dependency. Dense retrieval is explicitly
opt-in and uses an already-installed local Ollama model; it never downloads a
model, contacts a paid embedding API or silently changes retrieval strategy.
"""
from collections import OrderedDict
import hashlib
import ipaddress
import json
import math
from pathlib import Path
from threading import RLock
import time
from urllib.parse import urlsplit

import httpx
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


EMBEDDING_MODEL = "embeddinggemma"
EMBEDDING_MODEL_SOURCE = "https://ollama.com/library/embeddinggemma"
EMBEDDING_PROMPT_SOURCE = "https://huggingface.co/google/embeddinggemma-300m"
_LEXICAL_INDEXES = OrderedDict()
_DENSE_INDEXES = OrderedDict()
_CACHE_LOCK = RLock()
_INDEX_LIMIT = 12


class EmbeddingUnavailable(RuntimeError):
    """A local embedding service is absent or returned an invalid result."""


def _normalize(vectors, expected_rows=None, expected_dimension=None):
    try:
        matrix = np.asarray(vectors, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise EmbeddingUnavailable("本地向量服务返回了无效数值") from exc
    if (matrix.ndim != 2 or matrix.shape[0] == 0 or matrix.shape[1] == 0
            or not np.isfinite(matrix).all()
            or (expected_rows is not None and matrix.shape[0] != expected_rows)
            or (expected_dimension is not None and matrix.shape[1] != expected_dimension)):
        raise EmbeddingUnavailable("本地向量服务返回的数量、维度或数值不一致")
    lengths = np.linalg.norm(matrix, axis=1, keepdims=True)
    if np.any(lengths <= 0):
        raise EmbeddingUnavailable("本地向量服务返回了零向量")
    return matrix / lengths


def _loopback_base(url):
    parts = urlsplit(url)
    try:
        hostname = parts.hostname
        local = hostname == "localhost" or ipaddress.ip_address(hostname).is_loopback
        port = parts.port
    except (ValueError, TypeError):
        local = False
        port = None
    if (parts.scheme not in {"http", "https"} or not local or parts.username
            or parts.password or parts.query or parts.fragment or parts.path not in {"", "/"}
            or port == 0):
        raise ValueError("向量实验只允许本机回环地址，不允许云端或含凭据的服务地址")
    return url.rstrip("/")


class OllamaEmbeddingProvider:
    """Local-only /api/embed adapter with bounded memory and optional disk cache.

    Model weights must already be installed. The model digest and retrieval
    prompt version are part of every cache key, so changing a model cannot
    silently reuse old vectors. Disk caches contain derived embeddings only;
    callers should place them under the ignored runtime directory.
    """
    def __init__(self, base_url="http://127.0.0.1:11434", model=EMBEDDING_MODEL,
                 *, timeout=120.0, batch_size=16, cache_size=4096, cache_dir=None,
                 cache_queries=True):
        self.base_url = _loopback_base(base_url)
        if (not isinstance(model, str) or not model.strip() or len(model) > 160
                or "cloud" in model.lower()):
            raise ValueError("请选择已安装的本地embedding模型，不能使用cloud模型")
        if not 1 <= batch_size <= 64 or not 1 <= cache_size <= 20000 or not 0 < timeout <= 600:
            raise ValueError("无效的向量批量、缓存或超时设置")
        self.model = model.strip()
        self.timeout = timeout
        self.batch_size = batch_size
        self.cache_size = cache_size
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.cache_queries = bool(cache_queries)
        self._digest = None
        self._dimension = None
        self._memory = OrderedDict()
        self._lock = RLock()
        self._stats = {"http_requests": 0, "embedding_requests": 0,
                       "embedded_texts": 0, "input_tokens": 0,
                       "server_duration_ms": 0.0, "memory_cache_hits": 0,
                       "disk_cache_hits": 0}

    def _request(self, method, endpoint, payload=None):
        self._stats["http_requests"] += 1
        try:
            with httpx.Client(timeout=self.timeout, trust_env=False, follow_redirects=False) as client:
                response = client.request(method, self.base_url + endpoint, json=payload)
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            # Do not echo service exceptions, headers, response bodies or config.
            raise EmbeddingUnavailable("本地向量服务未就绪或请求失败；不会自动调用付费服务") from exc

    def _resolve(self):
        if self._digest is not None:
            return
        response = self._request("GET", "/api/tags")
        models = response.get("models", [])
        if not isinstance(models, list):
            raise EmbeddingUnavailable("本地模型清单格式无效")
        names = {self.model, self.model + ":latest"}
        selected = next((item for item in models if isinstance(item, dict)
                         and item.get("name", item.get("model")) in names), None)
        if not selected or not isinstance(selected.get("digest"), str):
            raise EmbeddingUnavailable("本地embedding模型尚未安装；请先显式安装后再复测")
        self._digest = selected["digest"]

    @property
    def cache_identity(self):
        with self._lock:
            self._resolve()
            return "|".join((self.base_url, self.model, self._digest, "retrieval-prompts-v1"))

    def describe(self):
        with self._lock:
            self._resolve()
            return {"provider": "ollama-local", "model": self.model,
                    "model_digest": self._digest, "dimension": self._dimension,
                    "prompt_policy": "embeddinggemma-retrieval-v1" if "embeddinggemma" in self.model else "unprefixed",
                    "paid_model_calls": 0, "generation_model_calls": 0}

    def stats(self):
        with self._lock:
            return dict(self._stats)

    def _cache_key(self, text):
        return hashlib.sha256((self.cache_identity + "\n" + text).encode()).hexdigest()

    def _remember(self, key, vector):
        self._memory[key] = vector
        self._memory.move_to_end(key)
        while len(self._memory) > self.cache_size:
            self._memory.popitem(last=False)

    def _disk_get(self, key):
        if not self.cache_dir:
            return None
        path = self.cache_dir / (key + ".json")
        try:
            data = json.loads(path.read_text())
            if data.get("key") != key or data.get("model_digest") != self._digest:
                return None
            vector = _normalize([data["vector"]], 1, self._dimension)[0].tolist()
            self._dimension = len(vector)
            return vector
        except (OSError, ValueError, TypeError, KeyError, EmbeddingUnavailable):
            return None

    def _disk_put(self, key, vector):
        if not self.cache_dir:
            return
        self.cache_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self.cache_dir / (key + ".json")
        # A deterministic content key avoids exposing the original input in names.
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", dir=self.cache_dir, delete=False,
                                         prefix="embedding-", suffix=".tmp") as file:
            json.dump({"key": key, "model_digest": self._digest, "vector": vector}, file)
            temporary = Path(file.name)
        temporary.replace(path)

    def embed(self, texts):
        if not isinstance(texts, (list, tuple)) or not all(isinstance(t, str) and t.strip() for t in texts):
            raise ValueError("embedding输入必须为非空字符串列表")
        if not texts:
            return []
        if any(len(t) > 16000 for t in texts):
            raise ValueError("单个embedding文本过长，请先分块")
        with self._lock:
            self._resolve()
            keys = [self._cache_key(t) for t in texts]
            found = {}
            missing = OrderedDict()
            for key, text in zip(keys, texts):
                if key in found or key in missing:
                    continue
                if key in self._memory:
                    self._stats["memory_cache_hits"] += 1
                    self._memory.move_to_end(key)
                    found[key] = self._memory[key]
                else:
                    cached = self._disk_get(key)
                    if cached is not None:
                        self._stats["disk_cache_hits"] += 1
                        self._remember(key, cached)
                        found[key] = cached
                    else:
                        missing[key] = text
            pending = list(missing.items())
            for start in range(0, len(pending), self.batch_size):
                batch = pending[start:start + self.batch_size]
                self._stats["embedding_requests"] += 1
                data = self._request("POST", "/api/embed", {
                    "model": self.model, "input": [text for _, text in batch],
                    "truncate": False, "keep_alive": "10m"})
                vectors = _normalize(data.get("embeddings"), len(batch), self._dimension)
                self._dimension = int(vectors.shape[1])
                self._stats["embedded_texts"] += len(batch)
                self._stats["input_tokens"] += max(0, int(data.get("prompt_eval_count", 0)))
                self._stats["server_duration_ms"] += max(0, float(data.get("total_duration", 0)) / 1_000_000)
                for (key, _), vector in zip(batch, vectors):
                    vector = vector.tolist()
                    found[key] = vector
                    self._remember(key, vector)
                    self._disk_put(key, vector)
            return [found[key] for key in keys]

    def embed_documents(self, texts, titles=None):
        if titles is not None and len(titles) != len(texts):
            raise ValueError("标题和片段数量不一致")
        if "embeddinggemma" in self.model:
            titles = titles or ["none"] * len(texts)
            texts = ["title: " + (title or "none") + " | text: " + text
                     for title, text in zip(titles, texts)]
        return self.embed(texts)

    def embed_query(self, query):
        if "embeddinggemma" in self.model:
            query = "task: search result | query: " + query
        if not self.cache_queries:
            # Fair latency comparisons can keep document vectors warm while
            # forcing every method to pay the same real query-encoding cost.
            # This bypass neither deletes nor overwrites existing cache files.
            if not query.strip() or len(query) > 16000:
                raise ValueError("embedding问题为空或过长")
            with self._lock:
                self._resolve()
                self._stats["embedding_requests"] += 1
                data = self._request("POST", "/api/embed", {
                    "model": self.model, "input": [query], "truncate": False,
                    "keep_alive": "10m"})
                vector = _normalize(data.get("embeddings"), 1, self._dimension)[0]
                self._dimension = len(vector)
                self._stats["embedded_texts"] += 1
                self._stats["input_tokens"] += max(0, int(data.get("prompt_eval_count", 0)))
                self._stats["server_duration_ms"] += max(0, float(data.get("total_duration", 0)) / 1_000_000)
                return vector.tolist()
        return self.embed([query])[0]


def clear_retrieval_caches():
    with _CACHE_LOCK:
        _LEXICAL_INDEXES.clear()
        _DENSE_INDEXES.clear()


def _fingerprint(documents, indexed):
    rows = [{"document": doc, "indexed_text": text} for doc, text in zip(documents, indexed)]
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def _cached(cache, key):
    with _CACHE_LOCK:
        result = cache.get(key)
        if result is not None:
            cache.move_to_end(key)
        return result


def _save(cache, key, value):
    with _CACHE_LOCK:
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > _INDEX_LIMIT:
            cache.popitem(last=False)


def _matches(document, filters):
    for field, expected in (filters or {}).items():
        allowed = expected if isinstance(expected, (list, tuple, set)) else [expected]
        actual = document.get(field)
        if actual is None:
            return False
        values = actual if isinstance(actual, (list, tuple, set)) else [actual]
        if not any(value in allowed for value in values):
            return False
    return True


def warm_dense_index(documents, indexed_texts=None, *, embedder, filters=None):
    """Build an index explicitly so benchmarks can report cold indexing apart.

    This does not embed a query or call a generation model. The exact same
    content fingerprint/cache is consumed by ``rank_candidates`` afterwards.
    """
    started = time.perf_counter()
    documents = list(documents)
    indexed_texts = list(indexed_texts) if indexed_texts is not None else [d["text"] for d in documents]
    if len(indexed_texts) != len(documents):
        raise ValueError("检索片段和索引文本数量不一致")
    rows = [(d, t) for d, t in zip(documents, indexed_texts) if _matches(d, filters)]
    docs, indexed = [r[0] for r in rows], [r[1] for r in rows]
    corpus_sha = _fingerprint(docs, indexed)
    before = embedder.stats() if hasattr(embedder, "stats") else {}
    if docs:
        identity = getattr(embedder, "cache_identity", None)
        identity = identity if isinstance(identity, str) else type(embedder).__name__ + ":" + str(id(embedder))
        key = identity + ":" + corpus_sha
        matrix = _cached(_DENSE_INDEXES, key)
        hit = matrix is not None
        if matrix is None:
            titles = [str(d.get("title") or d.get("source") or "none") for d in docs]
            matrix = _normalize(embedder.embed_documents(indexed, titles=titles), len(docs))
            _save(_DENSE_INDEXES, key, matrix)
        dimension = int(matrix.shape[1])
    else:
        hit, dimension = False, None
    after = embedder.stats() if hasattr(embedder, "stats") else {}
    return {"corpus_sha256": corpus_sha, "candidate_count": len(docs),
            "dense_index_cache_hit": hit, "embedding_dimension": dimension,
            "index_build_latency_ms": round((time.perf_counter() - started) * 1000, 3),
            "embedding_requests": after.get("embedding_requests", 0) - before.get("embedding_requests", 0),
            "embedded_texts": after.get("embedded_texts", 0) - before.get("embedded_texts", 0),
            "embedding_input_tokens": after.get("input_tokens", 0) - before.get("input_tokens", 0),
            "embedding_provider": embedder.describe() if hasattr(embedder, "describe") else {"provider": "injected-test-encoder"},
            "paid_model_calls": 0, "generation_model_calls": 0}


def rank_candidates(question, documents, indexed_texts=None, *, mode="tfidf", embedder=None,
                    top_k=3, lexical_min_score=0.12, vector_min_score=0.0,
                    candidate_k=20, rrf_k=60, filters=None, lexical_score_fn=None,
                    allow_fallback=False):
    """Rank a shared corpus and return hits plus measured retrieval metadata.

    ``filters`` is an exact metadata allowlist (e.g. model/series/version). A
    missing required metadata field fails closed. Semantic retrieval never
    broadens the caller's scope. RRF fuses ranks, not incompatible raw scores.
    Vector thresholds are experimental configuration, not confidence values.
    """
    started = time.perf_counter()
    if mode not in {"tfidf", "vector", "hybrid"}:
        raise ValueError("未知检索方案")
    if not isinstance(question, str) or not question.strip() or len(question) > 16000:
        raise ValueError("检索问题为空或过长")
    if not isinstance(top_k, int) or not 0 <= top_k <= 100 or not 1 <= candidate_k <= 1000 or rrf_k < 1:
        raise ValueError("无效的检索数量或RRF设置")
    if not all(isinstance(v, (int, float)) and math.isfinite(v)
               for v in [lexical_min_score, vector_min_score, rrf_k]):
        raise ValueError("检索阈值必须是有限数值")
    documents = list(documents)
    indexed_texts = list(indexed_texts) if indexed_texts is not None else [d["text"] for d in documents]
    if len(indexed_texts) != len(documents):
        raise ValueError("检索片段和索引文本数量不一致")
    if len({doc.get("id") for doc in documents}) != len(documents) or any(not doc.get("id") for doc in documents):
        raise ValueError("检索片段ID必须唯一且非空")
    selected = [(doc, text) for doc, text in zip(documents, indexed_texts) if _matches(doc, filters)]
    docs = [row[0] for row in selected]
    indexed = [row[1] for row in selected]
    corpus_sha = _fingerprint(docs, indexed)
    metrics = {"requested_mode": mode, "actual_mode": mode, "candidate_count": len(docs),
               "excluded_by_filter": len(documents) - len(docs), "corpus_sha256": corpus_sha,
               "lexical_min_score": lexical_min_score, "vector_min_score": vector_min_score,
               "candidate_k": candidate_k, "rrf_k": rrf_k,
               "embedding_provider": None, "embedding_dimension": None,
               "embedding_requests": 0, "embedded_texts": 0, "embedding_input_tokens": 0,
               "embedding_http_requests": 0,
               "paid_model_calls": 0, "generation_model_calls": 0,
               "dense_index_cache_hit": False, "fallback": False}
    if not docs or top_k == 0:
        metrics["retrieval_latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
        return {"hits": [], "metrics": metrics}
    lexical = None
    vector = None
    if mode in {"tfidf", "hybrid"}:
        try:
            if lexical_score_fn:
                lexical = np.asarray(lexical_score_fn(docs, indexed, question), dtype=float)
            else:
                cached = _cached(_LEXICAL_INDEXES, corpus_sha)
                if cached is None:
                    vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(2, 3))
                    cached = vectorizer, vectorizer.fit_transform(indexed)
                    _save(_LEXICAL_INDEXES, corpus_sha, cached)
                vectorizer, matrix = cached
                lexical = cosine_similarity(vectorizer.transform([question]), matrix)[0]
        except ValueError:
            lexical = np.zeros(len(docs))
        if lexical.shape != (len(docs),) or not np.isfinite(lexical).all():
            raise ValueError("词法评分数量或数值无效")
    if mode in {"vector", "hybrid"}:
        if embedder is None:
            raise EmbeddingUnavailable("向量方案需要显式配置本机embedding服务")
        before = embedder.stats() if hasattr(embedder, "stats") else {}
        try:
            identity = getattr(embedder, "cache_identity", None)
            identity = identity if isinstance(identity, str) else type(embedder).__name__ + ":" + str(id(embedder))
            key = identity + ":" + corpus_sha
            matrix = _cached(_DENSE_INDEXES, key)
            metrics["dense_index_cache_hit"] = matrix is not None
            if matrix is None:
                titles = [str(d.get("title") or d.get("source") or "none") for d in docs]
                matrix = _normalize(embedder.embed_documents(indexed, titles=titles), len(docs))
                _save(_DENSE_INDEXES, key, matrix)
            query_vector = _normalize([embedder.embed_query(question)], 1, matrix.shape[1])[0]
            vector = matrix @ query_vector
            metrics["embedding_dimension"] = int(matrix.shape[1])
            metrics["embedding_provider"] = embedder.describe() if hasattr(embedder, "describe") else {"provider": "injected-test-encoder"}
        except EmbeddingUnavailable as exc:
            if not allow_fallback:
                raise
            fallback = rank_candidates(question, docs, indexed, mode="tfidf", top_k=top_k,
                                       lexical_min_score=lexical_min_score, lexical_score_fn=lexical_score_fn)
            fallback["metrics"].update(requested_mode=mode, actual_mode="tfidf", fallback=True,
                                       fallback_reason=type(exc).__name__)
            after = embedder.stats() if hasattr(embedder, "stats") else {}
            fallback["metrics"].update(
                embedding_requests=after.get("embedding_requests", 0) - before.get("embedding_requests", 0),
                embedding_http_requests=after.get("http_requests", 0) - before.get("http_requests", 0),
                embedded_texts=after.get("embedded_texts", 0) - before.get("embedded_texts", 0),
                embedding_input_tokens=after.get("input_tokens", 0) - before.get("input_tokens", 0))
            fallback["metrics"]["retrieval_latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
            return fallback
        after = embedder.stats() if hasattr(embedder, "stats") else {}
        metrics["embedding_requests"] = after.get("embedding_requests", 0) - before.get("embedding_requests", 0)
        metrics["embedded_texts"] = after.get("embedded_texts", 0) - before.get("embedded_texts", 0)
        metrics["embedding_input_tokens"] = after.get("input_tokens", 0) - before.get("input_tokens", 0)
        metrics["embedding_http_requests"] = after.get("http_requests", 0) - before.get("http_requests", 0)
    lexical_order = sorted((i for i in range(len(docs)) if lexical is not None and lexical[i] >= lexical_min_score),
                           key=lambda i: -float(lexical[i]))
    vector_order = sorted((i for i in range(len(docs)) if vector is not None and vector[i] >= vector_min_score),
                          key=lambda i: -float(vector[i]))
    lexical_ranks = {index: rank for rank, index in enumerate(lexical_order[:candidate_k], 1)}
    vector_ranks = {index: rank for rank, index in enumerate(vector_order[:candidate_k], 1)}
    if mode == "tfidf":
        order = lexical_order[:top_k]
        final_scores = {i: float(lexical[i]) for i in order}
    elif mode == "vector":
        order = vector_order[:top_k]
        final_scores = {i: float(vector[i]) for i in order}
    else:
        final_scores = {i: (1.0 / (rrf_k + lexical_ranks[i]) if i in lexical_ranks else 0.0)
                       + (1.0 / (rrf_k + vector_ranks[i]) if i in vector_ranks else 0.0)
                       for i in set(lexical_ranks) | set(vector_ranks)}
        order = sorted(final_scores, key=lambda i: (-final_scores[i], i))[:top_k]
    hits = [{**docs[i], "score": round(final_scores[i], 6),
             "retrieval_scores": {"tfidf": round(float(lexical[i]), 6) if lexical is not None else None,
                                  "vector": round(float(vector[i]), 6) if vector is not None else None},
             "retrieval_ranks": {"tfidf": lexical_ranks.get(i), "vector": vector_ranks.get(i)}} for i in order]
    metrics["returned_count"] = len(hits)
    metrics["retrieval_latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
    return {"hits": hits, "metrics": metrics}
