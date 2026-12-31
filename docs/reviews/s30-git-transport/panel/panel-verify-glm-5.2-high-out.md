I reviewed `spec.md`, `candidate.diff`, `p426_harvest.candidate.py` (lines 400–535), and `frozen_tests.py`. Below: round-1 dispositions, then findings.

## Round-1 findings — disposition

**F1 — bare `git` local part too broad → transport syntax only.** RESOLVED. `_is_transport` (candidate.py:446–454) requires `text[g:at].lower()=="git"` *and* one of `text[end]==":"` (scp-like) or `text[max(g-3,0):g]=="://"` (URL userinfo). `git@gmail.com` bare, `tgit@corp.io`, `gitter@corp.io:`, `foo.git@host:`, `alice+git@host:` all fail the boundary or the suffix/prefix test and stay personal — confirmed by tracing `test_inv_*` PERSONAL cases.

**F2 — JSON escapes (`\ngit` scanned as `ngit`).** RESOLVED. `_escape_ends_at` (candidate.py:431–444) recognizes `\n \t \r \b \f \" \\ \/ \uXXXX` as a boundary, with an even-run-of-backslashes guard (`unescaped_backslash`) so `\\ngit@` (escaped backslash + literal `n`) is NOT a boundary while `\\\ngit@` (escaped backslash + escaped newline) IS. The boundary is OR'd into `_is_transport` at candidate.py:452. Traced: `json.dumps("a\ngit clone git@github.com:x/y.git")` → second `git@` is boundary via space; a `\ngit@host:` form would be boundary via the escape branch.

**F3 — box account named `git`.** DECLINED as residual (spec non-goal, line 89; outside supported conditions: "The box account (`Scrub.user`) is not `git`"). Not addressed; consistent with the spec.

**F4 — operator check first / one predicate for both paths / term defined / non-reserved operator fixture / test dir named.** RESOLVED. Operator check is the first branch in the `addrs` loop (candidate.py:521) before the `elif not personal` skip; a single predicate `_is_transport` feeds both `main` refusal and `evidence` review via `_occurrences` in `_scan` (candidate.py:499); "git transport identity" is defined in spec §Definition and the `_is_transport` docstring; `OP = "op.erator@opcorp.io"` is non-RFC-2606 (frozen_tests.py:13); tests live in `bench/tests/s30a_frozen/` (spec §Scope).

## Where the candidate fails the spec/request under supported conditions

None found. Traced each supported condition:
- *A personal address still reaching the public branch:* personal addresses (`someone@gmail.com`, `git@gmail.com` bare, `git@corp.io./,/end`, `foo.git@`, `alice+git@`, `gitter@`, `git.alice@`, `xgit@`, `tgit@`, `deploy@:`) all yield `personal=True` and hit the `dest=="main"` refusal (candidate.py:524–527). The mixed same-address case (`git@github.com:x/y.git` + bare `git@github.com`) aggregates to `personal=True` via `addrs[a] = addrs.get(a, False) or not transport` (candidate.py:499–500), so it still refuses.
- *The operator's address/domain no longer refusing:* operator check runs first (candidate.py:521) and is unconditional on `personal`, so `git@opcorp.io:r.git`, `git@sub.opcorp.io:r.git`, `ssh://git@opcorp.io/r.git`, and bare `git@opcorp.io` all add `OPERATOR_KIND` in both `main` and `evidence`.
- *A transport identity still refusing (as non-email):* `git@github.com:x/y.git`, `ssh://git@gitlab.com/x/y.git`, `git+ssh://git@host.io/r.git`, `GIT@GitHub.com:x/y` all return `personal=False` and are skipped (candidate.py:522–523); the real `positives.json` literal `git clone git@github.com:exercism/cpp.git` passes (designer-confirmed).

## What the frozen tests miss

