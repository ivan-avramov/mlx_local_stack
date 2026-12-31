## Findings

### F1 — `git@<personal domain>` reaches `main` (major, confirmed; against a settled constraint, to the operator)

**Location:** `s30-git-transport-address.md` "Settled constraints" bullet 1; "Assumptions" §; acceptance criterion 2.

**Evidence:** Confirmed by tracing `_emails` (p426_harvest.py:405-417) and the classification in `Gate.check` (p426_harvest.py:486-489). `_emails` extracts `git@github.com` from `git@github.com:exercism/cpp.git` (local part `git`, domain matched by `_DOMAIN`). The spec's settled rule classifies any address whose local part is exactly `git` (case-insensitive) as a git transport identity, with no constraint on the domain.

**Problem:** The mechanism is broader than the goal requires. The goal is to stop *git transport identities* — i.e. addresses that appear in a git SSH/SCP remote (`git@github.com:exercism/cpp.git`, `ssh://git@gitlab.com/x/y.git`) — from being treated as personal. Those are distinguishable structurally: a `:` (scp-like) or `/` (ssh URI) follows the domain. The spec instead keys on the bare local part `git` regardless of what follows, so a genuine personal address `git@<non-operator, non-reserved domain>` (e.g. `git@corp.io`, `git@gmail.com`) is also classified as a transport identity and is no longer refused on `main` nor listed for `evidence`. The request explicitly asks for the change "without weakening the protection"; this weakens it for the `git@*` personal-address class. Criterion 2 enumerates `xgit@corp.io`, `gitter@corp.io`, `git.alice@corp.io`, `foo.git@gmail.com`, `alice+git@corp.io` as must-refuse, but conspicuously omits `git@corp.io`/`git@gmail.com` — confirming the gap is built into the acceptance set, not an oversight in the listing.

**Failure scenario:** An operator's address book or a model's contact field carries `git@corp.io` (a real person whose username is `git`) in a `main`-bound record. Under the spec the file harvests `VALID` with no `email` kind and the address is published to `main`.

**Proposed change:** Narrow the transport-identity rule to the actual transport syntaxes. Either (a) require the address to be followed (after the matched domain) by `:` or `/` in the source text — the scanner already anchors on `@` and runs `_DOMAIN` from `at+1`, so it can report the trailing char — or (b) restrict the exemption to a known set of git host domains (github.com, gitlab.com, bitbucket.org, …) plus subdomains. Either keeps `git@github.com:exercism/cpp.git` and `ssh://git@gitlab.com/x/y.git` exempt while restoring `git@corp.io` / `git@gmail.com` as a refused `email`. If the designer keeps the bare-`git` rule, that decision belongs to the operator per the "settled constraints" clause; flag it explicitly in the spec as a known, accepted reduction of protection.

---

### F2 — Operator-vs-transport precedence is asserted but not pinned into `Gate.check`'s order (minor, hypothesis)

**Location:** "Settled constraints" bullet 2; "Interfaces" §; `Gate.check` at p426_harvest.py:486-489.

**Problem:** The spec states "the operator check runs first and is unchanged," and criterion 4 requires `git@<operator domain>:r.git` and `git@sub.<operator domain>:r.git` to yield `OPERATOR_KIND`. The current `Gate.check` order is operator → (main: reserved-else-foreign) / (else: review list). The new git-transport branch must slot between operator and the reserved/foreign branches; the spec leaves "mechanism free" without stating the required precedence relative to the reserved check. An implementer who places the transport check *after* the reserved check would still pass criteria 1–3 and 5 (transport domains like github.com are non-reserved) but would silently diverge on a hypothetical `git@example.com` (reserved) — it would be allowed either way, so the divergence is invisible to the listed criteria. The only exercised precedence is operator-before-transport, which the spec does state, so this is minor.

**Failure scenario:** An implementer reads "mechanism free" and implements the transport exemption inside `_emails` (filtering `git@*` out before returning), which would also drop `git@<operator domain>` before `_is_operator` sees it — violating criterion 4 — unless they re-check operator inside the filter. The spec does not warn against this placement.

**Proposed change:** Add one sentence to "Interfaces" or "Settled constraints": the git-transport exemption applies only to addresses that are not operator addresses (operator check first), and is evaluated before the reserved/foreign split; equivalently, `_emails` must still return `git@<operator domain>` so the operator check can fire.

---

### F3 — Criterion 4's "non-RFC-2606-reserved operator fixture" contradicts the existing suite's fixture (minor, confirmed)

