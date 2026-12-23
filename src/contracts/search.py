"""Find the passages most likely to answer a question.

The model runs on this machine through ONNX, so no key is needed and contract text stays here.

Meaning only. Keyword search, combining both, and reranking were measured in evals/retrieval.py and
found less inside one contract, so they stayed there.
"""

import os
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384
# The model was trained with these words in front of questions, and fastembed does not add them.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
CACHE = os.environ.get("MODEL_CACHE", str(Path.home() / ".cache" / "contract-agent" / "models"))
# The app runs on a CPU. The benchmark embeds millions of characters, so it can be given a GPU.
PROVIDERS = os.environ.get("ONNX_PROVIDERS", "CPUExecutionProvider").split(",")


@lru_cache(maxsize=1)
def _embedder() -> TextEmbedding:
    return TextEmbedding(EMBEDDING_MODEL, cache_dir=CACHE, providers=PROVIDERS)


def embed_documents(texts: list[str], batch_size: int = 64) -> np.ndarray:
    if not texts:
        return np.zeros((0, DIMENSIONS), dtype=np.float32)
    return np.asarray(list(_embedder().embed(texts, batch_size=batch_size)), dtype=np.float32)


def embed_query(text: str) -> np.ndarray:
    return np.asarray(next(iter(_embedder().embed([QUERY_PREFIX + text]))), dtype=np.float32)


def nearest(query: np.ndarray, vectors: np.ndarray, k: int) -> list[int]:
    """Exact vector search. Vectors are already unit length, so the dot product is the cosine."""
    return [int(i) for i in np.argsort(-(vectors @ query), kind="stable")[:k]]
