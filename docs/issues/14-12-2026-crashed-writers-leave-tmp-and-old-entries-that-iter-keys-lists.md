---
title: Crashed writers leave .tmp and .old entries that iter_keys lists as keys
status: open
area: core
owner: null
filed: 2026-12-14
scope: S
verify: test
---

A writer of a path result (`save_result`) that dies mid-write leaves `<key>.tmp-<pid>-<rand>`. Since FX-8 it can also leave `<key>.old-<pid>-<rand>` (an invalid entry moved aside). Nothing deletes them. `FileSystemCacheStore.iter_keys` lists the files inside them as keys.

Fix: skip names that contain `.tmp-` or `.old-` in `iter_keys`, and remove ones older than a day when a writer starts. Found in the Fable review of FX-8.
