# S30-P3 — the harvest's address gate and git transport identities (four-eyes strict)

v1.1 — design review round 1 (Sol, GLM) adopted, not re-reviewed: transport-shaped syntax only (Sol P1, GLM F1); JSON escapes as
separators (Sol P2); one predicate for both paths and the operator check before it (GLM F2, F4); the term defined (GLM F5); a
non-reserved operator fixture (Sol P4, GLM F3); test directory and consumer suites named (Sol P5).

v1.2 — change review (strict verify, Sol, GLM), one fix round: transport syntax narrowed so prose and other-scheme URLs stay
addresses (Sol P6, GLM hazard: `git@gmail.com: thanks`, `https://git@gmail.com/x`). Declined as residuals: escape-lookalikes in
plain text (`C:\ngit@corp.io:x`, Sol P5); JSON-escaped delimiters (`ssh:\/\/git@…`, `\u003a`) still refuse — fail closed, no
encoder the harness uses emits them (Sol P7).

## Goal

The harvest gate (`benchmark/bench/p426_harvest.py`, `Gate`) keeps personal email addresses off the public `main` branch: a
`main`-bound file carrying a foreign address refuses (kind `email`), an operator address or domain refuses everywhere (kind
`OPERATOR_KIND`), and foreign addresses in `evidence`-bound files go to a local review list. The address scanner also matches git's
SSH transport identity — `git@github.com:exercism/cpp.git` (scp-like syntax), `ssh://git@gitlab.com/x/y.git` — which names a git
host's service account, not a person. On 2026-11-25 this refused the run files of the M76 A8 decider: `positives.json` records the
carrier's lookup-deny list, which contains `git clone git@github.com:exercism/cpp.git`; the same literal is already on public
`main` in several tests. Solving it means: a git transport identity never makes a file refuse as `email` and never enters the
review list, while every personal address still refuses or is listed exactly as today, and operator addresses / domains still
refuse whatever their local part.

## Definition

A **git transport identity** is an occurrence of `git@<host>` (local part exactly `git`, compared case-insensitively) in
transport syntax:

- scp-like: immediately followed by `:` and then a path character `[A-Za-z0-9._~/-]` (`git@github.com:exercism/cpp.git`,
  `git@host:~u/r`, `git@host:/srv/r.git`), or
- URL userinfo: immediately preceded by `ssh://`, `git+ssh://` or `ssh+git://`, the scheme compared case-insensitively
  (`ssh://git@gitlab.com/x/y.git`, `git+ssh://git@host/r.git`).

The `git` local part must start at a boundary: the start of the text, a character outside `[A-Za-z0-9._%+-]`, or right after a
JSON string escape (`\n`, `\t`, `\r`, `\b`, `\f`, `\"`, `\\`, `\/`, `\uXXXX`) — so `"a\ngit clone git@github.com:x/y.git"`,
serialized in JSON, contains a transport identity although a plain scan reads its local part as `ngit` / `u0020git`.

Anything else is an address as today: `git@gmail.com` (in a JSON string, prose, followed by `"`, `,`, `.`, space or end),
`foo.git@host:`, `alice+git@host:`, `gitter@host:`, `tgit@corp.io`, `deploy@host:repo`, `hg@host:`, and prose or other
schemes: `git@gmail.com: thanks`, `git@gmail.com:` at the end of the text, `git@gmail.com:"`, `https://git@gmail.com/x`,
`http://git@host.io/`, `ftp://git@host.io/`.

## Scope

- `benchmark/bench/p426_harvest.py`: the address classification used by `Gate.check` and `Gate.review_emails`.
- New tests in `benchmark/bench/tests/s30a_frozen/` (a package: add `__init__.py`).

## Settled constraints (designer)

- One predicate decides transport identity, used by both the `main` refusal and the `evidence` review list.
- The operator check runs first and is unchanged: the scanner still surfaces `git@<operator domain>` (and subdomains) so that
  `_is_operator` refuses it (`OPERATOR_KIND`) in `main` and `evidence` files alike, transport syntax or not.
- Nothing else changes: credential scans, the scrub, the `pii_marker` check, the RFC 2606 reserved names, the refusal messages
  (an address is never echoed), the review-list format.
