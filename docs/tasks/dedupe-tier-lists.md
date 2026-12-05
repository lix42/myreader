---
title: Resolve feeds listed in two tiers
status: todo
deps: []
summary: AWS Architecture Blog is in both t2_eng_ai and t3_keyword_gated in tiers.json
---
# Resolve feeds listed in two tiers

## Goal

`tier_of` walks the tiers in order, so a feed in two lists silently gets the first (t2_eng_ai here) and the
t3 entry is dead config. AWS Architecture Blog is in both `t2_eng_ai` and `t3_keyword_gated` in `tiers.json`.

## Design

Li picks the intended tier; drop the other entry. Then add a config test that no feed title appears in two tier
lists, so it can't recur.

## How to Verify

`pytest tests/test_config.py` passes with the new no-duplicates test.
