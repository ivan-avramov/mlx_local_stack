import pytest

from bench.tests.s35_archive_level.world import World


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)
