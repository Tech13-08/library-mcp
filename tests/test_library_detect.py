"""Tests for catalog system fingerprint detection"""

import pytest

from src.library_detect import FINGERPRINTS, detect_system


@pytest.mark.parametrize(("system", "markers"), sorted(FINGERPRINTS.items()))
def test_detect_system(system, markers):
    html = "<html>" + " ".join(markers) + "</html>"
    assert detect_system(html) == system


@pytest.mark.parametrize(("system", "markers"), sorted(FINGERPRINTS.items()))
def test_detect_system_partial_markers(system, markers):
    html = "<html>" + markers[0] + "</html>"
    assert detect_system(html) is None


def test_detect_system_unknown():
    assert detect_system("<html>some other catalog</html>") is None
