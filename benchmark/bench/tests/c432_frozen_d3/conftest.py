"""Delivery 3: reuse the delivery-2 adapters (toy policy, fake `docker info`, required-Docker flag) and add the one place every
guess about the rulings (`.gate-material/rulings.md`: C437, S37-P36) lives. Adjust only the constants below."""

from bench.tests.c432_frozen_d2 import conftest as d2          # importing applies the adapters to the frozen harness
from bench.tests.c432_frozen_d2.conftest import POLICY, toy_policy  # noqa: F401

_fake_docker_on_path = d2._fake_docker_on_path                   # the autouse fixture, re-exported to this directory

# C437: the two named shared inputs a parallel worker may READ, as paths under `$STACK_WORKDIR` (the real directory names are
# the candidate's; the toy tree creates these and the tests use them).
SHARED_READ_ROOTS = ("polyglot-benchmark", "opencode-2.0.20")   # delivery 4: the candidate's `stack_suite.SHARED_INPUTS`
# The reason an approval carries when it was approved on the strength of such a read (matched case-insensitively as a substring).
SHARED_READ_REASON = "shared read"
# Optional policy key naming the roots, written into the toy policy when the candidate reads them from there (None: the roots
# are built into the candidate, nothing is written).
SHARED_READS_POLICY_KEY = None
# S37-P36: the command and flag.
REHASH_ARGV = ("-m", "bench.stack_lanes", "rehash")
ACCEPT_FLAG = "--accept-shared"
# Words that mark a policy entry as refreshed automatically (any key or string value of the entry containing one).
REFRESH_MARKS = ("refresh", "rehash", "auto")
# The approved state is the committed state of the toy repository (`git init` at the toy root); `rehash` compares to it.
# Splittable marking (Design 1): the policy key holding the list of splittable modules (None: marking is not testable yet).
SPLITTABLE_POLICY_KEY = "splittable"
# Step 0 / report: unclassified modules with a measured time were 130 (143.4 s) before the audit the rulings ask for.
UNCLASSIFIED_BEFORE_AUDIT = 130
