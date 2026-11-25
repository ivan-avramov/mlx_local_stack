P1 — Round-1 bare `git` finding  
- Location: `material/p426_harvest.candidate.py`, lines 445–454  
- Severity: major, resolved  
- Evidence: confirmed  
- Problem: Bare `git@…` could have been exempted.  
- Scenario: `git@gmail.com` must refuse. It remains personal unless followed by `:` or preceded by `://`.  
- Proposed change: none.

P2 — Round-1 JSON-boundary finding  
- Location: `material/p426_harvest.candidate.py`, lines 430–453  
- Severity: major, resolved for actual JSON escapes  
- Evidence: confirmed  
- Problem: Serialized `\ngit@…` was scanned as `ngit@…`.  
- Scenario: JSON containing `"a\ngit@github.com:x/y.git"` now passes. All specified escapes and backslash parity are implemented.  
- Proposed change: retain the behavior, but constrain it to JSON context as P5 describes.

P3 — Round-1 box account named `git`  
- Location: `material/spec.md`, supported conditions/non-goals  
- Severity: none; accepted residual  
- Evidence: confirmed  
- Problem: Scrubbing a box user named `git` can alter classification.  
- Scenario: `Scrub.user == "git"`.  
- Proposed change: none within the stated scope. It remains unresolved but explicitly unsupported.

P4 — Remaining round-1 findings  
- Location: `material/p426_harvest.candidate.py`, lines 499–528; `material/spec.md`; `material/frozen_tests.py`  
- Severity: major, resolved  
- Evidence: confirmed  
- Problem: Operator precedence, divergent predicates, undefined terminology, reserved operator fixtures, and unnamed test placement.  
- Scenario: An operator-domain transport must still refuse in both destinations. `_is_operator` runs before exemption; one transport flag drives both paths. The term, non-reserved fixture, and test directory are specified.  
- Proposed change: none.

P5 — Escape recognition leaks personal addresses in non-JSON text  
- Location: `material/p426_harvest.candidate.py`, lines 430–453  
- Severity: major  
- Evidence: confirmed; reproduced  
- Problem: `_escape_ends_at` treats escape-looking characters as JSON escapes without establishing that they occur inside a JSON string. This goes beyond the specification’s “JSON string escape” boundary and weakens plain-text protection.  
- Concrete failure scenario: `C:\ngit@corp.io:x` produces `('ngit@corp.io', transport=True)` and reaches `main` without `email`.  
- Frozen-test gap: No plain-text escape-lookalike must-refuse case.  
- Proposed change: recognize escape boundaries only inside lexically valid JSON strings; use ordinary local-part boundaries elsewhere.

P6 — “Transport syntax” remains too broad to preserve personal-address protection  
- Location: `material/p426_harvest.candidate.py`, line 454  
- Severity: major  
- Evidence: confirmed; reproduced  
- Problem: Any scheme’s `://git@…` and any colon immediately after the domain are exempted. These shapes are not sufficient evidence of a Git SSH transport and contradict the goal that every personal address still refuses.  
- Concrete failure scenarios: `git@gmail.com: thanks` and `https://git@gmail.com/x` both classify `git@gmail.com` as transport and can reach the public branch.  
- Frozen-test gap: Both known residual cases are absent.  
- Proposed change: restrict URL forms to SSH-bearing Git schemes; require a non-whitespace repository path for scp-like forms and fail closed on hosts/forms that remain semantically ambiguous.

P7 — JSON-escaped transport delimiters still refuse  
- Location: `material/p426_harvest.candidate.py`, line 454  
- Severity: major  
- Evidence: confirmed; reproduced  
- Problem: The candidate handles escapes before `git` but not escapes within transport syntax, despite supporting raw JSON strings with escapes.  
- Concrete failure scenarios: `{"remote":"ssh:\/\/git@gitlab.com/x/y.git"}` and `{"remote":"git@github.com\u003aexercism/cpp.git"}` decode to valid transport forms but classify as personal addresses.  
- Frozen-test gap: `\/` is tested only before a colon-form identity, not inside `://`; escaped `:` is untested.  
- Proposed change: classify decoded JSON string values, or make the JSON lexer normalize escaped transport delimiters before applying the predicate.
