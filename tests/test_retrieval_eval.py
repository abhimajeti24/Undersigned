import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "evals"))
from retrieval import Keywords, fuse, merge, score, take


def test_the_worked_example_in_the_notes():
    assert score({"a": [(100, 300)]}, {"a": [(200, 700)]}) == (0.2, 0.5)


def test_overlapping_passages_count_once():
    assert merge([(0, 10), (5, 20), (20, 25), (40, 50)]) == [(0, 25), (40, 50)]
    assert score({"a": [(0, 100)]}, {"a": [(0, 60), (40, 100)]}) == (1.0, 1.0)


def test_several_answers_and_the_wrong_document():
    answers = {"a": [(0, 10), (90, 100)]}
    precision, recall = score(answers, {"a": [(0, 10)], "b": [(90, 120)]})
    assert precision == pytest.approx(10 / 40) and recall == 0.5
    assert score(answers, {}) == (0.0, 0.0)


def test_budget_cuts_the_last_passage():
    ranked = [("a", (0, 80)), ("b", (0, 80)), ("a", (100, 180))]
    assert take(ranked, 100) == {"a": [(0, 80)], "b": [(0, 20)]}


def test_keywords_find_a_rare_word_and_skip_the_rest():
    texts = ["The rent is due monthly.", "No ferrets are allowed in the home.", "Ask about a dog."]
    assert Keywords(texts).rank("are ferrets allowed?", 10)[0] == 1
    assert Keywords(texts).rank("zebra", 10) == Keywords(texts).rank("the of", 10) == []
    assert Keywords(["", " "]).rank("rent", 10) == []


def test_fusion_matches_the_sum_by_hand():
    # a is 1st and 3rd, b is 2nd and 1st, c is only 2nd, d is only 3rd.
    a, b, c, d = range(4)
    assert fuse([[a, b, d], [b, c, a]]) == [b, a, c, d]
    assert 1 / 62 + 1 / 61 > 1 / 61 + 1 / 63 > 1 / 62 > 1 / 63
