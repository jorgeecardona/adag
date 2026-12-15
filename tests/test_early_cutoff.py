"""Early cutoff: an opted-in step does not run again when its upstream results did not change.

The probe: ``Lemma`` reads only the part of its source before ``|`` (the statement) and ignores
the rest (the proof). Editing the proof changes the key of ``Lemma``, so it runs again, and with
it every step that follows by key. A step with ``key_by_result = True`` compares what it receives
instead, so an unchanged statement stops the cascade (FX-16).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import pytest
from pydantic import BaseModel, ConfigDict

from adag import FanOutStep, InputParam, LoopStep, Pipeline, Step
from adag.cache_store import FileSystemCacheStore, MemoryCacheStore
from adag.observers import NullObserver

CALLS: list[str] = []


@pytest.fixture(autouse=True)
def clear_calls() -> None:
    CALLS.clear()


class Statement(BaseModel):
    text: str


class Located(BaseModel):
    where: Path
    text: str


class Explained(BaseModel):
    size: int


class Events(NullObserver):
    def __init__(self) -> None:
        self.seen: list[tuple[str, dict[str, Any]]] = []

    def on_event(self, event: str, fields: dict[str, Any]) -> None:
        self.seen.append((event, fields))

    def named(self, event: str) -> list[dict[str, Any]]:
        return [fields for name, fields in self.seen if name == event]


@dataclass(frozen=True)
class Lemma(Step[Statement]):
    """Reads the statement and ignores the proof after the ``|``."""

    source: str

    def run(self) -> Statement:
        CALLS.append("lemma")
        return Statement(text=self.source.split("|")[0])


@dataclass(frozen=True)
class Explain(Step[Explained]):
    """Costly step that follows the statement. Opted in to early cutoff."""

    key_by_result: ClassVar[bool] = True

    def run(self, statement: Statement) -> Explained:
        CALLS.append("explain")
        return Explained(size=len(statement.text))


@dataclass(frozen=True)
class PlainExplain(Step[Explained]):
    """The same step, not opted in."""

    def run(self, statement: Statement) -> Explained:
        CALLS.append("explain")
        return Explained(size=len(statement.text))


@dataclass(frozen=True)
class LemmaAt(Step[Located]):
    """Gives a statement that holds a ``Path``: the same path may hold new content."""

    source: str

    def run(self) -> Located:
        CALLS.append("lemma")
        return Located(where=Path("/data/lemma.txt"), text=self.source.split("|")[0])


@dataclass(frozen=True)
class ExplainAt(Step[Explained]):
    key_by_result: ClassVar[bool] = True

    def run(self, statement: Located) -> Explained:
        CALLS.append("explain")
        return Explained(size=len(statement.text))


def _run(
    step: type[Step[Any]], source: str, cache_dir: Path, observer: Events | None = None
) -> Any:
    node = step()(statement=Lemma(source=source)())
    return Pipeline(node, cache_dir=cache_dir).execute(observer=observer or Events())


def test_an_unchanged_result_stops_the_cascade(tmp_path: Path) -> None:
    first = _run(Explain, "stmt|proof one", tmp_path)
    events = Events()
    second = _run(Explain, "stmt|proof two", tmp_path, events)
    assert first == second == Explained(size=4)
    assert CALLS == ["lemma", "explain", "lemma"]  # Lemma ran again, Explain did not
    hit = events.named("step.cutoff.hit")
    assert len(hit) == 1
    assert hit[0]["step"] == "Explain"
    assert hit[0]["key"] != hit[0]["from_key"]


def test_the_step_is_cached_under_its_new_key_afterwards(tmp_path: Path) -> None:
    _run(Explain, "stmt|proof one", tmp_path)
    _run(Explain, "stmt|proof two", tmp_path)
    node = Explain()(statement=Lemma(source="stmt|proof two")())
    assert node.is_cached(tmp_path)
    events = Events()
    _run(Explain, "stmt|proof two", tmp_path, events)  # a plain cache hit now
    assert CALLS == ["lemma", "explain", "lemma"]
    assert events.named("step.cutoff.hit") == []


def test_a_step_that_did_not_opt_in_runs_again(tmp_path: Path) -> None:
    _run(PlainExplain, "stmt|proof one", tmp_path)
    _run(PlainExplain, "stmt|proof two", tmp_path)
    assert CALLS == ["lemma", "explain", "lemma", "explain"]


def test_a_changed_result_runs_the_step(tmp_path: Path) -> None:
    _run(Explain, "stmt|proof", tmp_path)
    events = Events()
    result = _run(Explain, "longer statement|proof", tmp_path, events)
    assert result == Explained(size=16)
    assert CALLS == ["lemma", "explain", "lemma", "explain"]
    assert events.named("step.cutoff.hit") == []


def test_a_record_that_points_at_nothing_runs_the_step(tmp_path: Path) -> None:
    _run(Explain, "stmt|proof one", tmp_path)
    earlier = Explain()(statement=Lemma(source="stmt|proof one")()).content_hash()
    assert earlier is not None
    for name in (earlier, earlier + ".done"):
        tmp_path.joinpath(name).unlink()
    _run(Explain, "stmt|proof two", tmp_path)
    assert CALLS == ["lemma", "explain", "lemma", "explain"]


def test_an_upstream_result_that_holds_a_path_is_not_cut_off(tmp_path: Path) -> None:
    """A path is hashed by its text, so the same path may hold other content: always run."""
    node_one = ExplainAt()(statement=LemmaAt(source="stmt|one")())
    node_two = ExplainAt()(statement=LemmaAt(source="stmt|two")())
    Pipeline(node_one, cache_dir=tmp_path).execute()
    events = Events()
    Pipeline(node_two, cache_dir=tmp_path).execute(observer=events)
    assert CALLS == ["lemma", "explain", "lemma", "explain"]
    assert events.named("step.cutoff.hit") == []


def test_a_step_with_a_store_gets_the_cutoff(tmp_path: Path) -> None:
    del tmp_path
    store = MemoryCacheStore()
    for proof in ("one", "two"):
        node = Explain()(statement=Lemma(source=f"stmt|{proof}")())
        Pipeline(node, store=store).execute()
    assert CALLS == ["lemma", "explain", "lemma"]


def test_the_async_path_gets_the_cutoff_with_a_store_that_runs_on_the_loop(tmp_path: Path) -> None:
    store = FileSystemCacheStore(tmp_path)
    assert store.runs_on == "loop"
    for proof in ("one", "two"):
        node = Explain()(statement=Lemma(source=f"stmt|{proof}")())
        result = asyncio.run(Pipeline(node, store=store).aexecute())
        assert result == Explained(size=4)
    assert CALLS == ["lemma", "explain", "lemma"]


def test_a_param_still_changes_the_key_and_runs_the_step(tmp_path: Path) -> None:
    @dataclass(frozen=True)
    class Scaled(Step[Explained]):
        key_by_result: ClassVar[bool] = True

        def run(self, statement: Statement, factor: int) -> Explained:
            CALLS.append("explain")
            return Explained(size=len(statement.text) * factor)

    node = Scaled()(statement=Lemma(source="stmt|p")(), factor=InputParam[int]("factor"))
    pipeline = Pipeline(node, cache_dir=tmp_path)
    assert pipeline.execute(factor=1) == Explained(size=4)
    assert pipeline.execute(factor=2) == Explained(size=8)
    assert CALLS.count("explain") == 2


def test_key_by_result_is_refused_where_it_cannot_work() -> None:
    with pytest.raises(TypeError, match="FanOutStep"):

        @dataclass(frozen=True, eq=False, kw_only=True)
        class _Fan(FanOutStep[str, int]):  # pyright: ignore[reportUnusedClass]
            key_by_result: ClassVar[bool] = True

    with pytest.raises(TypeError, match="LoopStep"):

        @dataclass(frozen=True, eq=False, kw_only=True)
        class _Loop(LoopStep):  # pyright: ignore[reportUnusedClass]
            key_by_result: ClassVar[bool] = True

    with pytest.raises(TypeError, match="save_result"):

        @dataclass(frozen=True)
        class _Files(Step[Path]):  # pyright: ignore[reportUnusedClass]
            key_by_result: ClassVar[bool] = True

            def run(self) -> Path:
                return Path("x")

            def save_result(self, result: Path, path: Path) -> None:
                path.write_text("x")

            def load_result(self, path: Path) -> Path:
                return path


def test_an_entry_rewritten_since_the_record_was_made_is_not_taken(tmp_path: Path) -> None:
    """A record points at a key. If that key now holds another result, run the step."""
    _run(Explain, "stmt|one", tmp_path)
    earlier = Explain()(statement=Lemma(source="stmt|one")()).content_hash()
    assert earlier is not None
    tmp_path.joinpath(earlier).write_text(Explained(size=99).model_dump_json(indent=2))
    events = Events()
    result = _run(Explain, "stmt|two", tmp_path, events)
    assert result == Explained(size=4)
    assert CALLS == ["lemma", "explain", "lemma", "explain"]
    assert events.named("step.cutoff.hit") == []


class Handle(BaseModel):
    """A model that holds a value pydantic cannot write as JSON."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    handle: object


@dataclass(frozen=True)
class Handles(Step[list[Handle]]):
    """Not cached: its result is a list of models with a live handle."""

    def run(self) -> list[Handle]:
        CALLS.append("handles")
        return [Handle(handle=object())]


@dataclass(frozen=True)
class UseHandles(Step[Explained]):
    key_by_result: ClassVar[bool] = True

    def run(self, handles: list[Handle]) -> Explained:
        CALLS.append("explain")
        return Explained(size=len(handles))


def test_an_upstream_result_that_cannot_be_hashed_runs_the_step_and_does_not_fail(
    tmp_path: Path,
) -> None:
    result = Pipeline(UseHandles()(handles=Handles()()), cache_dir=tmp_path).execute()
    assert result == Explained(size=1)
    assert CALLS == ["handles", "explain"]
