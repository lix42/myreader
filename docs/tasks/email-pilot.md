---
title: Run the email newsletter pilot
status: done
deps: []
summary: Set up n.xuli.dev routing, bucket and Feedbin forward; move 5-10 newsletters; compare against Feedbin for 1-2 weeks
done: "2026-12-30 #14"
---
# Run the email newsletter pilot

## Goal

Set up n.xuli.dev routing, bucket and Feedbin forward; move 5-10 newsletters; compare against Feedbin for 1-2 weeks

## Design

Steps 1-5 of the setup in fetcher/README.md (0016), then Li re-subscribes the pilot set (Cooperpress four, This Week In React,
CSS Weekly, TLDR, The Pragmatic Engineer) to the new address. Add a newsletter mode to `selffetch.py compare`: issues per
sender on each side, and the link sets `extract` yields from each.

## How to Verify

Every pilot newsletter's issues show up in `selffetch.py status` and in Feedbin for a week, with the same links
extracted from both.
