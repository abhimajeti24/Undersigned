import pytest

from contracts.quotes import locate

TEXT = (
    "12. Ending the tenancy\n"
    "The Tenant shall remain liable for the \nRent until the end of the Term.\n\n"
    "The Landlord’s “Notice Period” is two months.\n"
    "Early termi-\nnation is a month-\nto-month matter for the of\ufb01ce.\n"
    "13. The Tenant shall remain liable for the Rent until the end of the Term."
)


def found(quote, near=None):
    span = locate(quote, TEXT, near)
    return span and TEXT[span[0] : span[1]]


def test_exact():
    assert found("12. Ending the tenancy") == "12. Ending the tenancy"


@pytest.mark.parametrize(
    "quote, original",
    [
        ("remain liable for the Rent until", "remain liable for the \nRent until"),
        ('The Landlord\'s "Notice Period" is', "The Landlord’s “Notice Period” is"),
        ("Early termination is a", "Early termi-\nnation is a"),
        ("month-to-month matter", "month-\nto-month matter"),
        ("matter for the office", "matter for the of\ufb01ce"),
        ("  the landlord’s   “notice period”  ", "The Landlord’s “Notice Period”"),
    ],
)
def test_layout_differences_are_ignored(quote, original):
    assert found(quote) == original


def test_repeated_sentence_uses_the_nearest():
    quote = "The Tenant shall remain liable for the Rent until the end of the Term."
    second = TEXT.index("13.")
    assert locate(quote, TEXT)[0] < second
    assert locate(quote, TEXT, near=(second, len(TEXT)))[0] > second


@pytest.mark.parametrize(
    "quote",
    [
        "The Tenant shall not remain liable for the Rent",
        "The Landlord's Notice Period is three months",
        "is two",
        "",
        "   \n ",
    ],
)
def test_changed_or_tiny_quotes_are_rejected(quote):
    assert locate(quote, TEXT) is None
