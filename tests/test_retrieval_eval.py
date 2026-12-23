import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "evals"))
from retrieval import merge, score, take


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
