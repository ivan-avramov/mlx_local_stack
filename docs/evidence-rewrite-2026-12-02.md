# Evidence branch rewrite — 2026-12-02 (C407, S32-P17)

The public `evidence` branch was rewritten once (`git filter-repo --replace-text`, run in a single-branch clone holding only
`evidence`, an orphan history sharing no commit with `main`): the macOS account name → `<user>` in five files. Nothing else changed —
authors, dates and messages are identical, except that messages citing another evidence commit now cite its new sha. `main`
was not touched. Tip `c4291ea66` → `d8e25a592`; force-pushed with a lease on the old tip.

Changed paths (every changed line held the name):

- `benchmark/results/m76/wave2.tg2-s30-runaway-unaccounted/tg2-m76-x-s2.a1/evidence/20261125T123925-ed3587414d48/cpp__sublist.{events.jsonl,json,web.jsonl}` (an agent's `ps` output)
- `probe-full.txt`, `p426/mtp-on-targeted.out` (`pytest-of-<user>` temp paths)

Records on `main` that cite an old evidence sha (e.g. `p426/SIGNALS.*` and `p426/panel/FROZEN.json`'s evidence ref `b6ec78193`) are sealed
and stay as written; resolve them through this map. The pre-rewrite history is kept only as a local, never-pushed ref
(`archive/evidence-pre-scrub-20261202`) so committed readouts still regenerate on the box.

| old | new |
|---|---|
| `05161ba02450fe83b64f9039053808a87cd79306` | `5b95263b2bfa3e2d87618c69c483c40d7412e3c6` |
| `162f5a584986d773e63e23a8fb6ad8f29fa40ac4` | `db7e8beb7bae14126ef1194d7464e8e7a30bf88a` |
| `1c42f0ef756ba4b3aa66f89b05559f5c90213e83` | `c23b75dd2d21ca8f7c5c1599c51ff78f897f37eb` |
| `584113577262a149ce5ca6e03364811c837d8762` | `959a66d7402cf00238eccc81992af454505effda` |
| `5e16e6b04329ae5f971e6b6ba686c0691b4f6c22` | `871c5a09f185f859257620dc12e262a8bb07a078` |
| `8b45058fb1e2659d85ea76086efcdfa58337fb84` | `8cfcb22cdabfc8e010cfe98b1d47ceb8e94a1c33` |
| `9f4245aae55f70941d265282e70c47f8de530826` | `9f4245aae55f70941d265282e70c47f8de530826` |
| `aad18f8d7ffdf23ffe98b084c2404565a9362a70` | `aad18f8d7ffdf23ffe98b084c2404565a9362a70` |
| `b6ec781939f970987b449d329aed1d46596c3da5` | `7f7ef50ea5aa1823898399a9b93b23dbed50a169` |
| `b909ceb728d9d5d1451c9bd20a4d046e3fb2539d` | `93d4e445205b74d32f7c5cf96b132ff1dfc2e56b` |
| `c4291ea6630c2814d8765c5931af611e3fa3138f` | `d8e25a592fe2a6f7ca4e80a813a7fc6ef68612f9` |
| `c42bca0c51b171c56b798ff4ea8c01907fb9b660` | `593b8061465fa9870e7e3201105cb3445915a4f0` |
| `ca7290bd99004d46e392955250788dba7c176532` | `2847d3429e030b6bdb904d22948a651ee0d2378c` |
| `e18cad0775158e169e8e234e5f04f4730c62ef9c` | `cf36685be231ab26e6043ce4c6828c6bfefe51ef` |
| `e219a345ac027d437e4bb1b6bedda5b2106cc18b` | `e219a345ac027d437e4bb1b6bedda5b2106cc18b` |
| `eddf2e9c5e47ca22f6d7e01a58701238510003cc` | `6ee05e49a0dabf26148f138137a2abcbe35f9c42` |
| `f4fb168819ee7b97876ea29365d0be428de74812` | `4e9ec29c637c1feee97dc6b39e9978d72b3f82dc` |
| `fc4bf6185a93cd4c98ef43d61ebec3058ced528c` | `54ac4b5898a68fff9c7e9caac452725356fa40c2` |
