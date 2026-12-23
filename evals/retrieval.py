"""Search benchmark on LegalBench-RAG-mini: 776 questions over 72 legal documents.

    uv run python evals/retrieval.py

Two settings are measured. "corpus" searches every document at once, as the paper does.
"document" searches only the right contract, which is what the app does.

Methods are compared at an equal number of characters returned, because comparing at an equal
number of chunks rewards whichever method has bigger chunks.
"""

import argparse
import hashlib
import io
import json
import os
import random
import time
import zipfile
from datetime import date
from functools import lru_cache
from pathlib import Path

import bm25s
import numpy as np
from fastembed.rerank.cross_encoder import TextCrossEncoder

from contracts import chunk, search

DATA = Path(os.environ.get("LEGALBENCH", Path.home() / ".cache/contract-agent/legalbench/lbr.zip"))
RESULTS = Path(__file__).parent / "results" / "retrieval.json"
SETS = ("privacy_qa", "contractnli", "maud", "cuad")
PER_SET = 194
BUDGETS = (1000, 2000, 4000, 8000)
DEPTH = 100
RERANK_DEPTH = 30
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"

Span = tuple[int, int]


@lru_cache(maxsize=1)
def _reranker() -> TextCrossEncoder:
    return TextCrossEncoder(RERANK_MODEL, cache_dir=search.CACHE, providers=search.PROVIDERS)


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


def merge(spans: list[Span]) -> list[Span]:
    out: list[list[int]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def overlap(xs: list[Span], ys: list[Span]) -> int:
    return sum(max(0, min(b, d) - max(a, c)) for a, b in merge(xs) for c, d in merge(ys))


def score(answers: dict[str, list[Span]], found: dict[str, list[Span]]) -> tuple[float, float]:
    """Precision and recall counted in characters. Both arguments map a document to spans."""
    hit = sum(overlap(spans, found.get(doc, [])) for doc, spans in answers.items())
    wanted = sum(b - a for spans in answers.values() for a, b in merge(spans))
    returned = sum(b - a for spans in found.values() for a, b in merge(spans))
    return (hit / returned if returned else 0.0), hit / wanted


def take(ranked: list[tuple[str, Span]], budget: int) -> dict[str, list[Span]]:
    """The best passages that fit in a budget of characters, cutting the last one short."""
    found: dict[str, list[Span]] = {}
    for doc, (a, b) in ranked:
        if budget <= 0:
            break
        b = min(b, a + budget)
        found.setdefault(doc, []).append((a, b))
        budget -= b - a
    return found


def load() -> tuple[list[dict], dict[str, str]]:
    """The same questions the paper's code picks for its mini set.

    Read straight from the zip, because some file names in it are not allowed on Windows.
    """
    archive = zipfile.ZipFile(DATA)

    def read(name: str) -> str:  # line endings as Python's text mode gives them, as the paper used
        return io.TextIOWrapper(archive.open(name), encoding="utf-8").read()

    tests = []
    for name in SETS:
        rows = json.loads(read(f"benchmarks/{name}.json"))["tests"]
        if len(rows) > PER_SET:
            rows.sort(key=lambda t: random.Random(t["snippets"][0]["file_path"]).random())
            rows = rows[:PER_SET]
        for row in rows:
            answers: dict[str, list[Span]] = {}
            for s in row["snippets"]:
                answers.setdefault(s["file_path"], []).append(tuple(s["span"]))
            tests.append({"set": name, "query": row["query"], "answers": answers})
    names = sorted({doc for t in tests for doc in t["answers"]})
    return tests, {n: read(f"corpus/{n}") for n in names}


def vectors_for(texts: list[str]) -> np.ndarray:
    """Embeddings, saved in blocks so that a run that stops can carry on where it was."""
    key = hashlib.sha256("\0".join([search.EMBEDDING_MODEL, *texts]).encode()).hexdigest()[:16]
    folder = DATA.parent / "vectors" / key
    folder.mkdir(parents=True, exist_ok=True)
    # Sorting by length means each batch pads less, which is much faster.
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    out = np.zeros((len(texts), search.DIMENSIONS), dtype=np.float32)
    for at in range(0, len(order), 1024):
        block, path = order[at : at + 1024], folder / f"{at}.npy"
        if not path.exists():
            vectors = search.embed_documents([texts[i] for i in block], batch_size=16)
            assert np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-3), "damaged vectors"
            np.save(path, vectors)
        out[block] = np.load(path)
    return out


