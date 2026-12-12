import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import rag  # noqa: E402

TIERS = [90, 110, 200]
BONUS = [50, 1350]
NAME = "예시캐릭터"


class FakeLLM:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def __call__(self, messages):
        self.calls.append(messages[-1]["content"])
        item = self.script.pop(0)
        return item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)


@pytest.fixture(scope="session")
def index():
    return rag.build_index()


@pytest.fixture(scope="session")
def injected_index():
    return rag.build_index([ROOT / "tests" / "fixtures" / "99_injection_test.md"])
