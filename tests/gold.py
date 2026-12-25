"""The private gold conversations. Tests that need them skip, loudly, when the file is absent."""
import json
from pathlib import Path

import pytest

GOLD_FILE = Path(__file__).parent / "data/private/sample_conversations.jsonl"


def gold_rows() -> list[dict]:
    if not GOLD_FILE.exists():
        pytest.skip(f"SKIPPED: private gold file not found at {GOLD_FILE}")
    return [json.loads(line) for line in GOLD_FILE.read_text().splitlines()]
