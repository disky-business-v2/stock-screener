from collections.abc import Mapping, Sequence
from itertools import batched
from typing import Any

from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import DeclarativeBase, Session

# Well under SQLite's limit of 32,766 bound parameters per statement for our widest tables.
BATCH_SIZE = 500


def upsert(
    session: Session,
    model: type[DeclarativeBase],
    rows: Sequence[Mapping[str, Any]],
    *,
    key: Sequence[str],
    update: Sequence[str],
) -> int:
    """Insert rows, or update the `update` columns of rows whose `key` columns already exist.

    Uses INSERT ... ON CONFLICT DO UPDATE (SQLite 3.24+ and PostgreSQL). Rows repeating the same
    key are collapsed (the last one wins), because PostgreSQL rejects a statement that updates
    the same row twice. Returns the number of distinct rows written.
    """
    unique = {tuple(row[k] for k in key): row for row in rows}
    if not unique:
        return 0

    dialect = session.get_bind().dialect.name
    if dialect == "sqlite":
        insert = sqlite.insert
    elif dialect == "postgresql":
        insert = postgresql.insert
    else:
        raise NotImplementedError(f"upsert is not implemented for {dialect!r}")

    for chunk in batched(unique.values(), BATCH_SIZE):
        stmt = insert(model).values(list(chunk))
        stmt = stmt.on_conflict_do_update(
            index_elements=list(key), set_={col: stmt.excluded[col] for col in update}
        )
        session.execute(stmt)
    return len(unique)