- **Missing — `\uXXXX` escape boundary.** location: frozen_tests.py:46–57 (TRANSPORT_JSON); severity: minor; evidence: confirmed (no `\uXXXXfixture in TRANSPORT_JSON); problem: spec §Definition (line 28–29) lists `\uXXXX` as a boundary; candidate handles it (candidate.py:443) but no test exercises it; failure scenario: a future refactor drops the `\uXXXX` branch and the suite stays green; proposed change: add `json.dumps("a\u0001git@github.com:x/y.git")` is present but that's `\x01` not `\uXXXX`-escape — add a raw `r'{"c":"\u0020git@github.com:a/b.git"}'` fixture.

- **Missing — even-vs-odd backslash run.** location: frozen_tests.py:57–58; severity: minor; evidence: confirmed (only `r'...x\\git@...'` and `r'...x\/git@...'` present, both boundary via non-LOCAL char); problem: the `unescaped_backslash` even-run logic (candidate.py:434–439) — the distinction between `\\ngit@` (escaped backslash + literal `n`, NOT a boundary → personal) and `\\\ngit@` (escaped backslash + escaped newline, IS a boundary → transport) — is untested; failure scenario: the even-run check is inverted and no test fails; proposed change: add `r'{"c":"x\\ngit@github.com:a/b.git"}'` (assert `email` IN kinds) and `r'{"c":"x\\\ngit@github.com:a/b.git"}'` (assert `email` NOT in kinds).

- **Missing — uppercase `git` in URL userinfo.** location: frozen_tests.py:42–44; severity: minor; evidence: `GIT@GitHub.com:x/y` (scp-like) is tested, but `ssh://GIT@host.io/r.git` (URL userinfo with uppercase) is not; problem: the `://` + case-insensitive local-part combination is untested; proposed change: add `ssh://GIT@GitHub.com/x/y.git` to TRANSPORT_TEXT.

- **Missing — transport identity in a non-UTF-8 `evidence` file.** location: frozen_tests.py:77–80; severity: minor; evidence: `test_fix_transport_identity_in_non_utf8_main_file` covers `main` only; problem: the surrogateescape path through `_scan` → `_occurrences` for an `evidence`-bound non-UTF-8 file with a transport identity is untested; proposed change: add an evidence variant asserting `review_emails() == []`.

## What the candidate does beyond the specification

- **Scope request — precise JSON backslash-run handling.** `_escape_ends_at` (candidate.py:431–444) distinguishes an unescaped backslash from an escaped one via the even-run count. The spec (line 28–29) only says "right after a JSON string escape (`\\`)"; a literal reading could treat `\\ngit@` (escaped backslash + `n`) as a boundary, which would wrongly classify `ngit@host:` as transport. The candidate's stricter reading is correct JSON semantics but goes beyond the spec's literal wording. Worth a spec note, not a code change.

- **Backward-compat shim.** `_emails` (candidate.py:420–422) is retained even though `Gate._scan` now uses `_occurrences` directly. Spec §Non-goals says "nothing else changes"; keeping the public-ish `_emails` preserves any external caller (criterion 6 suites) — safe, no action.

## Hazards introduced (spec-conformant, not candidate defects)

- **Hazard — `://` rule is scheme-agnostic.** `https://git@gmail.com/x` is classified as transport (candidate.py:454, `text[g-3:g]=="://"`) and passes, because the spec's URL-userinfo rule is any `://`, not only `ssh://`/`git+ssh://`. The test-writer residuals confirm this is spec-conformant. A real personal address `git@gmail.com` can be disguised as `https://git@gmail.com/x` to bypass the gate. This is a weakening accepted by the spec, not the candidate. If unacceptable, the fix is a spec change (restrict the `://` prefix to `ssh://`, `git+ssh://`, `git://`), not a candidate change.

- **Hazard — `git@gmail.com: thanks` (prose with colon) is transport.** The scp-like `:` suffix has no scheme guard, so any `git@<host>:` in prose passes. Spec-conformant (test-writer residual). Same disposition: spec-accepted residual.

NOTHING OF SUBSTANCE (the candidate meets the spec and request under all supported conditions; the items above are test gaps and spec-accepted residuals, not candidate failures).
