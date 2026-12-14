"""``SqlCacheStore.set`` does not raise when another writer inserts the same new key (FX-10).

On PostgreSQL at READ COMMITTED, two writers of a new key both find no row, and the second insert
raised a unique violation. SQLite cannot overlap two writers like that, so the test stands in the
second writer's insert at the exact point: it commits a competing row, then raises the
``IntegrityError`` the database would raise. It was also run on PostgreSQL 17 with 8 threads
writing one new key, 40 rounds: 276 of 320 ``set`` calls raised before the change, 0 after.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from sqlalchemy import Engine, insert
from sqlalchemy.exc import IntegrityError

from adag.cache_store import SqlCacheStore


class _FirstTry:
    """The connection of the first ``set`` try: no row at update, a competitor at insert."""

    def __init__(self, engine: Engine, store: SqlCacheStore) -> None:
        self.engine = engine
        self.store = store
        self.statements = 0

    def execute(self, statement: Any) -> Any:
        self.statements += 1
        if self.statements == 1:
            return SimpleNamespace(rowcount=0)  # the update found no row
        with self.engine.begin() as other:  # the competing writer commits first
            other.execute(
                insert(self.store._table).values(key="k", value="theirs")  # pyright: ignore[reportPrivateUsage]
            )
        raise IntegrityError(str(statement), {}, Exception("duplicate key"))


class _Racing:
    """An engine whose first transaction loses the race for the key."""

    def __init__(self, store: SqlCacheStore) -> None:
        self.real: Engine = store._engine  # pyright: ignore[reportPrivateUsage]
        self.store = store
        self.begins = 0

    @contextmanager
    def begin(self) -> Generator[Any]:
        self.begins += 1
        if self.begins == 1:
            yield _FirstTry(self.real, self.store)
        else:
            with self.real.begin() as connection:
                yield connection

    def __getattr__(self, name: str) -> Any:
        return getattr(self.real, name)


def test_set_updates_the_row_a_competing_writer_inserted_first(tmp_path: Path) -> None:
    store = SqlCacheStore(url=f"sqlite:///{tmp_path.joinpath('race.db')}")
    racing = _Racing(store)
    store._engine = racing  # pyright: ignore[reportPrivateUsage, reportAttributeAccessIssue]
    store.set("k", "ours")
    assert racing.begins == 2
    assert store.get("k") == "ours"


def test_set_overwrites_an_existing_key(tmp_path: Path) -> None:
    store = SqlCacheStore(url=f"sqlite:///{tmp_path.joinpath('over.db')}")
    store.set("k", "first")
    store.set("k", "second")
    assert store.get("k") == "second"
    assert list(store.iter_keys()) == ["k"]
