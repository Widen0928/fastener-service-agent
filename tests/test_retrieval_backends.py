"""Retrieval contracts; injected vectors test mechanics, not model quality."""
import copy
import json
import tempfile
import unittest
from unittest.mock import patch

import httpx

from retrieval_backends import (EmbeddingUnavailable, OllamaEmbeddingProvider,
                                clear_retrieval_caches, rank_candidates, warm_dense_index)


class InjectedEncoder:
    def __init__(self, vectors, query=(1.0, 0.0)):
        self.vectors = vectors
        self.query = query
        self.document_calls = 0
        self.query_calls = 0

    def embed_documents(self, texts, titles=None):
        self.document_calls += 1
        return [self.vectors[text] for text in texts]

    def embed_query(self, query):
        self.query_calls += 1
        return self.query


class RankingTests(unittest.TestCase):
    def setUp(self):
        clear_retrieval_caches()
        self.docs = [
            {"id": "lfu-a", "source": "LFU-manual", "page": 1,
             "model": "PRESS", "series": "LFU", "version": "A", "text": "电机启动故障"},
            {"id": "lfn-b", "source": "LFN-manual", "page": 2,
             "model": "PRESS", "series": "LFN", "version": "A", "text": "马达无法运转"},
            {"id": "lfu-b", "source": "LFU-manual", "page": 3,
             "model": "PRESS", "series": "LFU", "version": "B", "text": "电机不工作"}]

    def encoder(self):
        return InjectedEncoder({"电机启动故障": [0.6, 0.8], "马达无法运转": [1.0, 0.0],
                                "电机不工作": [0.8, 0.6]})

    def test_tfidf_preserves_callback_scores_and_document_identity(self):
        before = copy.deepcopy(self.docs)
        calls = []

        def lexical(docs, texts, question):
            calls.append((docs, texts, question))
            return [0.7, 0.1, 0.4]

        result = rank_candidates("电机", self.docs, lexical_score_fn=lexical)
        self.assertEqual([d["id"] for d in result["hits"]], ["lfu-a", "lfu-b"])
        self.assertEqual(result["hits"][0]["score"], 0.7)
        self.assertEqual(calls[0][2], "电机")
        self.assertEqual(self.docs, before)
        self.assertEqual(result["metrics"]["paid_model_calls"], 0)
        self.assertEqual(result["metrics"]["embedding_requests"], 0)

    def test_real_lexical_algorithm_matches_terms_without_an_encoder(self):
        result = rank_candidates("电机启动故障", self.docs, top_k=1)
        self.assertEqual(result["hits"][0]["id"], "lfu-a")

    def test_vector_orders_by_normalized_similarity_not_lexical_score(self):
        result = rank_candidates("含义不同的查询", self.docs, mode="vector", embedder=self.encoder())
        self.assertEqual([d["id"] for d in result["hits"]], ["lfn-b", "lfu-b", "lfu-a"])
        self.assertEqual(result["metrics"]["embedding_dimension"], 2)
        self.assertEqual(result["hits"][0]["retrieval_scores"]["tfidf"], None)

    def test_model_series_version_constraints_apply_to_all_strategies(self):
        for mode in ["tfidf", "vector", "hybrid"]:
            with self.subTest(mode=mode):
                result = rank_candidates("电机", self.docs, mode=mode, embedder=self.encoder(),
                                         filters={"model": "PRESS", "series": ["LFU"], "version": "A"},
                                         lexical_score_fn=lambda docs, indexed, question: [1.0] * len(docs))
                self.assertEqual([h["id"] for h in result["hits"]], ["lfu-a"])
                self.assertEqual(result["metrics"]["excluded_by_filter"], 2)
        result = rank_candidates("电机", self.docs, mode="vector", filters={"version": "missing"})
        self.assertEqual(result["hits"], [])

    def test_hybrid_uses_rrf_ranks_not_sum_of_unrelated_scores(self):
        result = rank_candidates("电机", self.docs, mode="hybrid", embedder=self.encoder(),
                                 lexical_score_fn=lambda *args: [0.9, 0.2, 0.1], candidate_k=2)
        rows = {row["id"]: row for row in result["hits"]}
        self.assertAlmostEqual(rows["lfn-b"]["score"], 1 / 62 + 1 / 61, places=6)
        self.assertAlmostEqual(rows["lfu-a"]["score"], 1 / 61, places=6)
        self.assertEqual(result["hits"][0]["id"], "lfn-b")

    def test_corpus_cache_reuses_index_but_invalidates_on_changed_content(self):
        encoder = self.encoder()
        cold = warm_dense_index(self.docs, embedder=encoder)
        result = rank_candidates("电机", self.docs, mode="vector", embedder=encoder)
        self.assertTrue(result["metrics"]["dense_index_cache_hit"])
        self.assertEqual(encoder.document_calls, 1)
        changed = copy.deepcopy(self.docs)
        changed[0]["text"] = "新的故障资料"
        encoder.vectors["新的故障资料"] = [1, 1]
        refreshed = warm_dense_index(changed, embedder=encoder)
        self.assertFalse(refreshed["dense_index_cache_hit"])
        self.assertNotEqual(cold["corpus_sha256"], refreshed["corpus_sha256"])
        self.assertEqual(encoder.document_calls, 2)

    def test_empty_corpus_and_zero_top_k_do_not_call_embeddings(self):
        encoder = self.encoder()
        self.assertEqual(rank_candidates("问题", [], mode="vector")["hits"], [])
        self.assertEqual(rank_candidates("问题", self.docs, mode="vector", top_k=0,
                                         embedder=encoder)["hits"], [])
        self.assertEqual(encoder.document_calls + encoder.query_calls, 0)

    def test_invalid_or_mismatched_vectors_fail_without_silent_fallback(self):
        for vectors in [[0, 0], [float('nan'), 1], [1]]:
            with self.subTest(vectors=vectors):
                clear_retrieval_caches()
                encoder = self.encoder()
                encoder.query = vectors
                with self.assertRaises(EmbeddingUnavailable):
                    rank_candidates("电机", self.docs, mode="vector", embedder=encoder)

    def test_explicit_fallback_is_labelled_and_does_not_claim_vector_success(self):
        encoder = self.encoder()
        with patch.object(encoder, "embed_documents", side_effect=EmbeddingUnavailable("unavailable")):
            with self.assertRaises(EmbeddingUnavailable):
                rank_candidates("电机", self.docs, mode="hybrid", embedder=encoder)
            result = rank_candidates("电机", self.docs, mode="hybrid", embedder=encoder,
                                     allow_fallback=True)
        self.assertTrue(result["metrics"]["fallback"])
        self.assertEqual(result["metrics"]["requested_mode"], "hybrid")
        self.assertEqual(result["metrics"]["actual_mode"], "tfidf")

    def test_duplicate_ids_and_misaligned_texts_are_rejected(self):
        with self.assertRaises(ValueError):
            rank_candidates("问题", [self.docs[0], self.docs[0]])
        with self.assertRaises(ValueError):
            rank_candidates("问题", self.docs, ["仅一段"])


