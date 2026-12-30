---
title: Make the liked articles site public
status: todo
deps: [likes-launch]
priority: blocked
summary: Remove the sign-in once Li has looked through the site and says so (0026)
---
# Make the liked articles site public

## Goal

Anyone can read likes.xuli.dev.

## Design

Held until Li says so. Before the change, list for Li what becomes visible: the number of articles, quotes and notes, and any note that reads as private. Then remove the Access policy from the custom domain and keep previews behind the sign-in.

## How to Verify

Signed out, `likes.xuli.dev` loads and search works. Hidden stories don't appear in the list, in tag counts or in search. Preview URLs still ask for a sign-in.
