---
title: Read newsletters from the fetcher
status: todo
deps: [email-pilot]
summary: pipeline.py fetch reads self-received issues from fetched_items + R2 in Feedbin's entry shape; confirm strip on the page; stop forwarding
---
# Read newsletters from the fetcher

## Goal

pipeline.py fetch reads self-received issues from fetched_items + R2 in Feedbin's entry shape; confirm strip on the page; stop forwarding

## Design

`pipeline.py fetch` reads `fetched_items` of kind newsletter plus their R2 bodies (`mail/<date>/<item_id>.html`) and
writes Feedbin-shaped entries (`content` = HTML, `url` = `self-newsletter:<item_id>`); `entry_items` treats that marker
like the Feedbin newsletter URL. A confirm-sign-ups strip on the digest page. Remove the `FEEDBIN_FORWARD_TO` secret;
move the remaining live newsletters in batches.

## How to Verify

A digest run with Feedbin newsletters switched off still lists the pilot newsletters' stories; pytest covers the
entry conversion.
