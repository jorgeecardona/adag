"""In-flight dedup: concurrent resolution of one shared StepResult runs its body exactly once.

The per-execute memo only collapses resolutions that do not overlap in time. These tests drive
many threads at one shared node SIMULTANEOUSLY (a start barrier releases them together, and the
body sleeps to widen the memo-miss -> memo-write window), so without the ResolveContext in-flight
registry every racer would miss the memo and run the body. The dedup makes the body run once.
"""

import asyncio
import gc
import threading
import time
import weakref
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from adag import AsyncStep, Config, FanOutStep, NullObserver, Pipeline, Step
from adag.deferred import ResolveContext

# These tests cover max_workers and parallel, which are deprecated and removed in 1.0.
pytestmark = pytest.mark.filterwarnings("ignore::adag.AdagDeprecationWarning")


class Counted(BaseModel):
    value: int


@dataclass
class _Counter:
    """Thread-safe count of how many times a step body ran."""

    count: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def increment(self) -> int:
        with self._lock:
            self.count += 1
            return self.count


@dataclass(frozen=True, eq=False)
class SlowCounting(Step[Counted]):
    """Increments the shared counter once per body run, after a sleep that widens the
    memo-miss -> memo-write window so a missing dedup lets every concurrent racer run.
    """

    counter: _Counter = field(compare=False)

    def run(self, counter: _Counter) -> Counted:
        time.sleep(0.05)
        return Counted(value=counter.increment())


@dataclass(frozen=True, eq=False)
class PassThrough(Step[Counted]):
    """A distinct branch node (eq=False -> identity) that just forwards its shared upstream."""

    def run(self, upstream: Counted) -> Counted:
        return upstream


