from sqlalchemy.orm import sessionmaker

from app.db import Base, create_db_engine
from app.ingestion.nse_universe import parse_nse_equity_csv, sync_nse_universe
from app.models import Company, Exchange, Listing


def test_parse_nse_equity_csv_filters_eq_and_strips_headers():
    csv_text = (
        "SYMBOL, NAME OF COMPANY, SERIES, DATE OF LISTING, ISIN NUMBER\n"
        "RELIANCE, Reliance Industries Limited, EQ, 29-NOV-1995, INE002A01018\n"
        "TCS, Tata Consultancy Services Limited, EQ, 25-AUG-2004, INE467B01029\n"
        "SOMESME, Some SME Company, BE, 01-JAN-2024, INE999Z01010\n"
        "RELIANCE, Duplicate Reliance, EQ, 29-NOV-1995, INE002A01018\n"
    )

    eq_rows = parse_nse_equity_csv(csv_text)
    assert [r.symbol for r in eq_rows] == ["RELIANCE", "TCS"]
    assert eq_rows[0].isin == "INE002A01018"

    all_rows = parse_nse_equity_csv(csv_text, include_all_series=True)
    assert [r.symbol for r in all_rows] == ["RELIANCE", "TCS", "SOMESME"]


def test_sync_nse_universe_inserts_and_backfills_isin(tmp_path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    with session_factory() as session:
        company = Company(name="Reliance Industries Limited", isin=None)
        session.add(company)
        session.flush()
        session.add(Listing(company_id=company.id, exchange=Exchange.NSE, symbol="RELIANCE"))
        session.commit()

    rows = parse_nse_equity_csv(
        "SYMBOL,NAME OF COMPANY,SERIES,ISIN NUMBER\n"
        "RELIANCE,Reliance Industries Limited,EQ,INE002A01018\n"
        "INFY,Infosys Limited,EQ,INE009A01021\n"
    )
    summary = sync_nse_universe(session_factory, rows)

    assert summary.total_rows == 2
    assert summary.added == 1
    assert summary.existing == 1
    assert summary.isins_updated == 1

    # Re-running is idempotent
    second = sync_nse_universe(session_factory, rows)
    assert second.added == 0
    assert second.existing == 2
    assert second.isins_updated == 0
    engine.dispose()