class Method:
    def __init__(self, docs, split, named: bool, mode: str, reranked: bool = False):
        self.where = [(d, s) for d, text in docs.items() for s in split(text)]
        self.texts = [docs[d][a:b] for d, (a, b) in self.where]
        if named:  # say which contract a passage came from, since a clause rarely does
            self.texts = [f"{Path(d).stem}\n{t}" for (d, _), t in zip(self.where, self.texts)]
        self.mode, self.reranked = mode, reranked
        self.rows = {
            d: np.array([i for i, (x, _) in enumerate(self.where) if x == d]) for d in docs
        }
        if mode != "keyword":
            self.vectors = vectors_for(self.texts)
        if mode != "vector":
            self.keywords = Keywords(self.texts)
            self.by_doc = {d: Keywords([self.texts[i] for i in r]) for d, r in self.rows.items()}

    def rank(self, query: str, qvec: np.ndarray, doc: str | None) -> list[tuple[str, Span]]:
        rows = self.rows[doc] if doc else np.arange(len(self.where))
        lists = []
        if self.mode != "keyword":
            lists.append(search.nearest(qvec, self.vectors[rows], DEPTH))
        if self.mode != "vector":
            index = self.by_doc[doc] if doc else self.keywords
            lists.append(index.rank(query, DEPTH))
        ranked = fuse(lists) if len(lists) > 1 else lists[0]
        if self.reranked:
            top = ranked[:RERANK_DEPTH]
            scores = rerank(query, [self.texts[rows[i]] for i in top])
            ranked = [i for _, i in sorted(zip(scores, top), key=lambda p: -p[0])] + ranked[
                RERANK_DEPTH:
            ]
        return [self.where[rows[i]] for i in ranked]


METHODS = {
    "fixed 500, vector": (chunk.fixed, False, "vector", False),
    "clauses, vector": (chunk.clauses, False, "vector", False),
    "clauses + name, vector": (chunk.clauses, True, "vector", False),
    "clauses + name, keyword": (chunk.clauses, True, "keyword", False),
    "clauses + name, hybrid": (chunk.clauses, True, "hybrid", False),
    "clauses + name, hybrid, reranked": (chunk.clauses, True, "hybrid", True),
}


def interval(values: np.ndarray, sets: np.ndarray, rounds: int = 1000) -> list[float]:
    """95% bootstrap range for the average of the four per-set averages."""
    rng = np.random.default_rng(0)
    groups = [values[sets == s] for s in SETS]
    means = np.mean(
        [g[rng.integers(0, len(g), (rounds, len(g)))].mean(axis=1) for g in groups], axis=0
    )
    return [round(float(x), 4) for x in np.percentile(means, [2.5, 97.5])]


def run(names: list[str], limit: int | None, out: Path) -> None:
    tests, docs = load()
    if limit:
        tests = [t for s in SETS for t in [x for x in tests if x["set"] == s][:limit]]
    # The same as embed_query, in batches.
    qvecs = vectors_for([search.QUERY_PREFIX + t["query"] for t in tests])
    sets = np.array([t["set"] for t in tests])
    report = {
        "date": date.today().isoformat(),
        "embedding": search.EMBEDDING_MODEL,
        "reranker": RERANK_MODEL,
        "ran_on": search.PROVIDERS[0],  # timings below depend on it, scores do not
        "questions": len(tests),
        "documents": len(docs),
        "characters": sum(map(len, docs.values())),
        "methods": {},
    }
    if out.exists():
        old = json.loads(out.read_text())
        if old["questions"] == len(tests):
            report["methods"] = old["methods"]
    for name in names:
        method = Method(docs, *METHODS[name])
        entry = {"chunks": len(method.where)}
        for setting in ("corpus", "document"):
            started = time.perf_counter()
            ranked = [
                method.rank(
                    t["query"], v, next(iter(t["answers"])) if setting == "document" else None
                )
                for t, v in zip(tests, qvecs)
            ]
            seconds = time.perf_counter() - started
            table = {"ms_per_question": round(1000 * seconds / len(tests), 1)}
            for budget in BUDGETS:
                pairs = np.array(
                    [score(t["answers"], take(r, budget)) for t, r in zip(tests, ranked)]
                )
                table[str(budget)] = {
                    "precision": round(
                        float(np.mean([pairs[sets == s, 0].mean() for s in SETS])), 4
                    ),
                    "recall": round(float(np.mean([pairs[sets == s, 1].mean() for s in SETS])), 4),
                    "recall_95": interval(pairs[:, 1], sets),
                    "recall_by_set": {s: round(float(pairs[sets == s, 1].mean()), 4) for s in SETS},
                }
            if name.startswith("fixed"):  # the paper's own measure, to check we reproduce its setup
                table["at_k"] = {
                    str(k): [
                        round(float(np.mean([p[sets == s, j].mean() for s in SETS])), 4)
                        for j in (0, 1)
                    ]
                    for k in (1, 2, 4, 8, 16, 32, 64)
                    for p in [
                        np.array(
                            [score(t["answers"], take(r[:k], 10**9)) for t, r in zip(tests, ranked)]
                        )
                    ]
                }
            entry[setting] = table
        report["methods"][name] = entry
        report["methods"] = {n: report["methods"][n] for n in METHODS if n in report["methods"]}
        out.write_text(
            json.dumps(report, indent=2) + "\n"
        )  # after each, so a stopped run keeps its work
        recalls = {s: [entry[s][str(b)]["recall"] for b in BUDGETS] for s in ("corpus", "document")}
        print(f"{name:34} {entry['chunks']:6} chunks  {recalls}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=METHODS, action="append")
    parser.add_argument("--limit", type=int, help="questions per set, for a quick look")
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()
    run(args.only or list(METHODS), args.limit, args.out)
