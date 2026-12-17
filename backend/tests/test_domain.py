import pytest

from app.domain.market_data import ListingRef
from app.models import Exchange


def test_listing_ref_normalises_symbol_and_is_hashable() -> None:
    ref = ListingRef(Exchange.NSE, " reliance ")
    assert ref.symbol == "RELIANCE"
    assert ref == ListingRef(Exchange.NSE, "RELIANCE")
    assert {ref: 1}[ListingRef(Exchange.NSE, "Reliance")] == 1
    assert str(ref) == "NSE:RELIANCE"


def test_parse_listing_refs() -> None:
    assert ListingRef.parse("NSE:RELIANCE") == ListingRef(Exchange.NSE, "RELIANCE")
    assert ListingRef.parse(" bse:reliance ") == ListingRef(Exchange.BSE, "RELIANCE")
    assert ListingRef.parse("tcs") == ListingRef(Exchange.NSE, "TCS")


@pytest.mark.parametrize("text", ["NYSE:IBM", "NSE:", "NSE: "])
def test_parse_rejects_bad_listing_refs(text: str) -> None:
    with pytest.raises(ValueError):
        ListingRef.parse(text)
