---
title: Link pending newsletters to their email sender
status: done
deps: []
priority: low
summary: add-newsletter rows stay pending when the issues arrive by email (sync only links Feedbin subscriptions); link them via confirm_match in merge_self_newsletters
done: 2026-12-30
---
# Link pending newsletters to their email sender

## Goal

add-newsletter rows stay pending when the issues arrive by email (sync only links Feedbin subscriptions); link them via confirm_match in merge_self_newsletters

## Design

When `merge_self_newsletters` creates a sender row, look for a pending row that `confirm_match` pairs with it, and
close the pending row (note which self row took over), so a followed newsletter isn't listed twice.

## How to Verify

A pytest case: a pending add-newsletter row plus a matching self sender ends with one live row.