class LocalProviderTests(unittest.TestCase):
    def provider(self, cache_dir=None, digest="model-a", **kwargs):
        provider = OllamaEmbeddingProvider(cache_dir=cache_dir, **kwargs)
        observed = []

        def request(method, endpoint, payload=None):
            observed.append((method, endpoint, payload))
            if endpoint == "/api/tags":
                return {"models": [{"name": "embeddinggemma:latest", "digest": digest}]}
            count = len(payload["input"])
            return {"embeddings": [[3.0, 4.0] for _ in range(count)],
                    "prompt_eval_count": count * 5, "total_duration": 1_000_000}

        provider._request = request
        return provider, observed

    def test_cloud_endpoints_credentials_redirect_paths_and_cloud_models_rejected(self):
        for url in ["https://api.example.com", "http://192.168.1.1:11434",
                    "http://user:password@localhost:11434", "http://localhost:11434/path",
                    "http://localhost:11434?api_key=secret"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                OllamaEmbeddingProvider(base_url=url)
        with self.assertRaises(ValueError):
            OllamaEmbeddingProvider(model="embeddinggemma:cloud")

    def test_batching_query_prompts_deduplication_and_measured_costs(self):
        provider, observed = self.provider(batch_size=2)
        vectors = provider.embed_documents(["片段甲", "片段乙", "片段甲", "片段丙"],
                                           titles=["甲", "乙", "甲", "丙"])
        self.assertEqual(vectors[0], [0.6, 0.8])
        calls = [row for row in observed if row[1] == "/api/embed"]
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][2]["input"][0], "title: 甲 | text: 片段甲")
        self.assertFalse(calls[0][2]["truncate"])
        provider.embed_query("故障是什么")
        self.assertEqual(observed[-1][2]["input"], ["task: search result | query: 故障是什么"])
        first = provider.stats()
        provider.embed_query("故障是什么")
        second = provider.stats()
        self.assertEqual(first["embedding_requests"], second["embedding_requests"])
        self.assertEqual(second["embedded_texts"], 4)
        self.assertEqual(second["input_tokens"], 20)
        self.assertEqual(provider.describe()["paid_model_calls"], 0)

    def test_digest_scoped_disk_cache_reuses_only_matching_model(self):
        with tempfile.TemporaryDirectory() as directory:
            first, _ = self.provider(cache_dir=directory)
            first.embed_query("查询")
            second, requests = self.provider(cache_dir=directory)
            second.embed_query("查询")
            self.assertFalse(any(r[1] == "/api/embed" for r in requests))
            self.assertEqual(second.stats()["disk_cache_hits"], 1)
            third, requests = self.provider(cache_dir=directory, digest="model-b")
            third.embed_query("查询")
            self.assertTrue(any(r[1] == "/api/embed" for r in requests))

    def test_benchmark_can_disable_query_cache_without_discarding_document_cache(self):
        provider, requests = self.provider(cache_queries=False)
        provider.embed_documents(["资料"])
        provider.embed_documents(["资料"])
        provider.embed_query("查询")
        provider.embed_query("查询")
        calls = [r for r in requests if r[1] == "/api/embed"]
        self.assertEqual(len(calls), 3)
        self.assertEqual(provider.stats()["embedding_requests"], 3)
        self.assertEqual(calls[1][2]["input"], calls[2][2]["input"])

    def test_uninstalled_model_does_not_trigger_download_or_paid_request(self):
        provider = OllamaEmbeddingProvider()
        with patch.object(provider, "_request", return_value={"models": []}) as request:
            with self.assertRaises(EmbeddingUnavailable):
                provider.embed_query("查询")
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.args, ("GET", "/api/tags"))

    def test_http_errors_do_not_echo_response_or_secrets(self):
        original_client = httpx.Client
        transport = httpx.MockTransport(lambda request: httpx.Response(500, text="sensitive-local-error"))
        provider = OllamaEmbeddingProvider()
        with patch("retrieval_backends.httpx.Client", side_effect=lambda **kwargs: original_client(
                transport=transport, **kwargs)):
            with self.assertRaises(EmbeddingUnavailable) as raised:
                provider.embed_query("查询")
        self.assertNotIn("sensitive-local-error", str(raised.exception))
        self.assertEqual(provider.stats()["http_requests"], 1)


if __name__ == "__main__":
    unittest.main()
