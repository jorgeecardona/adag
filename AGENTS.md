# AGENTS.md

Guidance for AI coding agents working in this repo. Humans: read README.md and CHANGELOG.md.

## Overview

adag (Another DAG) is a cached, content-addressed DAG engine for Python data pipelines.

## Build

- `uv sync` installs dependencies. Toolchain (moon, uv) is pinned in `.prototools`;
  `proto install` brings it up.
- `make install-hooks` once, to enable the tracked git hooks.

## Test

- `make test` runs the suite.
- `make check` runs `lint format-check typecheck prose test` (the same stage CI runs via `moon run :ci`).
  The pre-push hook runs it. Do not run it before a commit.
- `make prose` checks docs, comments and docstrings with `grice`. Rewrite a flagged sentence and
  keep every fact. Do not swap a word or a dash only to pass, and do not add findings to
  `grice-baseline.txt`.

## Style

- Format and autofix: `make format` (ruff, line length 100).
- Lint: `make lint`. Types: `make typecheck` (pyright strict on `src/`).
- Prefer frozen dataclasses and explicit types. Keep the public API typed (`py.typed`).

## Gotchas

- Version lives in `src/adag/__init__.py` as `__version__`. `pyproject.toml` reads it via
  `[tool.hatch.version]` (`version` is `dynamic`). The pre-commit hook auto-bumps it when
  `src/` changes. Do not edit versions by hand elsewhere.
- Record follow-ups in `docs/issues/`, not as scattered TODO comments.
