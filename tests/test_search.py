from itertools import pairwise

import numpy as np
import pytest

from contracts import chunk, search

LEASE = (
    "RESIDENTIAL LEASE\nBetween Ada Brook and Tom Reyes.\n\n"
    "1. Rent\nThe tenant pays 900 a month on the first day. "
    + "Late rent carries a fee. "
    * 12
    + "\n"
    "2. Deposit\nThe tenant pays a deposit of 1,350. " + "It is held by the scheme. " * 12 + "\n"
    "Section 3 Pets\nNo ferrets are allowed in the home. "
    + "Ask before getting a dog. "
    * 12
    + "\n"
    "4.1 Long one\n" + "The landlord may inspect the home after giving notice. " * 60
)


@pytest.mark.parametrize("split", [chunk.fixed, chunk.clauses])
@pytest.mark.parametrize("text", [LEASE, "short", "no breaks " * 700, "x" * 5000, "\n" * 40])
def test_spans_cover_the_text_in_order(split, text):
    spans = split(text)
    assert spans[0][0] == 0 and spans[-1][1] == len(text)
    assert all(a[1] == b[0] for a, b in pairwise(spans))
    assert all(0 < b - a <= 1200 for a, b in spans)


def test_empty_text_has_no_spans():
    assert chunk.fixed("") == [] and chunk.clauses("") == []


def test_clauses_start_at_headings():
    starts = {LEASE[a : a + 12] for a, _ in chunk.clauses(LEASE)}
    assert {"2. Deposit\nT", "Section 3 Pe", "4.1 Long one"} <= starts


def test_nearest_orders_by_angle():
    vectors = np.array([[0, 1], [1, 0], [0.8, 0.6]], dtype=np.float32)
    assert search.nearest(np.array([1, 0], dtype=np.float32), vectors, 2) == [1, 2]


def test_meaning_beats_shared_words():
    texts = ["Animals such as dogs and cats may not be kept.", "The rent is due on the first day."]
    vectors = search.embed_documents(texts)
    assert vectors.shape == (2, search.DIMENSIONS)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-3)
    assert search.nearest(search.embed_query("Can I have a pet?"), vectors, 1) == [0]
