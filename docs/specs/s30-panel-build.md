# S30-P5 — the KV panel member's build from its recorded source (four-eyes light)

## Goal

The KV subjective panel (`benchmark/bench/p426_panel.py`, M76 B3) stamps every member's `FROZEN.json` with `build =
KV_PANEL_BUILD` (`"s3"`) and its validator (`_kv_check_manifest`) refuses any other value. The A8 members of the new-identity
rerun compare outputs produced on build `s4` (the stack after the 2026-11-20 fork sync: mlx-vlm `2e374e05`, mlx-serve `0555b2fe`),
so today they would be frozen with a false build, and a correctly labelled one would be refused. Solving it means: each member's
frozen `build` is the build its compared outputs ran on, taken from recorded facts; the validator accepts exactly that build per
member; the members already frozen on `s3` (A1–A5, A7-*) validate unchanged.

## Scope

- `benchmark/bench/p426_panel.py`: where the KV member's build is decided (`kv_freeze` and its callers in `kv_export`) and checked
  (`_kv_check_manifest` / `kv_check_frozen`).
- New tests in `benchmark/bench/tests/s30b_frozen/` (a package).

## Settled constraints (designer)

- A8 members (`A8-<session>`): the build is the one in `p426_plan.KV_BUILDS` whose `p426_plan.EXPECTED_BUILDS[b]` pins
  (`mlx_vlm`, `mlx_serve`) equal `B8-A8.json`'s `v8_base.gitlinks` (`mlx_vlm`, `mlx_serve`). No match, or more than one → refuse
  (export and validation), naming the gitlinks.
- Wave 1 members (`A1`–`A5`) and A7 members (`A7-<session>`): `s3`, as today (their source records predate any other build).
- The frozen record keeps the key `build`; the validator compares it with the member's derived build, never with a constant.
- Nothing else in a frozen record, the packet format, the judges' contract or the rubric changes.

## Interfaces

- `kv_freeze(out_dir, meta, judges, rubric, single_family=None)` writes `build` = the member's derived build (the caller may pass it
  through `meta`; mechanism free).
- `kv_check_frozen(out_dir)`: success for an A8 member frozen with `build: "s4"` whose B8-A8 `v8_base.gitlinks` are the s4 pins;
  refusal for the same member frozen with `build: "s3"`; success for the existing A1 / A7 frozen records (`build: "s3"`).

## Acceptance criteria

1. Exporting an A8 member from a B8-A8 record whose `v8_base.gitlinks` are the s4 pins freezes `build: "s4"`; the frozen record
   validates.
2. The same with the s3 pins → `build: "s3"`, validates.
3. Gitlinks matching no KV build → export refuses (nothing frozen); validation of a record pointing at such a B8-A8 refuses.
4. An A8 frozen record whose `build` differs from its B8-A8's derived build refuses at validation.
5. A1–A5 and A7-* members freeze and validate with `build: "s3"` exactly as today; the committed frozen records under
   `benchmark/results/m76/panel/` validate unchanged.
6. Every existing test importing `p426_panel` passes, failing only as on the baseline.

## Non-goals

- The panel's judging, ingest, signals or README steps; a build for Wave 1 / A7 other than s3.

## Open questions

None.