**Location:** Acceptance criterion 4 vs `existing_tests_excerpt.py:1` (`OPERATOR = "op.erator@corp-mail.example"`) and `_is_reserved` at p426_harvest.py:438-440.

**Evidence:** `_is_reserved` flags any domain whose TLD is in `RESERVED_TLDS = ("example","test","invalid","localhost")`. `corp-mail.example` has TLD `example` → reserved. Criterion 4 demands fixtures "whose domain is not RFC 2606 reserved."

**Problem:** The existing operator fixture is reserved, so the present suite never exercises the operator path distinctly from the reserved path — `git@corp-mail.example` would be allowed even without the operator check. Criterion 4 correctly asks for new non-reserved fixtures, but criterion 6 ("every existing test passes unchanged") says nothing about adding them, and the spec gives no fixture values. An implementer could satisfy 6 alone and ship without any test that actually pins criterion 4.

**Failure scenario:** Implementer adds the `git`-local exemption, keeps `OPERATOR = "op.erator@corp-mail.example"`, all existing tests pass, but `git@<operator domain>` for a real (non-reserved) operator domain is silently exempted as a transport identity instead of refusing as `OPERATOR_KIND` — criterion 4 is unmet and undetected.

**Proposed change:** Specify a concrete non-reserved operator fixture for criterion 4 (e.g. `op.erator@corp-mail.example.net`-style — note `.example.net` is also reserved; use a truly non-reserved domain like `op.erator@corp-mail.test` is reserved too — pick `op.erator@corp-mail.io`), and require at least one new test asserting `OPERATOR_KIND` for `git@<that domain>` and `git@sub.<that domain>` in both `main` and `evidence` files.

---

### F4 — "Local part exactly `git`, case-insensitive" leaves the address's recorded case ambiguous for the review list (minor, hypothesis)

**Location:** "Settled constraints" bullet 1; `Gate.review_emails` at p426_harvest.py:491-492.

**Problem:** For `evidence`-bound files the spec says a transport identity is "not in `review_emails()`; personal addresses are, as today." `review_emails` returns the address string as scanned (original case). The spec doesn't say whether the transport-identity filter is case-insensitive on the local part for the *review-list exclusion* path. If an implementer compares case-sensitively in the exclusion, `GIT@github.com` (criterion 1's `GIT@GitHub.com:x/y`) would be extracted as `GIT@github.com`, fail a case-sensitive `local == "git"` exclusion, and land in the review list — violating criterion 5. The spec's "case-insensitively" is stated only in the classification bullet, not tied to the review-list path.

**Failure scenario:** `evidence` file contains `GIT@GitHub.com:team/repo.git`; implementer's exclusion does `a.split("@")[0] == "git"`; `GIT@github.com` is added to `review_emails()`, contradicting criterion 5.

**Proposed change:** State explicitly that the transport-identity determination (case-insensitive local part `git`) is the single classification used by both `Gate.check` (main refusal) and `Gate.review_emails` (review-list exclusion), so both paths share one case-insensitive predicate.

---

### F5 — Goal/spec terminology: "git transport identity" vs the `git`-local-part definition (minor, confirmed)

**Location:** "Goal" § vs "Settled constraints" bullet 1 and "Non-goals" bullet 2.

**Problem:** The goal says "a git transport identity never makes a file refuse," naming the scp-like and ssh-URI forms. The spec defines a git transport identity as *any address with local part `git`*, and the non-goals keep `deploy@host:`, `hg@`, `noreply@` as refusals. A reader of the goal alone would expect `deploy@github.com:team/repo.git` (also scp-like, also a git transport identity in the plain sense) to be exempt; the spec narrows the term without redefining it in the body. This is the same shape as F1 but on the terminology axis.

**Proposed change:** Add a one-line definition in the spec body: "In this spec, *git transport identity* means an address whose local part is exactly `git` (case-insensitive); other service-account local parts in scp/ssh syntax are out of scope (Non-goals)."

---

### Scope request (no severity) — Pin the trailing-context check

The spec's "mechanism is free" clause permits a trailing-context check (`:` or `/` after the domain) that would make F1 disappear. I'd ask the operator to consider whether the bare-`git` rule may be replaced by a trailing-context rule; if yes, F1 is resolved and F5 narrows. This is a scope request, not a defect of the current spec.

---

NOTHING ELSE of substance. The interfaces, the `_emails` assumption, criteria 1/3/5/6/7, and the non-goals are internally consistent and sufficient for the narrow incident once F1 is resolved.