- Mechanism is free (scanner or classification), as long as the interfaces below behave as stated.

## Supported conditions and data

- Text and JSON files a harvest checks (UTF-8, or not, via the existing surrogateescape path), any size the gate handles today.
- Addresses inside JSON strings (raw serialized bytes, escapes included), shell commands, URLs, prose.
- The box account (`Scrub.user`) is not `git` (residual: Sol P3).

## Interfaces

- `Gate(scrub, secrets).check(source, data: bytes, dest=None) -> (bytes, sorted kinds)`.
  - Success path: `dest="main"`, data containing `git clone git@github.com:exercism/cpp.git` and no other address → `"email"`
    not in kinds.
  - Failure path: `dest="main"`, data containing `git@github.com:x/y.git` and `someone@gmail.com` → `"email"` in kinds.
- `Gate.review_emails()`: after checking an `evidence`-bound file containing `git@github.com:x/y.git` and
  `maintainer@corp-mail.example.co`, the list holds the latter only.
- The harvest as a whole (`T9.World(...).harvest(emails=(OPERATOR,))`, `bench/tests/test_b2_fix2.py` and
  `bench/tests/test_b2_s9_harvest.py`): a `main`-bound record carrying a transport identity harvests `VALID`.

## Acceptance criteria

1. `main`-bound, no `email` kind and the harvest `VALID`, for each of: `git@github.com:exercism/cpp.git`,
   `ssh://git@gitlab.com/x/y.git`, `git+ssh://git@host.io/r.git`, `SSH://GIT@GitHub.com/x/y.git`, `GIT@GitHub.com:x/y`,
   `git@host.io:~u/r`, `git@host.io:/srv/r.git`, a JSON record whose string value is
   `git clone git@bitbucket.org:team/repo.git`, and JSON-serialized strings where the identity follows `\n`, `\t`, `\r` or
   ` ` (`json.dumps("a\ngit clone git@github.com:x/y.git")` etc.).
2. `main`-bound, `email` kind, file quarantined, harvest fails, address not echoed (as today), for each of: `someone@gmail.com`,
   `git@gmail.com` (bare, in a JSON string), `git@corp.io.` / `git@corp.io,` / `git@corp.io` at end of text, `foo.git@gmail.com:x`,
   `alice+git@corp.io:x`, `gitter@corp.io:x`, `git.alice@corp.io`, `xgit@corp.io:x`, `tgit@corp.io`, `deploy@corp.io:r.git`, `git@gmail.com: thanks`, `git@gmail.com:` (end of text),
   `https://git@gmail.com/x`, `http://git@corp.io/`, and in raw JSON `x\\ngit@corp.io:x` (an escaped backslash, then a literal
   `ngit`).
3. A file carrying both a transport identity and a personal address refuses (`main`) / lists the personal one only (`evidence`).
4. Operator fixture `op.erator@opcorp.io` (not RFC 2606 reserved): `git@opcorp.io:r.git`, `git@sub.opcorp.io:r.git`,
   `ssh://git@opcorp.io/r.git` → `OPERATOR_KIND` in kinds, in `main` and `evidence` files.
5. `evidence`-bound: transport identities (every case of 1, `GIT@` included) are not in `review_emails()`; personal addresses
   (every case of 2) are, as today.
6. Every existing test in `bench/tests/` that imports `p426_harvest` (directly or through `b2_frozen_support.py`,
   `b2_frozen_add_support.py`, `t3_frozen_support.py`) and `bench/tests/test_p475_*` passes, failing only as on the baseline.
7. Designer acceptance on the real record (not a frozen test): the 2026-11-25 `positives.json` passes the `main` gate with no
   `email` kind.

## Non-goals

- Other scanners (`p426_secrets`, the evidence `SCRUB_MANIFEST`, the commit hook). `p475_kv` uses the same `Gate` and inherits
  the change.
- Other service-account local parts (`deploy@host:`, `hg@`, `noreply@`): stay addresses.
- A box account named `git` (residual).
- Republishing the run files (the designer reruns the sequencer command after the merge).

## Test command

From `benchmark/`: `../.venv-bench/bin/python -m pytest -q -p no:cacheprovider bench/tests/s30a_frozen` (and the suites of
criterion 6 by path).

## Open questions

None.
