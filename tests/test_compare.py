import pytest

from contracts import compare, model

OLD = """LEASE
1. Rent
The Tenant pays $2,000 each month by bank transfer.
2. Deposit
The deposit is returned within 30 days after the Tenant leaves.
3. Pets
One cat is allowed with written permission from the Landlord.
4. Repairs
The Landlord repairs heating, plumbing and the roof within seven days.
"""
NEW = """LEASE
1. Repairs
The Landlord repairs heating, plumbing and the roof
within seven days.
2. Rent
The Tenant pays $2,150 each month by bank transfer.
3. Deposit
The deposit is returned within 30 days after the Tenant leaves.
4. Guests
Overnight visitors may stay no more than three nights in any calendar month.
"""


def kinds(changes):
    return [(c["kind"], c["pieces"][0]["text"].split()[0]) for c in changes]


def test_each_kind_of_change_is_found_once():
    changes = compare.diff_clauses(OLD, NEW)
    assert sorted(c["kind"] for c in changes) == ["added", "edited", "moved", "removed"]
    by_kind = {c["kind"]: c for c in changes}
    a, b = by_kind["moved"]["new"]
    assert "Repairs" in NEW[a:b]
    a, b = by_kind["removed"]["old"]
    assert "One cat" in OLD[a:b] and by_kind["removed"]["new"] is None
    a, b = by_kind["added"]["new"]
    assert "Overnight" in NEW[a:b]


def test_an_edit_shows_the_changed_words():
    (edit,) = [c for c in compare.diff_clauses(OLD, NEW) if c["kind"] == "edited"]
    assert [p["text"] for p in edit["pieces"] if p["op"] == "removed"] == ["$2,000"]
    assert [p["text"] for p in edit["pieces"] if p["op"] == "added"] == ["$2,150"]


def test_layout_and_numbering_are_not_changes():
    assert compare.diff_clauses(OLD, OLD.replace(" each month", "\neach  month")) == []
    renumbered = OLD.replace("4. ", "9. ").replace("LEASE", "LEASE")
    assert compare.diff_clauses(OLD, renumbered) == []


def test_a_small_edit_in_a_long_clause_stays_small():
    long = "1. General\n" + " ".join(f"Rule {i} applies to area {i}." for i in range(200))
    changes = compare.diff_clauses(long, long.replace("Rule 77 applies", "Rule 77 never applies"))
    assert len(changes) == 1 and changes[0]["kind"] == "edited"
    assert [p["text"] for p in changes[0]["pieces"] if p["op"] == "added"] == ["never"]


@pytest.mark.parametrize("old, new, expected", [("", NEW, "added"), (OLD, "", "removed")])
def test_an_empty_side(old, new, expected):
    assert {c["kind"] for c in compare.diff_clauses(old, new)} == {expected}


def test_explanations_go_to_the_right_change(monkeypatch):
    changes = compare.diff_clauses(OLD, NEW)
    seen = []

    def complete(contract, task, schema, effort="medium"):
        seen.append(contract)
        item = {"effect": "worse", "summary": "x"}
        return schema(items=[{"number": 1, **item}, {"number": 99, **item}])

    monkeypatch.setattr(model, "complete", complete)
    found = compare.explain(changes)
    first = next(i for i, c in enumerate(changes) if c["kind"] != "moved")
    assert list(found) == [first]
    assert "heating" not in seen[0]  # the moved clause was not sent


def test_a_rewritten_clause_with_the_same_number_is_one_edit():
    old = (
        "6.1 If the Tenant leaves before the End Date, the Tenant shall go on paying the rent until "
        "the End Date, whether or not the Home is let to someone else.\n\n7.1 The Landlord fixes the roof."
    )
    new = (
        "6.1 The Tenant may end the tenancy at any time after the first 6 months by giving two "
        "months' written notice.\n\n7.1 The Landlord fixes the roof."
    )
    assert [c["kind"] for c in compare.diff_clauses(old, new)] == ["edited"]
    unrelated = "6.1 Pets are welcome.\n\n7.1 The Landlord fixes the roof."
    assert sorted(c["kind"] for c in compare.diff_clauses(old, unrelated)) == ["added", "removed"]
