from app.domain.market_data import ListingRef
from app.models import Exchange


def test_listing_ref_normalises_symbol_and_is_hashable() -> None:
    ref = ListingRef(Exchange.NSE, " reliance ")
    assert ref.symbol == "RELIANCE"
    assert ref == ListingRef(Exchange.NSE, "RELIANCE")
    assert {ref: 1}[ListingRef(Exchange.NSE, "Reliance")] == 1
    assert str(ref) == "NSE:RELIANCE"
