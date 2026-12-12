"""Delivery 7 (operator ruling C443): the simplified gate. Reuses the delivery-2 adapters (importing applies them to the frozen
harness: the v2 policy, the two-level `approve`, the fake `docker info`, the required-Docker flag)."""

from bench.tests.c432_frozen_d2 import conftest as d2
from bench.tests.c432_frozen_d2.conftest import POLICY, toy_policy  # noqa: F401

_fake_docker_on_path = d2._fake_docker_on_path     # the autouse fixture, re-exported to this directory
