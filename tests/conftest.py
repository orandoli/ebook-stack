import sys
from pathlib import Path
from unittest import TestCase

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# The legacy regression script runs and exits at import time.
collect_ignore = ["test_zweb.py"]


@pytest.fixture(autouse=True)
def temporary_directory_for_unittest(request):
    if isinstance(request.instance, TestCase):
        request.instance._pytest_tmp_path = request.getfixturevalue("tmp_path")
