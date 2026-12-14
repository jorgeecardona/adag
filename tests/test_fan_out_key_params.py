"""A ``FanOutStep`` node key follows the ``InputParam`` values its branches read."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from adag import FanOutStep, InputParam, Pipeline, Step, Template

pytestmark = pytest.mark.filterwarnings("ignore::adag.AdagDeprecationWarning")

CALLS: list[str] = []


class Number(BaseModel):
    value: int


@dataclass(frozen=True)
class Scale(Step[Number]):
    """A branch step that reads an ``InputParam`` as its ``factor`` input."""

    def run(self, item: int, factor: int) -> Number:
        CALLS.append("scale")
        return Number(value=item * factor)


@dataclass(frozen=True)
class Total(Step[Number]):
    """The cached step downstream of the fan-out."""

    def run(self, numbers: dict[str, Number]) -> Number:
        CALLS.append("total")
        return Number(value=sum(number.value for number in numbers.values()))


factor = InputParam[int].with_default("factor", 2)


def _factory(_key: str, item: int) -> Any:
    return Scale()(item=item, factor=factor)


def _build(_key: str, item: int) -> Any:
    return Scale()(item=item, factor=factor)


def _static_fan_out() -> Any:
    return FanOutStep[str, Number](over={"a": 1, "b": 2}, factory=_factory)()


def _template_fan_out() -> Any:
    return FanOutStep[str, Number](over={"a": 1, "b": 2}, template=Template(build=_build))()


@pytest.mark.parametrize("make", [_static_fan_out, _template_fan_out], ids=["factory", "template"])
def test_fan_out_key_changes_with_the_param_its_branches_read(make: Any) -> None:
    node = make()
    assert node.content_hash(params={"factor": 3}) != node.content_hash(params={"factor": 4})
    assert node.content_hash(params={"factor": 3}) == node.content_hash(params={"factor": 3})
    # The default is the value of a run that passes nothing.
    assert node.content_hash() == node.content_hash(params={"factor": 2})
    assert node.explain_key({"factor": 3}).key == node.content_hash(params={"factor": 3})


@pytest.mark.parametrize("make", [_static_fan_out, _template_fan_out], ids=["factory", "template"])
def test_step_downstream_of_a_fan_out_runs_again_when_the_param_changes(
    make: Any, tmp_path: Path
) -> None:
    CALLS.clear()
    pipeline = Pipeline(output=Total()(numbers=make()), cache_dir=tmp_path)

    assert pipeline.execute(factor=3).value == 9
    assert pipeline.execute(factor=4).value == 12
    assert CALLS.count("total") == 2
