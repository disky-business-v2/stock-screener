from collections.abc import Sequence

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, contains_eager, joinedload

from app.models import Company, Exchange, Listing


def normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper()


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class CompanyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, company_id: int) -> Company | None:
        return self.session.get(Company, company_id)

    def get_by_isin(self, isin: str) -> Company | None:
        stmt = select(Company).where(Company.isin == isin.strip().upper())
        return self.session.scalars(stmt).one_or_none()

    def add(
        self,
        name: str,
        *,
        isin: str | None = None,
        sector: str | None = None,
        industry: str | None = None,
    ) -> Company:
        company = Company(
            name=name.strip(),
            isin=isin.strip().upper() if isin else None,
            sector=sector,
            industry=industry,
        )
        self.session.add(company)
        self.session.flush()
        return company


class ListingRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, listing_id: int) -> Listing | None:
        return self.session.get(Listing, listing_id)

    def get_by_symbol(self, exchange: Exchange, symbol: str) -> Listing | None:
        stmt = (
            select(Listing)
            .options(joinedload(Listing.company))
            .where(Listing.exchange == exchange, Listing.symbol == normalize_symbol(symbol))
        )
        return self.session.scalars(stmt).one_or_none()

    def add(
        self, company: Company, exchange: Exchange, symbol: str, *, currency: str = "INR"
    ) -> Listing:
        listing = Listing(
            company=company, exchange=exchange, symbol=normalize_symbol(symbol), currency=currency
        )
        self.session.add(listing)
        self.session.flush()
        return listing

    def list_active(self) -> Sequence[Listing]:
        stmt = (
            select(Listing)
            .where(Listing.is_active.is_(True))
            .order_by(Listing.exchange, Listing.symbol)
        )
        return self.session.scalars(stmt).all()

    def search(self, query: str, *, limit: int = 20) -> Sequence[Listing]:
        """Active listings whose symbol starts with, or company name contains, `query`.

        An exact symbol match comes first, then symbols in alphabetical order.
        """
        text = query.strip()
        if not text:
            return []
        escaped = _like_escape(text)
        stmt = (
            select(Listing)
            .join(Listing.company)
            .options(contains_eager(Listing.company))
            .where(
                Listing.is_active.is_(True),
                or_(
                    Listing.symbol.ilike(f"{escaped}%", escape="\\"),
                    Company.name.ilike(f"%{escaped}%", escape="\\"),
                ),
            )
            .order_by(
                case((func.upper(Listing.symbol) == text.upper(), 0), else_=1),
                Listing.symbol,
                case((Listing.exchange == Exchange.NSE, 0), else_=1),
                Listing.exchange,
            )
            .limit(limit)
        )
        return self.session.scalars(stmt).all()
