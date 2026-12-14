"""``aresolve``: gathered calls that share a node run its body once."""

import asyncio
from dataclasses import dataclass

import pytest
from pydantic import BaseModel

from adag import AsyncStep, NullObserver, ResolveContext


class Num(BaseModel):
    value: int


CALLS: list[str] = []


@dataclass(frozen=True)
class Shared(AsyncStep[Num]):
    async def arun(self) -> Num:
        CALLS.append("shared")
        await asyncio.sleep(0.01)
        return Num(value=1)


@dataclass(frozen=True)
class Flaky(AsyncStep[Num]):
    async def arun(self) -> Num:
        CALLS.append("flaky")
        await asyncio.sleep(0.01)
        if CALLS.count("flaky") == 1:
            raise RuntimeError("first attempt fails")
        return Num(value=2)


@dataclass(frozen=True)
class Use(AsyncStep[Num]):
    offset: int = 0

    async def arun(self, up: Num, offset: int) -> Num:
        return Num(value=up.value + offset)


def test_shared_upstream_runs_once_under_gather() -> None:
    CALLS.clear()
    shared = Shared()()
    a, b = Use(offset=1)(up=shared), Use(offset=2)(up=shared)
    context = ResolveContext(observer=NullObserver())

    async def main() -> list[Num]:
        return list(await asyncio.gather(a.aresolve(context), b.aresolve(context)))

    results = asyncio.run(main())
    assert [r.value for r in results] == [2, 3]
    assert CALLS == ["shared"]


def test_failed_owner_hands_its_error_to_the_waiter() -> None:
    """The waiter raises the owner's error and does not run the body again (FX-9)."""
    CALLS.clear()
    flaky = Flaky()()
    a, b = Use(offset=1)(up=flaky), Use(offset=2)(up=flaky)
    context = ResolveContext(observer=NullObserver())

    async def main() -> list[object]:
        return list(
            await asyncio.gather(a.aresolve(context), b.aresolve(context), return_exceptions=True)
        )

    results = asyncio.run(main())
    assert isinstance(results[0], RuntimeError)
    assert results[1] is results[0]
    assert CALLS == ["flaky"]


def test_waiter_cancellation_propagates() -> None:
    CALLS.clear()
    shared = Shared()()
    context = ResolveContext(observer=NullObserver())

    async def main() -> None:
        owner = asyncio.create_task(shared.aresolve(context))
        await asyncio.sleep(0)
        waiter = asyncio.create_task(shared.aresolve(context))
        await asyncio.sleep(0)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert (await owner).value == 1

    asyncio.run(main())


def test_memo_entry_for_another_node_with_the_same_id_is_a_miss() -> None:
    """A context that outlives its graph cannot return one node's result for another."""
    CALLS.clear()
    node = Shared()()
    other = Shared()()
    context = ResolveContext(observer=NullObserver())
    # Simulate id reuse: an entry under node's id that belongs to a different node.
    context._resolved[id(node)] = (other, Num(value=99))
    assert asyncio.run(node.aresolve(context)).value == 1
    assert node.resolve(context).value == 1
    assert CALLS == ["shared"]
