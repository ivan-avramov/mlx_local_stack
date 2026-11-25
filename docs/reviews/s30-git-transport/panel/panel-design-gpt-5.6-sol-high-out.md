P1  
Location: Settled constraints §1; Goal; Acceptance criteria 2  
Severity: blocker  
Evidence: confirmed — `_emails` returns `git@gmail.com`, and the specified exemption would bypass both main refusal and evidence review.  
Problem: Treating every exact case-insensitive `git` local part as transport weakens personal-address protection. Scanner truncation creates the same flaw for valid addresses such as `a/git@gmail.com`.  
Concrete failure scenario: A main record containing `"contact": "git@gmail.com"` or `a/git@gmail.com` reaches the public branch.  
Proposed change: Exempt only transport-shaped syntax, such as `git@host:path` or `ssh://git@host/path`. Add both examples as personal-address negatives.

P2  
Location: Supported conditions; Assumptions; Acceptance criteria 1  
Severity: major  
Evidence: confirmed — `_emails` scans raw serialized JSON, so `\ngit@github.com:x/y.git` yields local part `ngit`, not `git`.  
Problem: Transport identities preceded by JSON escape sequences remain refused despite JSON strings being supported.  
Concrete failure scenario: `"output":"origin\\tgit@github.com:exercism/cpp.git"` produces `tgit@github.com` and an `email` refusal.  
Proposed change: Define transport recognition over raw syntax with JSON escapes treated as separators, and add `\\n`, `\\t`, and `\\r` acceptance cases plus `tgit@corp.io` negatives.

P3  
Location: `Scrub.text`; `Gate.check`; missing acceptance coverage  
Severity: major  
Evidence: confirmed — when `scrub.user == "git"`, scrubbing changes `git@github.com` to `<user>@github.com`; the second scan finds `user@github.com`.  
Problem: Exempting the original `git` address alone does not prevent the scrubbed scan from synthesizing a foreign address.  
Concrete failure scenario: On a service account named `git`, the motivating remote still refuses in `main` and appears as `user@github.com` in evidence review.  
Proposed change: Require transport-exemption provenance to survive the scrubbed rescan while credential scanning remains unchanged. Add main and evidence tests with `Scrub.user == "git"`.

P4  
Location: Acceptance criterion 4  
Severity: minor  
Evidence: confirmed — `corp-mail.example` is RFC 2606-reserved under `_is_reserved`, contrary to the criterion’s wording.  
Problem: The required operator fixture is ambiguous.  
Concrete failure scenario: An implementer reuses `op.erator@corp-mail.example`, believing it tests a non-reserved operator domain.  
Proposed change: Name an explicit fixture such as `op.erator@corp-mail.example.co`.

P5  
Location: Scope §2; Acceptance criterion 6  
Severity: minor  
Evidence: confirmed — neither the test directory nor the consumer suites are named.  
Problem: “Tests under the named test directory” and “its consumers” are not actionable from the specification.  
Concrete failure scenario: Tests are added to the wrong suite or omit a consumer such as `p475_kv`.  
Proposed change: State the exact test path and enumerate the required consumer suites.