def test_concurrent_resolve_of_one_stepresult_runs_body_once() -> None:
    """Eight threads resolving the same StepResult at once run its body once and share one instance."""
    counter = _Counter()
    shared = SlowCounting(counter=counter)()
    context = ResolveContext(observer=NullObserver())

    thread_count = 8
    start = threading.Barrier(thread_count)
    results: list[Counted] = []
    results_lock = threading.Lock()

    def worker() -> None:
        start.wait(timeout=3)
        resolved = shared.resolve(context)
        with results_lock:
            results.append(resolved)

    threads = [threading.Thread(target=worker) for _ in range(thread_count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)

    assert counter.count == 1
    assert len(results) == thread_count
    assert len({id(result) for result in results}) == 1


def test_shared_upstream_runs_once_under_concurrent_fan_out() -> None:
    """A shared upstream feeding many concurrent fan-out branches runs its body once, not per branch."""
    counter = _Counter()
    shared = SlowCounting(counter=counter)()
    branch_count = 8
    fan = FanOutStep(
        over={f"branch-{index}": index for index in range(branch_count)},
        factory=lambda key, value: PassThrough()(upstream=shared),
        max_workers=branch_count,
    )()

    results = Pipeline(fan).execute(observer=NullObserver())

    assert counter.count == 1
    assert len(results) == branch_count
    assert all(result.value == 1 for result in results.values())


_SHARED_RUNS = _Counter()


@dataclass(frozen=True)
class SlowShared(Step[Counted]):
    """An upstream whose nodes are equal by content: same class, same field, same key."""

    n: int

    def run(self, n: int) -> Counted:
        time.sleep(0.05)
        _SHARED_RUNS.increment()
        return Counted(value=n)


@dataclass(frozen=True)
class Tagged(Step[Counted]):
    """A branch step. The tag makes every branch key different."""

    tag: int

    def run(self, tag: int, upstream: Counted) -> Counted:
        return Counted(value=upstream.value + tag)


def test_equal_nodes_built_per_branch_run_the_body_once(tmp_path: Path) -> None:
    """Each branch builds its own upstream node. Equal keys mean the body runs once, not per node."""
    _SHARED_RUNS.count = 0
    branch_count = 8
    fan = FanOutStep(
        over={f"branch-{index}": index for index in range(branch_count)},
        factory=lambda key, value: Tagged(tag=value)(upstream=SlowShared(n=1)()),
        max_workers=branch_count,
    )()

    results = Pipeline(fan, cache_dir=tmp_path).execute(observer=NullObserver())

    assert _SHARED_RUNS.count == 1
    assert {key: result.value for key, result in results.items()} == {
        f"branch-{index}": 1 + index for index in range(branch_count)
    }


@dataclass(frozen=True)
class SlowSharedAsync(AsyncStep[Counted]):
    n: int

    async def arun(self, n: int) -> Counted:
        await asyncio.sleep(0.05)
        _SHARED_RUNS.increment()
        return Counted(value=n)


def test_equal_nodes_gathered_on_the_loop_run_the_body_once(tmp_path: Path) -> None:
    """Gathered tasks on two node objects with one key wait for one body run."""
    _SHARED_RUNS.count = 0
    context = ResolveContext(cache_dir=tmp_path, observer=NullObserver())

    async def main() -> tuple[Counted, Counted]:
        return await asyncio.gather(
            SlowSharedAsync(n=1)().aresolve(context), SlowSharedAsync(n=1)().aresolve(context)
        )

    first, second = asyncio.run(main())

    assert _SHARED_RUNS.count == 1
    assert first == second


# --- A body that raises: the callers that waited for it raise its error (FX-9) ---


class _Boom(ValueError):
    """An ``Exception`` subclass: an exception of a built-in class cannot be weakly referenced."""


class _Stop(BaseException):
    """Not an ``Exception``: a body that raises it is not a failure the waiters share."""


@pytest.fixture
def waiters(monkeypatch: pytest.MonkeyPatch) -> threading.Semaphore:
    """A semaphore released each time a thread starts to wait for another thread's body."""
    arrived = threading.Semaphore(0)

    class _CountingEvent(threading.Event):
        def wait(self, timeout: float | None = None) -> bool:
            arrived.release()
            return super().wait(timeout)

    monkeypatch.setattr("adag.deferred.Event", _CountingEvent)
    return arrived


@dataclass(frozen=True)
class GatedFailing(Step[Counted]):
    """Fails after the test opens the gate, so every waiter is in line first.

    The fields are ``Config``, so the step has a cache key and two equal nodes are twins.
    """

    counter: Config[_Counter]
    gate: Config[threading.Event]
    error: Config[type[BaseException]]

    def run(self, counter: _Counter, gate: threading.Event, error: type[BaseException]) -> Counted:
        counter.increment()
        assert gate.wait(timeout=5)
        raise error("boom")


def _gated(
    counter: _Counter, gate: threading.Event, error: type[BaseException] = ValueError
) -> Any:
    return GatedFailing(counter=Config(counter), gate=Config(gate), error=Config(error))()


def _run_threads(
    node: Any, context: ResolveContext, count: int
) -> tuple[list[threading.Thread], list[BaseException]]:
    """Start ``count`` threads that resolve ``node`` and collect what each one raises."""
    errors: list[BaseException] = []
    errors_lock = threading.Lock()

    def worker() -> None:
        try:
            node.resolve(context)
        except BaseException as error:
            with errors_lock:
                errors.append(error)

    threads = [threading.Thread(target=worker) for _ in range(count)]
    for thread in threads:
        thread.start()
    return threads, errors


def _wait_for(arrived: threading.Semaphore, count: int) -> None:
    for _ in range(count):
        assert arrived.acquire(timeout=5)


def test_failing_body_runs_once_and_every_waiter_gets_the_same_error(
    waiters: threading.Semaphore,
) -> None:
    counter, gate = _Counter(), threading.Event()
    shared = _gated(counter, gate)
    context = ResolveContext(observer=NullObserver())
    threads, errors = _run_threads(shared, context, 3)

    _wait_for(waiters, 2)
    gate.set()
    for thread in threads:
        thread.join(timeout=5)

    assert counter.count == 1
    assert len(errors) == 3
    assert all(error is errors[0] for error in errors)


def test_a_call_after_the_wave_runs_the_body_again(waiters: threading.Semaphore) -> None:
    counter, gate = _Counter(), threading.Event()
    shared = _gated(counter, gate)
    context = ResolveContext(observer=NullObserver())
    threads, errors = _run_threads(shared, context, 2)
    _wait_for(waiters, 1)
    gate.set()
    for thread in threads:
        thread.join(timeout=5)

    with pytest.raises(ValueError, match="boom") as later:
        shared.resolve(context)

    assert counter.count == 2
    assert later.value is not errors[0]


def test_three_nodes_that_share_a_failing_upstream_run_it_once(
    waiters: threading.Semaphore,
) -> None:
    counter, gate = _Counter(), threading.Event()
    upstream = _gated(counter, gate)
    downstream = [PassThrough()(upstream=upstream) for _ in range(3)]
    context = ResolveContext(observer=NullObserver())
    errors: list[BaseException] = []

    def worker(node: Any) -> None:
        try:
            node.resolve(context)
        except ValueError as error:
            errors.append(error)

    threads = [threading.Thread(target=worker, args=(node,)) for node in downstream]
    for thread in threads:
        thread.start()
    _wait_for(waiters, 2)
    gate.set()
    for thread in threads:
        thread.join(timeout=5)

    assert counter.count == 1
    assert len(errors) == 3


def test_failing_twins_run_once(waiters: threading.Semaphore) -> None:
    """Two node objects with one key are one flight, so the second one gets the error."""
    counter, gate = _Counter(), threading.Event()

    @dataclass(frozen=True)
    class FailingTwin(Step[Counted]):
        counter: Config[_Counter]
        gate: Config[threading.Event]

        def run(self, counter: _Counter, gate: threading.Event) -> Counted:
            counter.increment()
            assert gate.wait(timeout=5)
            raise ValueError("boom")

    first = FailingTwin(counter=Config(counter), gate=Config(gate))()
    second = FailingTwin(counter=Config(counter), gate=Config(gate))()
    assert first.content_hash() == second.content_hash()
    context = ResolveContext(observer=NullObserver())
    threads, errors = _run_threads(first, context, 1)
    other, other_errors = _run_threads(second, context, 1)
    _wait_for(waiters, 1)
    gate.set()
    for thread in threads + other:
        thread.join(timeout=5)

    assert counter.count == 1
    assert errors + other_errors == [errors[0], errors[0]]


def test_two_classes_with_one_key_do_not_share_an_error(waiters: threading.Semaphore) -> None:
    gate = threading.Event()

    @dataclass(frozen=True, eq=False)
    class Fails(Step[Counted]):
        cache_key = "same"

        def run(self) -> Counted:
            assert gate.wait(timeout=5)
            raise ValueError("boom")

    @dataclass(frozen=True, eq=False)
    class Succeeds(Step[Counted]):
        cache_key = "same"

        def run(self) -> Counted:
            return Counted(value=7)

    context = ResolveContext(observer=NullObserver())
    owner, owner_errors = _run_threads(Fails()(), context, 1)
    results: list[Counted] = []
    waiter = threading.Thread(target=lambda: results.append(Succeeds()().resolve(context)))
    waiter.start()
    _wait_for(waiters, 1)
    gate.set()
    for thread in [*owner, waiter]:
        thread.join(timeout=5)

    assert [type(error) for error in owner_errors] == [ValueError]
    assert results == [Counted(value=7)]


def test_a_body_error_that_is_not_an_exception_is_not_shared(
    waiters: threading.Semaphore,
) -> None:
    counter, gate = _Counter(), threading.Event()
    shared = _gated(counter, gate, _Stop)
    context = ResolveContext(observer=NullObserver())
    threads, errors = _run_threads(shared, context, 3)
    _wait_for(waiters, 2)
    gate.set()
    for thread in threads:
        thread.join(timeout=5)

    assert counter.count == 3
    assert len(errors) == 3
    assert len({id(error) for error in errors}) == 3


def test_the_error_is_freed_after_the_wave(waiters: threading.Semaphore) -> None:
    counter, gate = _Counter(), threading.Event()
    shared = _gated(counter, gate, _Boom)
    context = ResolveContext(observer=NullObserver())
    threads, errors = _run_threads(shared, context, 2)
    _wait_for(waiters, 1)
    gate.set()
    for thread in threads:
        thread.join(timeout=5)
    reference = weakref.ref(errors[0])

    errors.clear()
    gc.collect()

    assert reference() is None


@dataclass(frozen=True, eq=False)
class AsyncGatedFailing(AsyncStep[Counted]):
    """Fails once the test sets the gate. The first run can instead hang, to be cancelled."""

    counter: _Counter = field(compare=False)
    gate: asyncio.Event = field(compare=False)
    hang_first: bool = False

    async def arun(self, counter: _Counter, gate: asyncio.Event, hang_first: bool) -> Counted:
        number = counter.increment()
        if hang_first and number == 1:
            await asyncio.Event().wait()
        await gate.wait()
        if hang_first:
            return Counted(value=number)
        raise ValueError("boom")


async def _let_tasks_start() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


def test_gathered_tasks_run_a_failing_body_once_and_get_the_same_error() -> None:
    async def main() -> tuple[int, list[BaseException]]:
        counter, gate = _Counter(), asyncio.Event()
        node = AsyncGatedFailing(counter=counter, gate=gate)()
        context = ResolveContext(observer=NullObserver())
        tasks = [asyncio.ensure_future(node.aresolve(context)) for _ in range(3)]
        await _let_tasks_start()
        gate.set()
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)
        return counter.count, [outcome for outcome in outcomes if isinstance(outcome, Exception)]

    count, errors = asyncio.run(main())

    assert count == 1
    assert len(errors) == 3
    assert all(error is errors[0] for error in errors)


def test_a_cancelled_owner_hands_the_node_to_a_waiting_task() -> None:
    async def main() -> tuple[int, Counted]:
        counter, gate = _Counter(), asyncio.Event()
        node = AsyncGatedFailing(counter=counter, gate=gate, hang_first=True)()
        context = ResolveContext(observer=NullObserver())
        owner = asyncio.ensure_future(node.aresolve(context))
        waiter = asyncio.ensure_future(node.aresolve(context))
        await _let_tasks_start()
        owner.cancel()
        await _let_tasks_start()
        gate.set()
        value = await waiter
        return counter.count, value

    count, value = asyncio.run(main())

    assert count == 2
    assert value == Counted(value=2)
