from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def make_workspace_path(prefix: str) -> Path:
    path = PROJECT_ROOT / ".tmp" / "tests" / f"{prefix}_{uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def pytest_addoption(parser):
    parser.addoption(
        "--run-live-llm",
        action="store_true",
        default=False,
        help="Run live OpenRouter integration tests for Module 7.5.",
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "live_llm: marks tests that require live OpenRouter access and local env configuration",
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-live-llm"):
        return

    skip_live = pytest.mark.skip(reason="need --run-live-llm option to run live OpenRouter tests")
    for item in items:
        if "live_llm" in item.keywords:
            item.add_marker(skip_live)
