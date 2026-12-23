# Token recertification of the upstream sync (C484)

`mlx-vlm` `b96f5430` (upstream 0.8.6 merged) builds the same token ids as `8432dd56` for every certified request body of
all six served models: 24 890 records, 0 different, 0 missing (`recert-compare.json`).

Method (`recert_candidate.py`): `bench.stl_recert` ran unchanged with its `r1` side set to the sync's arm; then every
record's `r1.sha256` was compared with the committed record in `../s43-c480/`. The driver labels its own run DIAGNOSTIC
because the sides' shas are overridden, and only its check that the older served records name the same forks was off.
The per-body rows are not copied here: their digests equal those in `../s43-c480/`.
