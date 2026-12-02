"""Gedeelde fixtures voor de Home Assistant-tests.

De HA-tests (test_config_flow.py, test_init.py) vereisen
pytest-homeassistant-custom-component; zonder dat pakket worden ze
overgeslagen en draaien alleen de pure parser- en API-tests.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Repo-root op het pad zodat `custom_components.onntrack` importeerbaar is
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import pytest_homeassistant_custom_component  # noqa: F401
except ImportError:
    collect_ignore = ["test_config_flow.py", "test_init.py"]
else:

    @pytest.fixture(autouse=True)
    def auto_enable_custom_integrations(enable_custom_integrations):
        """Laat HA de integratie uit custom_components laden."""
        yield
