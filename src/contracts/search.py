"""Find the passages most likely to answer a question.

Models run on this machine through ONNX, so no key is needed and contract text stays here.
"""

import os
from functools import lru_cache
from pathlib import Path

import bm25s
import numpy as np
from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384
# The model was trained with these words in front of questions, and fastembed does not add them.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
CACHE = os.environ.get("MODEL_CACHE", str(Path.home() / ".cache" / "contract-agent" / "models"))
# The app runs on a CPU. The benchmark embeds millions of characters, so it can be given a GPU.
PROVIDERS = os.environ.get("ONNX_PROVIDERS", "CPUExecutionProvider").split(",")


@lru_cache(maxsize=1)
def _embedder() -> TextEmbedding:
    return TextEmbedding(EMBEDDING_MODEL, cache_dir=CACHE, providers=PROVIDERS)


@lru_cache(maxsize=1)
def _reranker() -> TextCrossEncoder:
    return TextCrossEncoder(RERANK_MODEL, cache_dir=CACHE, providers=PROVIDERS)


def embed_documents(texts: list[str], batch_size: int = 64) -> np.ndarray:
    if not texts:
        return np.zeros((0, DIMENSIONS), dtype=np.float32)
    return np.asarray(list(_embedder().embed(texts, batch_size=batch_size)), dtype=np.float32)


def embed_query(text: str) -> np.ndarray:
    return np.asarray(next(iter(_embedder().embed([QUERY_PREFIX + text]))), dtype=np.float32)


def rerank(query: str, texts: list[str]) -> list[float]:
    return [float(s) for s in _reranker().rerank(query, texts)]


def fuse(rankings: list[list[int]], k: int = 60) -> list[int]:
    """Reciprocal rank fusion: each list gives an item 1 / (k + position)."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for position, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1 / (k + position)
    return sorted(scores, key=lambda i: (-scores[i], i))


class Keywords:
    """BM25 over a list of texts."""

    def __init__(self, texts: list[str]):
        self.size = len(texts)
        tokens = bm25s.tokenize(texts, stopwords="en", return_ids=False, show_progress=False)
        # bm25s cannot index a collection with no words in it at all.
        self.index = None
        if any(tokens):
            self.index = bm25s.BM25()
            self.index.index(tokens, show_progress=False)

    def rank(self, query: str, k: int) -> list[int]:
        """Best first, leaving out texts that share no word with the query."""
        (tokens,) = bm25s.tokenize([query], stopwords="en", return_ids=False, show_progress=False)
        if self.index is None or not tokens:
            return []
        scores = self.index.get_scores(tokens)
        order = np.argsort(-scores, kind="stable")[:k]
        return [int(i) for i in order if scores[i] > 0]


def nearest(query: np.ndarray, vectors: np.ndarray, k: int) -> list[int]:
    """Exact vector search. Vectors are already unit length, so the dot product is the cosine."""
    return [int(i) for i in np.argsort(-(vectors @ query), kind="stable")[:k]]
