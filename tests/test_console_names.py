"""The console names the four measures the brief asks for, on the command center and the results page."""
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "web" / "src"


@pytest.mark.parametrize("page", ["Command.tsx", "Results.tsx"])
def test_the_four_measures_carry_the_briefs_names(page):
    text = (SRC / page).read_text()
    missing = [name for name in ("Contacted", "Resolved", "Rescued %", "Time to resolve")
               if f'"{name}"' not in text and f'label="{name}"' not in text]
    assert not missing
