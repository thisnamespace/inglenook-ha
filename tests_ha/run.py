"""Run the real-Home-Assistant integration tests.

    /path/to/venv/bin/python tests_ha/run.py -q tests_ha

These tests need Home Assistant and the test plugin installed. The shims below
are test-harness compatibility only (they reconcile symbol locations between the
pinned plugin and this Home Assistant build); they do not touch the code under
test. The fast unit suite in tests/ needs none of this and is what CI runs.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import homeassistant  # noqa: E402  must precede the plugin importing httpx

import homeassistant.components.logger as _lg  # noqa: E402
from homeassistant.components.logger import helpers as _lh  # noqa: E402

if not hasattr(_lg, "_clear_logger_overwrites"):
    _lg._clear_logger_overwrites = _lh._clear_logger_overwrites

import habluetooth.util as _hu  # noqa: E402

if not hasattr(_hu, "recover_adapter"):
    _hu.recover_adapter = lambda *a, **k: None

import pytest  # noqa: E402

sys.exit(pytest.main(sys.argv[1:] or ["-q", "-o", "asyncio_mode=auto", "tests_ha"]))
