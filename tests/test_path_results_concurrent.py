"""Two writers of one path result (a directory or a file) do not break each other (FX-8).

A second writer starts while the first is still writing, because a rerun began while an orphan
job still ran. The tests make the overlap exact: a hook inside ``save_result`` or around the
marker write runs the second writer at the chosen point, so no test depends on timing.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from adag import InputParam, Step
from adag import step as step_module

PARAMS = {"n": 1}
HOOKS: list[Callable[[], None]] = []


@pytest.fixture(autouse=True)
def clear_hooks() -> None:
    HOOKS.clear()


def _fire() -> None:
    """Run the next queued hook once, so a nested writer does not fire it again."""
    if HOOKS:
        HOOKS.pop(0)()


@dataclass(frozen=True)
class Dir(Step[Path]):
    """A directory result. ``save_result`` fires a hook after it has written the directory."""

    def run(self, n: int) -> Path:
        return Path(f"/nonexistent/{n}")

    def save_result(self, result: Path, path: Path) -> None:
        path.mkdir()
        path.joinpath("part-0.txt").write_text(result.name)  # tells the writers apart
        path.joinpath("part-1.txt").write_text("1")
        _fire()

    def load_result(self, path: Path) -> Path:
        if not path.joinpath("part-1.txt").exists():
            raise ValueError("incomplete")
        return path


@dataclass(frozen=True)
class File(Step[list[int]]):
    """A file result."""

    def run(self, n: int) -> list[int]:
        return list(range(n))

    def save_result(self, result: list[int], path: Path) -> None:
        path.write_text(json.dumps(result))
        _fire()

    def load_result(self, path: Path) -> list[int]:
        return json.loads(path.read_text())


def _writer(step: Step[Any], cache_dir: Path, result: Any) -> Callable[[], Any]:
    node = step(n=InputParam[int]("n"))
    return lambda: node._save_path(result, cache_dir, PARAMS)  # pyright: ignore[reportPrivateUsage]


def _key(step: Step[Any]) -> str:
    key = step(n=InputParam[int]("n")).content_hash(params=PARAMS)
    assert key is not None
    return key


def _left_over(cache_dir: Path) -> list[str]:
    return sorted(p.name for p in cache_dir.iterdir() if ".tmp-" in p.name or ".old-" in p.name)


def test_a_second_writer_that_finished_first_is_kept(tmp_path: Path) -> None:
    """The second rename finds a full directory (ENOTEMPTY). It keeps it, and does not raise."""
    step = Dir()
    HOOKS.append(_writer(step, tmp_path, Path("b")))
    final = _writer(step, tmp_path, Path("a"))()
    key = _key(step)
    assert final == tmp_path / key
    assert final.joinpath("part-0.txt").read_text() == "b"  # the entry already there is kept
    assert sorted(p.name for p in final.iterdir()) == ["part-0.txt", "part-1.txt"]
    assert tmp_path.joinpath(key + ".done").exists()
    assert _left_over(tmp_path) == []


def test_two_file_writers_leave_one_complete_file(tmp_path: Path) -> None:
    step = File()
    HOOKS.append(_writer(step, tmp_path, [0]))
    assert _writer(step, tmp_path, [0])() == [0]
    key = _key(step)
    assert json.loads(tmp_path.joinpath(key).read_text()) == [0]
    assert tmp_path.joinpath(key + ".done").exists()
    assert _left_over(tmp_path) == []


def test_an_invalid_entry_is_replaced(tmp_path: Path) -> None:
    step = Dir()
    key = _key(step)
    broken = tmp_path / key
    broken.mkdir()
    broken.joinpath("part-0.txt").write_text("0")  # no part-1: load_result rejects it
    tmp_path.joinpath(key + ".done").write_text("")
    final = _writer(step, tmp_path, Path("x"))()
    assert sorted(p.name for p in final.iterdir()) == ["part-0.txt", "part-1.txt"]
    assert tmp_path.joinpath(key + ".done").exists()
    assert _left_over(tmp_path) == []


def test_a_writer_between_the_rename_and_the_marker_does_not_break_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Writer B runs after A's rename and before A's marker. A still loads its own entry."""
    step = Dir()
    second = _writer(step, tmp_path, Path("b"))
    real = step_module.atomic_write_text
    seen: list[str] = []

    def write(path: Path, text: str) -> None:
        if not seen:
            seen.append("b")
            second()  # B finds A's directory in place and keeps it
        real(path, text)

    monkeypatch.setattr(step_module, "atomic_write_text", write)
    final = _writer(step, tmp_path, Path("a"))()
    key = _key(step)
    assert final == tmp_path / key
    assert final.joinpath("part-0.txt").read_text() == "a"  # B kept A's entry
    assert tmp_path.joinpath(key + ".done").exists()
    assert _left_over(tmp_path) == []


def test_a_reader_sees_a_whole_entry_or_a_miss_while_a_writer_replaces_one(
    tmp_path: Path,
) -> None:
    """While A replaces an invalid entry, a reader in ``save_result`` never loads a partial one."""
    step = Dir()
    key = _key(step)
    node = step(n=InputParam[int]("n"))
    broken = tmp_path / key
    broken.mkdir()
    tmp_path.joinpath(key + ".done").write_text("")
    seen: list[object] = []
    HOOKS.append(lambda: seen.append(node.try_load(tmp_path, PARAMS)))
    _writer(step, tmp_path, Path("x"))()
    assert seen == [None]  # the entry was invalid, so the reader missed instead of crashing
    assert node.try_load(tmp_path, PARAMS) == tmp_path / key
