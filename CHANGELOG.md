# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Removed

- `NullObserver.on_embedding` and `on_model_refused`. A call to one of them raises
  `AttributeError`. Declare a typed hook instead: see
  [typed hooks](https://cardona-oss.gitlab.io/adag/observers/#typed-hooks-for-your-own-values).

### Changed

- Pin adag to an exact version, for example `adag==0.3.59`. Until the API shape is settled, any
  release may carry a breaking change. A change to the cache key format raises `KEY_FORMAT` and
  its changelog line says which caches recompute. See
  [API decisions](https://cardona-oss.gitlab.io/adag/api-decisions/).
- Two nodes of one step class with the same cache key run once in a run and share one result
  object. Before, `execute`, `resolve` and gathered `aresolve` ran both unless a store held the
  first result. Nodes that differ only in a `Config` field, or in a field that
  `strict_content_hash = False` skips, now share one result too, and so does a random or
  side-effect step. Add a field that differs to run them separately. A `LoopStep` round that
  starts from a state already seen in the run is not run again. A run without a cache now
  computes cache keys: it reads input files to hash them, calls a fan-out factory one more time
  per item, and calls each `content_hash` you defined. A key that cannot be computed does not
  fail such a run. See
  [equal nodes](https://cardona-oss.gitlab.io/adag/caching/#equal-nodes-run-once) (#21).
- `RedisCacheStore`, and `SqlCacheStore` on any database but SQLite, no longer block the event
  loop under `aexecute`, `aresolve` and `aresolve_all`: their calls run in a thread. A client you
  pass must be safe to call from several threads. Set `store.runs_on = "loop"` for the old
  behaviour (#20).
- Your own cache store can set `runs_on = "thread"` to get the same (#20).
- `Pipeline.resolve` takes `target` by position only, so a pipeline may have an `InputParam`
  named `target`. Change `resolve(target=node)` to `resolve(node)` (#17).
- When a shared upstream step raises, the threads or tasks that were waiting for it now raise
  the same error and do not run the body again. Before, each waiter ran the body itself, so a
  failing API call ran once per waiter. A call that reaches the node after the first one has
  failed still runs the body. A cancelled first task is not a failure: a waiter resolves the node
  itself. This applies to `resolve`, `aresolve` and `aresolve_all` (FX-9).
- Two runs that write the same file or directory result (`save_result`) at once no longer break
  each other. Before, the second run could fail on `ENOTEMPTY`, or leave a `.done` marker next to
  a half-deleted directory. Now a complete entry that is already there is kept and loaded. Only an
  entry that `load_result` rejects is replaced (FX-8).
- `SqlCacheStore.set` no longer raises a unique violation when two writers set the same new key
  at once on PostgreSQL. It updates the row, inserts when there is none, and updates again if
  another writer inserted first. Before, it deleted then inserted. On PostgreSQL, 8 threads
  writing one new key made 276 of 320 `set` calls raise (FX-10).
- A step can set `key_by_result = True` to stop the cascade of reruns. When an upstream step runs
  again but its result is the same as before, the step takes its earlier result and does not run.
  adag sends a `step.cutoff.hit` event. It works with a `BaseModel` result and a `store` or a
  `cache_dir`. A `FanOutStep`, `LoopStep`, `BatchStep` or a step with `save_result` cannot set it.
  A store with `runs_on = "thread"` gets it on `execute` and `resolve` only for now. See
  [early cutoff](https://cardona-oss.gitlab.io/adag/caching/#stop-the-cascade-key_by_result) (KY-4).
- The key of a `FanOutStep` node now follows the value of an `InputParam` that its branches read,
  with a `factory` or a `template`. Before, changing only that param left the node key and every
  step downstream of it unchanged, so a cached downstream step served a result computed with the
  old value. A fan-out whose branches read no `InputParam` keeps its key. A result saved by a run
  that passed a value for such a param is not found again and runs once more. `KEY_FORMAT` does
  not change. `Template.hash` takes the run's `params` as an optional argument.
- `execute(x=None)` for an `InputParam` with a default now has the cache key of the default.
  Before, the step ran with the default but the key hashed `None`, so one result was saved under
  two keys. A result saved by a run that passed an explicit `None` is not found again and the step
  runs once more. `KEY_FORMAT` does not change.
- Every cache key changes once on upgrade (`KEY_FORMAT` is now 3). The `code` part of a key is a
  digest of the syntax tree of the step class, not of its source text. A comment, a blank line,
  formatting or a docstring edit no longer changes the key. Results saved by earlier releases
  recompute. To keep them, set `code_version` on each step class to its old digest before you
  upgrade. See
  [cache keys](https://cardona-oss.gitlab.io/adag/cache-keys/#upgrade-from-a-release-before-the-syntax-tree-digest)
  (#25).
- In the `blueprint` style, an edge that branches off a run it shares with another edge of the
  same source now has a square corner and a dot, as in a circuit. Edges of different sources still
  cross without a dot.
- The default look of `dag()` changed. It is now "blueprint": mono type, rounded corners, right-angle
  edges, a state square with the state word, and the cache key in each box. Pass
  `SvgOptions(style="classic")` to keep the colours and box shapes of 0.3.22. Corners are rounded
  (boxes 8 px, terminals and tabs 6 px, edge bends 14 px).
- Edges no longer run under boxes (`blueprint` and `band`). Each edge is routed on its own: fewest
  bends first, then the shortest way. It drops straight when the way is free. Else it leaves the
  bottom of its source, drops down a free channel and goes sideways into the face of its target, with
  the arrow pointing sideways. Only when no channel exists does it end on the top of the target. No
  staircases, no shared trunks, and sideways runs of different edges are at least 12 px apart.
  Bends on the training example fell from 108 to 21, and a graph of 40 nodes draws in about 0.1 s
  instead of seconds.
- Edges of one source branch and never merge: edges that leave one step share one trunk and split at
  a corner. Edges of different sources keep their sideways runs 12 px apart, down to 4 px when a
  wider gap would cost another bend. An edge has at most four bends (blueprint) or two curves
  (band). Edges of different sources can still cross.
- In `band`, a long sideways move is one long, gentle S, not a short hook. `band` keeps 22 px
  between two sideways moves so the curves have room, and it no longer ends an edge on the side
  of a box.
- `style="classic"` is the drawing of 0.3.22 again: the same layout, the same curved edges, inputs
  as ellipses and boxes where they were. It ignores `inputs`, `density` and `corners`. It stays slow
  on big graphs (about a second for 12 nodes). Colours as variables, data attributes, text escaping
  and the output edge for a labelled final step stay fixed.
- Input nodes (`inputs="terminals"`, the default; `blueprint` and `band`) all sit in the top row, ordered by
  where their steps are, with their edges running down to the steps. The compact density also uses
  input nodes now, not labels to the left of the step. `tabs` and `rows` keep their folded forms.
- A graph with no cache state (`dag()` without `cache_dir`) is drawn in neutral colours with no state
  word. Colour appears when you pass `cache_dir`. The classic style keeps its pending yellow.
- The default value of an input and the path of a file now appear in the SVG: the value under the
  input name, and the full path in the hover tooltip.
- All text is at least 11 px (classic keeps its sizes). A long title is cut with "..." and the full
  text is in the hover tooltip.

### Added

- Python 3.14 and 3.15 are tested and supported.
- A dispatched branch reports while it runs. The worker writes its steps to the shared cache, and
  `RemoteDispatcher` sends them to your observer as `branch.step_start`, `branch.step_cached`,
  `branch.step_finished`, `branch.event` and `branch.failed`. The error text of a failed branch
  joins the `FanOutBranchError` detail. New `BranchPolicy.silent_timeout_seconds` cancels and
  retries a RUNNING job whose worker went quiet for that long. See
  [Dispatch](https://cardona-oss.gitlab.io/adag/dispatch/#watch-a-branch-while-it-runs).
- `adag.backends.CommandBackend`: a `JobBackend` made from command templates (no shell). It runs
  branches on any scheduler that has a CLI, such as `sbatch`, `kubectl`, `gcloud` or `ssh`. See
  [Dispatch](https://cardona-oss.gitlab.io/adag/dispatch/#commandbackend).
- `Step.code_version`: a text that replaces the digest of the class source in the cache key. Set
  it to keep a key through an edit that changes no result, such as a comment or a bug fix that
  your cached results do not need. See [cache keys](https://cardona-oss.gitlab.io/adag/cache-keys/) (#25).
- `dag()` draws the body of a fan-out or a loop once, inside a dashed frame around it (`blueprint`
  and `band`). The inputs of the template sit at the top of the frame, the edges that enter the
  frame end on them, and one edge leaves the bottom. A loop also has a dashed edge "next round"
  back to its `state` input. `SvgOptions(frames=False)` and `style="classic"` keep the single
  dashed box.
- A new page, "Static and dynamic parts", names the words for a template, a fan-out, a loop and a
  frame, and says what is in the cache key.
- `dag(cache_dir=)` writes counts in the caption of a frame: `3 items, 2 cached` for a fan-out,
  `last run: 5 rounds, 5 cached` for a loop. They come from the key record of the last run, or from
  the items of a fan-out over a dict.
- A fan-out with a template and a loop write a key record after each run, with
  `expansion.children`: the key of each branch or round that ran. `ResolveContext` gets
  `record_children(step, keys)` and `children_of(step)`.
- `Pipeline.expansions()` lists the steps that build a sub-graph at run time (a template fan-out, a
  loop) as `StepExpansion(step, expansion, body)`. `Pipeline.validate()` now also checks the steps
  inside each template, so a step with a missing input fails before the run reaches it.
  `Template.steps()` returns the traced steps of a template.
- `walk(output, expand=True)` returns the body of a template fan-out or a loop as children of its
  node: nodes with a `parent`, named `Node/Step`, and one `template_input` node for each input of
  the template. `NodeMetadata` has the new fields `parent`, `caption` and `feedback`. `dag()` still
  draws the node as one dashed box for now.
- `Expansion` (what `Step.expansion()` returns) says how a template node binds its inputs: `binds`,
  `feedback`, `caption` and `count`. `FanOutStep` and `LoopStep` fill them. The graph drawing will
  use them to draw the body of a fan-out or a loop as a frame.
- `SvgOptions(corners="round" | "sharp")`: round corners (default) or almost square ones, for
  `blueprint` and `band`. Boxes go from 8 px to 2 px and edge bends from 14 px to 8 px. `classic`
  ignores it.
- `SvgOptions(style="blueprint" | "band" | "classic")`. "band" is a header strip with the title and
  the state word, with curved edges.
- `SvgOptions(inputs="terminals" | "tabs" | "rows")`: inputs as small nodes (default), as a tab on
  the step that reads them, or as a line inside it.
- `SvgOptions(density="compact")`: only the title of each step, and the inputs as labels to its left.
- `SvgOptions(theme="auto")`: the graph follows the browser's light or dark colour scheme.
- `SvgOptions(legend=True)` adds a row under the graph that names the state colours in use.
- `SvgOptions(animate=True)` moves dashes along the edges into pending steps. It stops when the
  viewer asks for reduced motion.
- `NodeMetadata.key` (the 12-character cache key of a step) and `NodeMetadata.value` (the default of
  an input, or a file path).
- The stylesheet has plain colours first and the `--adag-*` variables inside `@supports`, so
  Inkscape and ImageMagick draw the default colours instead of painting every shape black.
- Every colour is a CSS variable with a default, `var(--adag-step-border, ...)`. A page that embeds
  the SVG inline sets `--adag-*` on any parent element. Each node group has `data-state`,
  `data-kind` and `data-name`.

### Fixed

- `explain_key` showed the `code` value as the hex of the first 6 characters of the digest. It now
  shows the digest, and the name column says `ast`, `code_version` or `source`.
- `dag()` no longer shows "Name(field: int = 1)" as the description of a step that has no
  docstring. The box shows no description line.
- `dag()` draws the edge to the output box when the last step has a `node_label` or a `#2` name
  suffix. Before, the edge was dropped.
- A `BatchStep` works with `aresolve`, `aresolve_all` and `Pipeline.aexecute`. It raised
  `RuntimeError`. Its items run in a worker thread.
- A step with your own `Deferred` input could load the result that another value saved, when the
  input had no `content_hash`: the key held only its class name. A missing file or folder wired
  as an input had the same fault. Such a step now has no cache key: it and the steps downstream
  run every time, `dag()` draws them `BLOCKED` when the pipeline has a `cache_dir`, and a
  fan-out branch like that cannot be dispatched. Define `content_hash()` to cache it
  ([your own input](https://cardona-oss.gitlab.io/adag/inputs/#your-own-input)).

## [0.3.22] - 2026-11-22

### Fixed

- A step that overrides `run`, `arun`, `items_data`, `process_item` or `assemble` with named
  parameters, as the docs show, now passes pyright strict. No `pyright: ignore` comment is
  needed (#14).
- A step method no longer has to name every dataclass field. `run(self, sessions)` works on a step
  with a `level` field: read it from `self.level`. The field still changes the cache key (#15).
- `Pipeline.validate()` now checks `arun` and the batch hooks too, and raises
  `UnacceptedInputError` for a wired input that a method does not accept.
- The repo's own pyright check now has `reportIncompatibleMethodOverride` on, so a step hook
  override that pyright rejects fails the gate.

## [0.3.18] - 2026-11-20

### Fixed

- A `BatchStep` resume no longer rebuilds the item schema digest for every item.
  `ItemCache` computes it once. Before, each load and save spent about 19 ms on a
  nested model (#13).

## [0.3.17] - 2026-11-20

### Changed

- `FileSource`, `LinesSource`, `JSONLSource` and `DirSource` accept a `pathlib.Path` as well as a
  `str`. The source stores a `str`, so equality and cache keys do not change (#16).
- `docs/inputs.md` shows `JSONLSource(path, RecordType)`: the record type is required.

## [0.3.16] - 2026-11-20

### Added

- A job backend can add `find(name)`. After a crash, a rerun reattaches to a job that is still
  PENDING or RUNNING instead of submitting a second one.
- A job backend can add `logs(job_id)`. The end of a failed job's output is in the
  `FanOutBranchError`.
- A job backend can add `close()`. The dispatcher calls it once when `dispatch_all` ends, also
  after an error or Ctrl-C, so a backend can delete a server it created.
- `FanOutStep(resources=Resources(...))` sets what one fan-out asks the scheduler for. It does
  not change any cache key.
- `LocalJobBackend` keeps the stderr of failed jobs for `logs`, and `close()` stops its jobs.

## [0.3.14] - 2026-11-19

### Deprecated

- `execute(parallel=True, max_workers=N)` and `FanOutStep(max_workers=N)` warn with
  `AdagDeprecationWarning` and are removed in 1.0. They still work. Set `runs_on = "thread"` on
  the steps and use `aexecute(max_concurrency=N)`. See the migration page.

## [0.3.13] - 2026-11-19

### Added

- A step can set `runs_on` to `"loop"` (the default), `"thread"` or `"process"`. A `"thread"`
  step does not block the event loop. A `"process"` step runs its `run()` in a worker process,
  for CPU-bound code. The workers end when `Pipeline.execute()` or `aexecute()` returns. If you
  build a `ResolveContext` yourself, call `context.close()`.
- `Pipeline.aexecute(max_concurrency=N)`. The default stays 1.
- `ResolveContext.process_pool()` and `ResolveContext.close()`.

### Changed

- Under `aexecute()` and `aresolve_all()`, the branches of a `FanOutStep` are tasks of the same
  run. `max_concurrency` now counts the step bodies inside them, and a branch can hold an
  `AsyncStep`. Without a limit, the branches of one fan-out run together. Before, they ran one
  after another in a worker thread.

## [0.3.12] - 2026-11-19

### Added

- A fan-out over an upstream step, `FanOutStep(template=...)(over=split)`, now runs on a
  dispatcher. Each worker resolves `split` again, picks its item by key, and builds its branch
  from the template. A rerun with the same items submits no job, and a changed item submits one.

### Changed

- The `NotImplementedError` for a template fan-out under a dispatcher is gone. Without
  `pipeline_module` and `fan_out_var` it raises the same `ValueError` as a fan-out with a factory.

## [0.3.11] - 2026-11-19

### Added

- `StepResult.try_load(where)` returns the cached result or `None` in one read.

### Fixed

- `RemoteDispatcher` no longer waits forever for a job that the backend leaves out of `status()`.
  After `BranchPolicy.missing_status_polls` polls (default 3) the job counts as failed, so the
  retry policy applies.
- `RemoteDispatcher` looks in the cache on every poll and when a job fails or times out. A result
  that an older job wrote no longer ends in `FanOutBranchError`, and the unneeded job is cancelled.
- Two node objects with the same cache key now run their body once when threads or tasks reach
  them together. A fan-out whose branches each build their own copy of an upstream step used to
  run that step once per branch.

## [0.3.9] - 2026-11-19

### Added

- `LoopStep` runs a sub-graph again and again, each round starting from the result of the one
  before, until `until(state)` is true. The graph stays acyclic: the loop is one node, and its
  rounds are built when the run reaches it. See the new Loops page.
- Each round is cached under the key of the sub-graph built over its start state. A rerun finds
  the finished rounds, a crashed loop continues after its last cached round, and a higher
  `max_rounds` reuses the rounds that ran.
- The loop stops when `until(state)` is true, when a round returns the state it was given, or at
  `max_rounds`. At `max_rounds` it raises `LoopNotConverged`, or returns the last state with
  `on_max="return"`.
- `key_by_round=True` puts the round number into each round's key, for a retry that must try
  the same state again.
- `until` must be a function at module level. A lambda or a nested function raises `TypeError`.
  Change `until_version` when its behaviour changes.
- Observers get `on_loop_round(number, key)`. `RunTreeObserver` labels the steps of a round
  `[round 0]`. `dag()` draws a loop as one dashed box.

## [0.3.8] - 2026-11-19

### Added

- `dag()` draws a fan-out that uses a `template` as one dashed box. The box lists the steps of
  the template, because the number of branches is not known until the run.
- `explain_key` shows an `expansion` row for such a node: "one branch per item of 'over'; the
  number of branches is known at run time". The row adds nothing to the key.
- `adag.Expansion` and `Step.expansion()` describe a step that builds its sub-graph at run time.

## [0.3.7] - 2026-11-19

### Added

- A `FanOutStep` can fan out over the result of an upstream step. Give it a `Template` and wire
  `over`: `FanOutStep(template=t)(over=split)`. The keys are known when the run reaches the
  fan-out, so a `Split` step can decide how many branches there are.
- Each branch is cached under the key of the sub-graph built for its item. When an upstream step
  runs again and returns the same items, every branch is a cache hit. A changed item recomputes
  only its branch.
- A fan-out that uses a `template` runs in this process (sequential or `max_workers`). With a
  dispatcher it raises `NotImplementedError`: dispatching these branches comes later.

### Changed

- `FanOutStep(over=..., factory=...)` keeps its keys. A test pins them.
- `FanOutStep` raises `TypeError` when you give neither or both of `factory` and `template`.

## [0.3.6] - 2026-11-19

### Added

- `Template(build=fn, inputs=("key", "item"))`: a sub-graph with named inputs. adag builds it once
  with placeholders to get its hash, so the hash does not depend on any item. A `build` that reads
  the value of an input raises `TemplateInputError`. `FanOutStep` takes a template in 0.3.7.

## [0.3.5] - 2026-11-14

### Changed

- The PyPI page and README start with what adag does: the cache key and what reruns after an edit.

## [0.3.4] - 2026-11-14

### Changed

- The Issues link on PyPI and in the docs points to `/-/work_items`, which loads when you are
  logged out. The old `/-/issues` URL returned 404.
- The key record `.keys/<key>.json` no longer holds the value of a skipped component, such as a
  `Config` field. A `Config` can hold a client or a secret, and the record goes to disk or to a
  shared store. The record keeps the field name.
- `dag()` now draws cached steps green, as the docs always said. Before, a cached step and a
  pending step had the same fill, and only blocked steps had their own color. The classes
  `is-cached`, `is-pending` and `is-blocked` are unchanged, so your own stylesheet still wins.

## [0.3.0] - 2026-11-12

0.2.6 to 0.2.43 were published per commit; this entry collects all of them. Read
[Migrating to 0.3.0](https://cardona-oss.gitlab.io/adag/migration/) before you upgrade: every
step result recomputes once, and so do `BatchStep` items whose keys adag derives.

### Added

- Custom graph drawing has a public API: `node_metadata(nodes)` returns what `dag` would draw;
  replace any `NodeMetadata` and pass the list to `render_graph_svg`. `Node`, `Edge`,
  `NodeMetadata`, `compute_state`, `node_metadata` and `render_graph_svg` import from `adag`.
  The old private names keep working until 1.0.
- `Pipeline(metadata=...)`: caller data, any JSON value, saved in `pipeline.json` and read back
  by `from_directory`.
- `adag.JsonValue`: the type of `Pipeline(metadata=...)` and `pipeline.metadata`, instead of
  `Any`. A strict type checker now asks you to narrow the loaded value before you use it.
- `aresolve_all(targets, context, max_concurrency=)`: resolve several nodes level by level inside
  your own event loop, with one memo, equal keys run once, and a bound on running step bodies.
  `Pipeline.aexecute` now uses it.
- After each save, adag writes a key record `.keys/<key>.json` (the `explain_key` output, under
  1 KB for a small step) next to the result. Code that lists every file in a cache directory
  now also sees `.keys/`.
- `StepResult.explain_key(params)` and `Pipeline.explain_keys(params)` list every component of
  a cache key, so you can see why a node recomputed. See the docs page "Why a step recomputed".
- `adag.hashing.KEY_FORMAT` (now 2): the version of the cache key bytes. A release that changes
  every key bumps it.
- `SerializableStep.from_directory` has a default that rebuilds a step from its `spec`. A step
  it cannot rebuild now raises `TypeError` at save time instead of failing at load time.
- `AdagDeprecationWarning`: every deprecated name and call form warns with it. It is a
  `FutureWarning`, so scripts and notebooks see it without changing warning filters, and each
  message names the replacement. Deprecated forms keep working until adag 1.0.
- Python 3.12 support (`requires-python >=3.12`), tested in CI.
- `Step.save_result` and `Step.load_result`: cache a result that is not one JSON document
  (JSONL, a directory, a file plus a sidecar), under a path keyed on the step and its inputs.
  `BatchStep` uses them too.
- `InputParam(..., value_type=T)` tells `adag run` how to parse `--param`, so a required `str`
  param keeps `007` as `"007"`.
- `RemoteDispatcher(backend)` runs fan-out branches as jobs on any scheduler. A backend
  (`JobBackend`) has three methods: `submit`, `status`, `cancel`. `LocalJobBackend` runs local
  processes.
- `BranchPolicy` gains `queue_timeout_seconds`, `retry_delay_seconds` and
  `result_grace_seconds`. `timeout_seconds` now counts from when the job starts running.
- `Pipeline(..., store=CacheStore)` keeps step results and `BatchStep` item caches in SQLite,
  SQL, Redis or memory instead of files under `cache_dir`.
- `store_from_url(url)` opens a store from a URL, and `adag resolve-branch --store-url` lets a
  worker write to that store. Pass `store_url=` to `RemoteDispatcher` when the pipeline has a
  store.
- `adag resolve-branch` takes a module name (`pkg.pipeline`) as well as a file path, and
  `--expect-hash`. A worker whose branch hash differs exits 2 and is not retried.

### Fixed

- The per-run memo keeps each node with its result. A `ResolveContext` reused after its graph
  was freed could hand one node's result to a new node that got the same `id()`.
- Two `aresolve` calls gathered on one context ran a shared upstream step twice. The first task
  now claims the node and the others wait for it, as the threaded path already did.
- `dag(..., cache_dir=)` draws pipeline-cached steps as cached. It read the step hash, which the
  pipeline does not use as a key, so every step showed as pending.
- A `FanOutStep` runs under `Pipeline.aexecute()`. It raised `NotImplementedError` before.
- A `FileSource`, `LinesSource` or `JSONLSource` on a directory (an empty path included) raises
  an error that names the source and the path. It raised a bare `IsADirectoryError` from inside
  hashing.
- `StepResult.is_cached` for a step with `save_result`/`load_result` calls `load_result`, so an
  entry it rejects is not cached, the same answer the resolver gives. It checked only that the
  files existed.
- A step whose `load_result` gives back less than `run` produced (for example a field marked
  `exclude=True`) now logs `step.load_result_differs` on the first save. Downstream gets the
  reloaded value, so the data was dropped silently. The Caching page now says so.
- A `StepResult` held in a step field raises `TypeError` when the step is called, and says to
  pass it as a call input. It failed later, in hashing, with advice to use `Config(...)`, which
  would have removed the edge from the graph. Hashing errors no longer suggest `Config(...)` for
  a graph node.

### Changed

- Tests pin the cache key format. A future release changes keys only on purpose, and says
  so here.
- Calling a step warns (`AdagDeprecationWarning`) when an upstream step is both a field and an
  input. Wire it once, as an input. It becomes a `TypeError` in adag 1.0.
- `SubprocessDispatcher` runs at most one process per CPU at a time (`max_concurrent=`), not
  one per branch. It waits `retry_delay_seconds`, not `poll_interval_seconds`, between attempts.
- A custom dispatcher implements `dispatch_all(branches, context)` (all branches of one fan-out).
  A dispatcher with only the old `dispatch(branch, sub, context)` still works, with a warning.
- Dispatching a fan-out whose keys have the same text (`1` and `"1"`) raises `ValueError`.
- `NullObserver` now silences a whole run. Progress logs (cache writes, batch progress,
  dispatch) go through the new `on_event` observer hook; warnings and errors still log.

### Restored

The 0.2 releases removed names that existing code still uses. They are back, and every name
the first release exported imports again, except `BatchDispatcher` (use `RemoteDispatcher` with a
`JobBackend`) and `StepOutput` (nothing returned one). Deprecated ones warn and work until 1.0.

- The top-level exports removed in 0.2.5: executors, dispatchers, `Deferred`, `ResolveContext`,
  `Progress`, `BranchRef`, `current_observer`, `observing`, `walk`, `render_pipeline_svg`.
- `Step.produces`, `Step.accepts` and `Step.accepts_from`.
- `CachedStep` as a working class, with its direct `output_path`, `save`, `load`, `validate`,
  `is_cached` and `is_partial` methods (deprecated; see `save_result`/`load_result`).
- `hash_scalar` and `hash_list`, with the same bytes as the first release.
- `ResolveContext` and `BranchPolicy` keep their first-release positional field order.

### Deprecated

Each warns with `AdagDeprecationWarning` and works until adag 1.0.

- `CachedStep`: subclass `Step`, and override `save_result`/`load_result` for a result that is
  not one JSON document.
- `Parameter`, `StepMode`, `BranchExecutionError`.
- `NullObserver.on_embedding` and `on_model_refused`: declare a typed hook of your own.
- A dispatcher with only `dispatch()`: implement `dispatch_all`.
- `run_branch` with a `KEY=VALUE` list, and `resolve-branch --param`: use `--params-json`.
- An upstream step that is both a field and an input.

### Removed

- `BatchDispatcher`: use `RemoteDispatcher` with a `JobBackend`.
- `StepOutput`: nothing returned one.

## [0.2.5] - 2026-11-11

0.2.0 to 0.2.5 are one change set; patch versions were bumped per commit.

### Changed

- All caches recompute once: the cache key format changed to fix the bugs below.
- `CachedStep` is deprecated: subclass `Step` instead. Its direct `save`, `load`,
  `is_partial` and `output_path` methods are removed; the pipeline caches every `Step`.
- A step field the cache key cannot hash now raises `UnhashableValueError`. Wrap
  execution-only values in `Config(...)`, or set `strict_content_hash = False`.

### Fixed

- Lists with the same digits in a different split, like `(1, 23)` and `(12, 3)`, no longer
  share a cache key.
- Changing a `Path`, `Enum`, `dict`, `set` or `UUID` field now changes the cache key.
- `InputParam` values hash by value, not by `repr()`, so they get cache hits.
- An empty or corrupt cache file is recomputed instead of crashing.
- Threaded fan-out results keep the order of `over`.
- Worker processes receive params as JSON, so a str `"5"` stays a str.
- Steps with a `kind` hash their source code too, so a code edit recomputes.

### Removed

- From the top-level `adag` namespace: executors, dispatchers, `Deferred`, `ResolveContext`,
  `Progress`, `BranchRef`, `current_observer`, `observing`, `walk`, `render_pipeline_svg`.
  Import them from their submodules (for example `adag.dispatch`).
- `Parameter`, `StepMode`, `StepOutput`, `BatchDispatcher`, and the `on_embedding` and
  `on_model_refused` observer hooks.

## [0.1.1] - 2026-11-11

### Added

- Initial release.
