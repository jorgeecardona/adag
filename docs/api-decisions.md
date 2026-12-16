# API decisions

This page records what happens to each public name in adag, and why. Use it to check whether a
name you depend on stays, changes or goes, and what to write instead.

It describes adag 0.3.59. The decisions come from a maintainer API review, 2026-11-11.

## Decisions per public name

The decision is one of: keep as-is, keep and document better, redesign, deprecate (with the
replacement), remove.

### Pipelines and steps

| Name | Decision |
|---|---|
| `Pipeline` | Redesign, small: `metadata=` is added (see [Pipeline metadata](#pipeline-metadata-issue-1)). Everything else stays. |
| `Pipeline.aexecute` | Keep. It takes `max_concurrency=` and runs on `aresolve_all(targets, context, max_concurrency=)`, which schedules the graph level by level with one shared memo. |
| `Step` | Keep as-is. |
| `StepResult` | Keep and document better. `aresolve`, `content_hash`, `is_cached` and `load` are public API. |
| `AsyncStep` | Keep and document better: show resolving nodes with `aresolve`. |
| `CachedStep` | Deprecate. Replacement: `Step`, plus `save_result` / `load_result` for a custom format. |
| `SerializableStep` | Keep and document better: state what a subclass must implement (see [SerializableStep contract](#serializablestep-contract)). |
| `BatchStep` | Keep. It does not inherit the `CachedStep` path methods. A batch step that needs a custom result format overrides `save_result` and `load_result`. |
| `BatchItem` | Keep as-is. |
| `FanOutStep` | Keep as-is. |
| `WriteJSONL` | Keep as-is. Review at 1.0. |

### Inputs and values

| Name | Decision |
|---|---|
| `InputParam` | Keep as-is. |
| `Config` | Keep as-is. |
| `FileSource` | Keep as-is. |
| `JSONLSource` | Keep as-is. |
| `DirSource` | Keep as-is. |
| `LinesSource` | Keep as-is. Review at 1.0. |
| `Deferred` | Keep as-is. |
| `ResolveContext` | Keep and document better: a caller builds one to call `aresolve`. |
| `Progress` | Keep as-is. |
| `Parameter` | Deprecate. Replacement: `InputParam(name, value_type=T)`. |
| `StepMode` | Deprecate. Replacement: your own enum. adag never reads it. |

### Caches

| Name | Decision |
|---|---|
| `ItemCache` | Keep as-is. It takes 3 positional arguments, `(cache_dir, namespace, schema)`, and all 3 are required. The order is frozen. New parameters are keyword-only (`store=` is one). |
| `ItemCache.key`, `save`, `load`, `exists`, `partition`, `list_keys`, `collect` | Keep as-is. |
| `ItemCache.mark_inflight`, `clear_inflight`, `inflight_keys` | Keep as-is. `BatchStep` and `partition` use them. |
| `hash_scalar`, `hash_list` (in `adag.hashing`) | Keep as-is. The bytes are the same as in the first import, so keys built with them stay valid. |
| `StepResult._done_path` | Removed, stays removed. Replacement: `StepResult.is_cached(cache_dir, params)`. |

### Observers

| Name | Decision |
|---|---|
| `PipelineObserver` | Keep and document better: the typed hook pattern is on the Observers page (see [Observer hooks](#observer-hooks-issue-3)). |
| `NullObserver` | Keep as-is. |
| `LoggingObserver` | Keep as-is. |
| `RunTreeObserver` | Keep as-is. Review at 1.0. |
| `current_observer` | Keep as-is. |
| `observing` | Keep as-is. |
| `NullObserver.on_embedding`, `on_model_refused` | Deprecate. Replacement: a typed hook. |

### Visualization

| Name | Decision |
|---|---|
| `dag` | Keep as-is. |
| `render_pipeline_svg` | Keep as-is. |
| `SvgOptions` | Keep as-is. |
| `walk` | Keep as-is. |
| `SVG` | Keep as-is. `dag` returns it and a notebook renders it through `_repr_svg_`. |
| `NodeMetadata`, `compute_state`, `_render_graph_svg` and other private names that old code imports | Keep working until 1.0. |

### Execution and dispatch

| Name | Decision |
|---|---|
| `Executor`, `LocalExecutor`, `AsyncExecutor`, `LocalAsyncExecutor` | Keep as-is. |
| `BranchDispatcher` | Keep. `dispatch_all` is the protocol. A dispatcher with only `dispatch` works until 1.0 and warns. |
| `InlineDispatcher`, `SubprocessDispatcher`, `BranchPolicy`, `BranchRef` | Keep as-is. |
| `BranchJob`, `JobState`, `JobStatus` (in `adag.dispatch`) | Keep as-is. |
| `BatchDispatcher` | Removed, stays removed. Replacement: `RemoteDispatcher` with a `JobBackend`. |
| `StepOutput` | Removed, stays removed. Nothing returned one. |

### Errors and helpers

| Name | Decision |
|---|---|
| `CyclicPipelineError`, `UnboundInputError`, `FanOutBranchError`, `StepTimeout`, `UnhashableValueError` | Keep as-is. The names and base classes are frozen. |
| `BranchExecutionError` | Deprecate. Replacement: `FanOutBranchError`. adag no longer raises it. |
| `atomic_write_text` (in `adag.io`) | Keep and document: a `save_result` override needs it. |
| `is_list` (in `adag.hashing`) | Keep as-is. |
| `Out` (in `adag.step`) | Keep as-is. |

## Result cache for a step whose result is not one JSON document (issue #2)

Decision: adag gives the step one path under the node key. The step writes a file or a directory
there and reads it back. This is `Step.save_result` and `Step.load_result`. They ship in 0.3.x.

### What `CachedStep` does

Checked at the first import and at 0.3.59:

- `Pipeline` never calls `CachedStep.save`, `load` or `validate`. Inside a pipeline, adag writes
  the result as one JSON document under the node key.
- The `CachedStep` methods run only when your code calls them. They key on the step hash:
  `output_path(cache_dir)` is `cache_dir/<step hash>`.
- The step hash does not include the inputs. Two calls with different inputs share one file.

This script shows the stale read:

```python
step = Double()  # a CachedStep with run(x) -> 2 * x
step.save(step.run(x=1), cache_dir)
step.is_cached(cache_dir)  # True, also when you are about to run x=2
step.load(cache_dir)  # the result for x=1
```

### What a replacement needs

An override builds its path from `output_path(cache_dir)` alone. The result can be one JSONL
file, one file in a custom format, a file plus a sidecar, or a directory of partitions. No step
needs a general path API. Each needs one location that adag picks, and control of what goes in
it.

### The key: node key, not step hash

Decision: the path is `cache_dir/<node key>`. The node key is the hash adag already computes for
every node: step hash, plus each input, plus the run's params.

- The node key fixes the stale read above. The same step with different inputs gets different
  paths.
- The step hash stays only in the deprecated `CachedStep` methods, so old code reads the files it
  wrote.
- A step cannot compute the node key by itself: it does not know its inputs. So adag passes the
  path in. The step never builds it.

### The methods

```python
class Step(Generic[Out]):
    def save_result(self, result: Out, path: Path) -> None: ...
    def load_result(self, path: Path) -> Out: ...
```

Rules:

- `path` does not exist when `save_result` runs. Create it as a file or as a directory.
- adag passes a temporary path and renames it into place after `save_result` returns. Then it
  writes `<node key>.done`. A crash leaves no half-written result.
- `load_result` raises any exception for an entry that is not valid. adag treats that as a cache
  miss and runs the step again. This replaces `validate`.
- Override both methods or neither. Overriding one raises `TypeError` when the class is defined.
- A step that overrides them needs `cache_dir`. A `CacheStore` holds text only. A run with a
  store and no `cache_dir` raises `ValueError` before the step body runs.
- The run returns `load_result(path)`, not the object `run()` returned. A fresh run and a cached
  run then give downstream steps the same value.

The four shapes map to it like this:

| Shape | `save_result` writes | `load_result` reads |
|---|---|---|
| JSONL | `path` as one file, line by line | `path`, by streaming |
| Custom single file | `path` as one file | `path` |
| File plus sidecar | `path/` as a directory holding both files | only the sidecar |
| Directory of partitions | `path/` as a directory | the files in it |

### BatchStep

Decision: no second base class. `BatchStep` is a `Step`, so a batch step that needs a custom
result format overrides `save_result` and `load_result` for the assembled result. The item cache
is separate and unchanged.

### Migration for `CachedStep` subclasses

For a class that only defines `run`:

1. Change the base from `CachedStep[X]` to `Step[X]`.

Nothing else changes. `Step` infers the result type the same way, and the pipeline caches both
the same way.

For a class that overrides the path methods:

1. Change the base to `Step[X]`.
2. Rename `save(self, result, cache_dir)` to `save_result(self, result, path)`. Write to `path`
   where the old body wrote to `self.output_path(cache_dir)`.
3. Rename `load(self, cache_dir)` to `load_result(self, path)`. Read from `path`.
4. Delete `validate`. Move its check into `load_result` and raise when it fails.
5. Delete your own `is_cached` / `load` / `run` / `save` sequence. Wire the step into a
   `Pipeline` and call `execute`.
6. Expect each migrated step to compute once more. Old files are under the step hash and new
   ones are under the node key. adag does not move them.

Until 1.0, the old methods keep working:

- `CachedStep` has `output_path`, `is_cached`, `is_partial`, `save`, `load`, `validate` and
  `metadata`.
- Subclassing `CachedStep[...]` directly warns once per class.
- `BatchStep` does not inherit these methods. A batch step that needs them lists both bases:

```python
@dataclass(frozen=True)
class MyBatch(BatchStep[Total, Item], CachedStep[Total]): ...
```

### Result paths and stores

A step with a path result needs `cache_dir`. A dispatched branch gets a `cache_dir` only when the
pipeline has no store, so such a step does not run on a worker of a pipeline that has a store.
The fix is open:
[the issue](https://gitlab.com/cardona-oss/adag/-/blob/main/docs/issues/24-11-2026-save-result-path-does-not-run-in-a-dispatched-branch-with-a-store.md).

## Pipeline metadata (issue #1)

Decision: `Pipeline(..., metadata=...)` takes any JSON value, owned by the caller. `save` writes
it to `pipeline.json` under `"metadata"`. `from_directory` reads it back into
`pipeline.metadata`. It ships in 0.3.x.

The need is a round trip: set it at construction, find it after loading.

`kind` already has this shape (a `str | None` written when set and read back), but it names the
pipeline type. Do not store caller data in it.

## Observer hooks (issue #3)

Decision: adag has no domain hooks. A caller declares a typed hook with a `Protocol` and one
function. The Observers page documents the pattern. `on_event` keeps its `dict[str, Any]`
payload.

A hook must work both as `context.observer.<hook>(...)` inside a step's `execute` and as
`current_observer().<hook>(...)` from a module-level function. The pattern works from both
places because it takes the observer as an argument:

```python
from typing import Protocol, runtime_checkable

from adag import PipelineObserver, current_observer


@runtime_checkable
class VectorObserver(Protocol):
    def on_vector(self, vector: list[float]) -> None: ...


def send_vector(observer: PipelineObserver, vector: list[float]) -> None:
    """Call ``on_vector`` when the observer has it. Do nothing otherwise."""
    if isinstance(observer, VectorObserver):
        observer.on_vector(vector)


# Inside Step.execute(self, context, ...):
#     send_vector(context.observer, vector)
# Inside any function called by a step:
#     send_vector(current_observer(), vector)
```

A plain `NullObserver` still works with such a step, and a strict type checker sees
`list[float]`, not `Any`.

## SerializableStep contract

Decision: document the contract on the Save and load page. The code does not change.

- A subclass must set `kind`. adag raises `TypeError` at class definition when it is missing.
- `save_artifacts` has a default. It writes `step.json` with `kind` and the `spec` field.
- `from_directory` has a default. It rebuilds `cls(spec=...)`, or `cls()` without a spec. A step
  with another required field needs its own `from_directory`. Without one, `save()` raises
  `TypeError` before it writes `pipeline.json`.

A step that is never saved and loaded should subclass `Step`.

## Deprecation policy

A user with no version pin cannot choose when they upgrade. A rule of the form "deprecated in
0.3, removed in 0.4" protects only a user who pins a version.

### How long a deprecated name works

1. Every name of the first import works until 1.0. `tests/test_compat_b62b906.py` fails when
   one stops resolving. The two exceptions are `BatchDispatcher` and `StepOutput`.
2. A deprecated name is removed in 1.0 at the earliest, never in a 0.x release.
3. Until the maintainer says the API shape is settled, any release may carry a breaking change.
   After that, a breaking change ships only in a minor release (`0.N.0`), never in a patch release.
4. A change to the cache key format raises `adag.hashing.KEY_FORMAT`. A test pins the keys
   (`tests/test_key_golden.py`). The changelog line says which caches recompute: step results,
   item caches or both.
5. 1.0 is not released while a known user runs an unpinned adag.

Because of rule 3, pin an exact version: `adag==0.3.59`, not `adag>=0.3,<0.4`.

### How a notebook user finds out

Python hides `DeprecationWarning` unless the code that triggers it is in `__main__`. Checked on
Python 3.15:

- A notebook cell that subclasses `CachedStep` shows the warning.
- A module that the notebook imports, and that subclasses `CachedStep`, shows nothing.

Decisions:

1. adag warnings use one category, `AdagDeprecationWarning`. It subclasses `FutureWarning`, so
   Python shows it by default from any module. NumPy does the same with
   `VisibleDeprecationWarning`. A test that asserts `DeprecationWarning` does not see it.
2. Every message names the replacement and the removal version in one line. Example:
   `CachedStep is deprecated: subclass Step[...]. Removed in 1.0.`
3. A class warns once at class definition, one warning per class. A hook that runs per item
   warns once per process.
4. To list every deprecated use in a project, run its code with the warning as an error:

```bash
python -W error::FutureWarning -m pytest
```

In a notebook with no tests, put this in the first cell:

```python
import warnings

warnings.simplefilter("default")
```

### Release notes

Every release that deprecates or breaks something has, in `CHANGELOG.md`:

- a "Deprecated" list: the name, the replacement, the removal version,
- a "Migration" entry for each breaking change, with the code before and after,
- this sentence: "adag deprecations protect you only if you pin a version, for example
  `adag==0.3.59`. An editable or unpinned install gets every change on the day it is made."

### Python version

Decision: support Python 3.12. `Out` takes
`TypeVar` from `typing_extensions`. CI runs the tests on 3.12 and 3.13.

## Breaking changes since the first import

Status is at 0.3.59. "Restored" means code written for the first import runs again.

| Change | Shipped in | Status at 0.3.59 |
|---|---|---|
| `CachedStep` path methods removed | 0.2.5 | Restored, deprecated |
| `BatchStep` no longer inherits the path methods | 0.2.5 | Not restored |
| Observer hooks `on_embedding`, `on_model_refused` removed | 0.2.5 | Restored at run time as no-ops on `NullObserver`. Not on the `PipelineObserver` protocol. |
| Extra pipeline manifest field | First import | Restored as `metadata=` |
| Dispatcher protocol is `dispatch_all` | 0.2.11 | Old dispatchers adapted, with a warning |
| Cache key format changed | 0.2.0 | Permanent |
| Unhashable step field raises | 0.2.0 | Permanent |
| Top-level names removed | 0.2.5 | Restored |
| `Parameter`, `StepMode`, `BranchExecutionError` removed | 0.2.5 and later | Restored, deprecated |
| `Step.produces`, `accepts`, `accepts_from` removed | After 0.2.5 | Restored |
| Double wiring raised `TypeError` | After 0.2.5 | Warns again. Becomes `TypeError` in 1.0. |
| `StepResult._done_path` removed | 0.2.x | Not restored (private) |
| `BatchDispatcher`, `StepOutput` removed | 0.2.5 and later | Stay removed |

### CachedStep path methods

Status: restored. `output_path`, `is_cached`, `is_partial`, `save`, `load`, `validate` and
`metadata` work as in the first import, keyed on the step hash.

One difference: the default `validate` returns `False` for an empty file. It returned `True`
before.

Migration: none needed now. See
[Migration for CachedStep subclasses](#migration-for-cachedstep-subclasses).

### BatchStep path methods

Status: not restored. `BatchStep` extends `Step`, so `output_path`, `save`, `load` and
`validate` do not exist on it. An override that calls `self.output_path(...)` raises
`AttributeError`.

Migration: override `save_result` and `load_result`, or add `CachedStep[T]` as a second base
(see the example above).

### Observer domain hooks

Status: partly restored.

- An observer subclass that defines `on_embedding` or `on_model_refused` is called as before.
- `NullObserver` has both as no-ops that warn once per process.
- `PipelineObserver` does not declare them. Under a strict type checker,
  `context.observer.on_embedding(...)` is an error.

Migration: declare a typed hook (see [Observer hooks](#observer-hooks-issue-3)).

### Pipeline manifest field

Status: restored as `metadata=`. The first public import has no such parameter. `Pipeline`
writes `steps`, `edges`, `parameters`, `output` and `kind`, and `metadata` when you set it.

`from_directory` ignores manifest keys it does not know. An extra field is dropped without an
error.

Migration: pass the value as `metadata=`.

### Dispatcher protocol

Status: adapted.

- A dispatcher that has only `dispatch(branch, sub, context)` still runs. adag calls it with one
  thread per branch and warns.
- `BranchPolicy` keeps `max_retries`, `timeout_seconds`, `poll_interval_seconds` as its first
  three fields, in that order.
- `adag resolve-branch --param KEY=VALUE` works again, with a warning. Use `--params-json`.

Not restored:

- `BatchDispatcher` is gone. Use `RemoteDispatcher(backend)` with your own `JobBackend`.
- `SubprocessDispatcher` runs at most one process per CPU. It ran one per branch before. Pass
  `max_concurrent=` to change it.
- `timeout_seconds` counts from when the job starts running, not from when it is submitted.
- adag raises `FanOutBranchError`, never `BranchExecutionError`.

Migration: implement `dispatch_all(branches, context)` and return `{branch.key: result}`.

### Cache key format

Status: permanent. The old format gave two different inputs the same key in some cases, so it
cannot come back. `KEY_FORMAT` is 3 at 0.3.59.

What recomputes after an upgrade from the first import:

- Every step result. The step hash and the node key both changed.
- Every `BatchStep` item whose key adag derives (`items_data`). The item key includes the step
  hash. Each of those items runs `process_item` again. If `process_item` is a paid call, the
  upgrade costs one full run of every batch step.

What does not recompute:

- Items saved under a key you built with `ItemCache.key(*parts)`. That method and the on-disk
  layout (`<cache_dir>/.items/<namespace>/<key>.json`) are unchanged.
- Items of a `BatchStep` that overrides `items()` with keys that do not include the step hash.

Migration: there is no tool that moves old entries. Do one of these:

1. Keep the old cache directory and run the old version against it until the paid results are
   no longer needed.
2. Budget one full recompute, and upgrade once.

### Unhashable step fields

Status: permanent. `Step.strict_content_hash` is `True` by default. It was `False` on `Step`
and `True` on `CachedStep`. A field the key cannot hash raises `UnhashableValueError`.

Migration: wrap an execution-only value in `Config(...)`, or set `strict_content_hash = False`
on the class.

## Questions that are decided

- `ItemCache` arguments: keep 3 required positional arguments, `(cache_dir, namespace, schema)`.
  adag adds no defaults.
- `validate`: it is folded into `load_result`. A step raises there for an entry that is not
  valid, and adag runs the step again. There is no separate validity check.
- Class-definition warning: a `CachedStep` subclass warns once per class, at class definition.
- `WriteJSONL`, `LinesSource`, `RunTreeObserver`: keep. Nothing is removed before 1.0. Review
  them at 1.0.

## Question that is open

- Path results and stores: a remote fan-out worker that writes to a store URL cannot hold a path
  result. Is a clear error enough, or do workers need a shared directory option? See
  [the issue](https://gitlab.com/cardona-oss/adag/-/blob/main/docs/issues/24-11-2026-save-result-path-does-not-run-in-a-dispatched-branch-with-a-store.md).
