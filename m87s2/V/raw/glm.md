I've completed a thorough review of the code against the specification and the adopted findings. Here is my assessment.

## Adopted findings of the ledger

**Resolved (grouped):**

- **R1-S1 / R2-S1/G F5 (charge before first allocation; waiting doesn't block):** `WorkerAdmission.charge_for` charges the most a request adds, `decide` makes room before admitting, `settle` releases ended rows, `fits_after_rows` governs waiting, and `serial_may_start` lets a serial request wait for running rows. Waiting never blocks the GPU thread (the admitting loop breaks, batch groups keep stepping). Resolved.
- **R1-S2 / R2-S2 (positions, not token counts):** `MediaItem` carries positions and a digest of everything the forward pass reads; `identical_below` and `media_below` check per boundary. Resolved.
- **R1-S3/G F2/G F3/SR1/SR2 (identity, audio placeholders, unknown arrays):** `MEDIA_INPUTS` includes `audio_input_ids`+mask; `media_items` returns an `unknown_input:` reason for any array not in `STRUCTURE_INPUTS` or `MEDIA_INPUTS`. Resolved.
- **R1-G F1 (media in suffix):** `media_below` ignores media above the boundary; the read part holds none (`overlapping_media` guard). Resolved.
- **R1-S4/G F5 (nested recurrent, metadata, equality within one run):** `capture_point` deep-copies every non-trimmable leaf's `__dict__` (nested via `cache_leaves`); A2 is respected (equality within one run only). Resolved.
- **R1-S5 (what each turn leaves):** `end_request` and `retire_turn` implement every case (normal, earlier echo, replay refused, cancel, error). Resolved.
- **R1-S6 / R2-S5 (ownership, superseded, failed copy):** `owns` decides by content + id; `_store` supersedes at store time; `copy` leaves the source intact on failure. Resolved.
- **R1-S7/G F8/SR3 (four points lose legacy hit):** `kept_points` keeps `RETAINED_POINTS` (3) + anchor + prompt_end + divergence + interval up to `RECORD_POINTS` (8). Resolved.
- **R1-S8 / R2-S6 / R3-S5 (drop order, slots and memory):** `_drop_order` (branches first, then LRU, own-old last); `make_room` follows (a)-(d); `evict_for_count` compacts LRU and drops the victim if a more recent chat/root would be needed. Resolved.
- **R1-S9/G F6 (root promise):** `_leave_root` materialises only roots with a captured point, ranked by use. Resolved.
- **R1-G F4 (prefix of parked record is a new conversion):** `prefix_layers` builds a new cache layer by layer, never by a full-length floor. Resolved.
- **R1-G F9 (what the old branch copies):** `_compacted(release=False)` copies the whole record. Resolved.
- **R1-G F10 (wrong id cuts another chat):** `owns` never lets the id rule a match in or out; a wrong id can cut the chat's own record (`rewound`), as legacy does. Resolved.
- **R1-G F11 (why legacy reuses nothing for images with thinking):** scope 5 names the cause; `session_retention.in_positions` gives media chats a plan. Resolved.
- **R2-G F1 (paused continuations):** `admission.paused` holds them; `fits_after_rows` counts their state as resident; resume is admitted like new work. Resolved.
- **R2-G F2 (cap follows setting):** `RECORD_POINTS` is an internal constant. Resolved.
- **R2-G F3/G F4 (engine floor, allocator allowance):** `row_bytes` measures the floor; `reserve_bytes` is the allowance. Resolved.
- **R3-S1 (preprocessing allocates before charge):** `_charge_towers` charges towers before they run. Resolved.
- **R3-S2 (failed copy can drop chat's own record):** `_own_old` sorts it last in `_drop_order`. Resolved.
- **R3-S3 (longer foreign match loses older points):** `_store` marks the old record `superseded` (not dropped); it stays usable until room is needed. Resolved.
- **R3-S4 (echo diverges between points; unknown replay limit):** `retire_turn` cuts to the longest prefix with state; `admit_replay` returns False when `write_limit is None` (nested layout). Resolved.
- **R3-S6 (equal offsets ≠ equal write history):** criterion 2, not a code issue.

## Additional findings

**Finding 1 — `copy` does not renew the source's recency when the conversion fails**

- **Location:** `mlx_vlm/apc_serial.py`, `_Route.copy` (around the `source.last_used = tick` line).
- **Severity:** minor.
- **Evidence:** confirmed (traced in source). The renewal `source.last_used = tick` runs only after `pool._convert("restore", build, boundary)` returns non-None. On failure (`restored is None`), the function returns early without updating `source.last_used`.
- **Problem:** Scope 2 says: "it is any other record: a new record is made from the prefix. The source stays as it was, **also when making the new one fails, and its recency is renewed**." The "also when making the new one fails" modifies both clauses. The code renews only on success.
- **Failure scenario:** A request routes from another chat's record (a root, say). `make_room` succeeds, but the layer-by-layer `prefix_layers` conversion raises at some layer (a transient `MemoryError` under pressure). The source record is intact but its `last_used` is stale. A subsequent request that would have matched the same source now finds it dropped (it was the LRU victim in the meantime), forcing a cold start — reuse worse than it needed to be, in a scenario the spec says to protect.
- **Proposed change:** Move `source.last_used = pool._next_tick()` to before the `pool._convert` call (or renew it in a `finally`), so the source's recency is renewed whether or not the copy succeeds.

---

No other findings of substance. The code honors every adopted finding of the ledger. The memory ledger gives back every charge on every way a request can end (admit → `release`/`settle`/`clear`; wait → retried on `version` bump; refuse → `retire` in `_admit_outside_pool`); no request waits forever (rows end on the same thread); the drop order matches scope 4 (branches first, then LRU, own-old last); `_charge_towers` charges before the towers run; `identical_below` prevents serving from another chat's or picture's state; `_convert`/`_compacted`/`prefix_layers` never leave a half-converted cache reachable (failed conversions drop the record or leave the source intact); and with APC off every changed line is guarded by `serial_pool is not None` or equivalent and does what it did before.

NOTHING OF SUBSTANCE beyond Finding 1.
