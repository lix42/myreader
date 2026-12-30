---
title: Annotate Python function signatures
status: done
deps: []
priority: low
summary: mypy only checks bodies today; add signatures module by module, then tighten the config
done: 2026-12-30
---
# Annotate Python function signatures

## Goal

mypy runs with `check_untyped_defs`, so it checks function bodies, but almost no function has annotated
parameters or returns, so calls into them are `Any`. Add signatures where they catch real mistakes.

## Design

Start with the pure helpers the tests cover (`canon`, `origin_key`, `final_score`, `interest_of`, `parse_feed`,
`status_of`), then the `cmd_*` steps. A `TypedDict` for stories and sources rows would pay off most. Once a module is
fully annotated, set `disallow_untyped_defs` for it in `pyproject.toml`.

## How to Verify

`mypy` stays green in CI with the stricter per-module settings.
