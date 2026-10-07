"""Load the rubric and define the severity scale."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

Severity = Literal["pass", "minor", "major", "critical"]
SEVERITY_RANK: dict[str, int] = {"pass": 0, "minor": 1, "major": 2, "critical": 3}


class Criterion(BaseModel):
    id: str
    question: str
    critical_if: str


class Rubric(BaseModel):
    name: str
    description: str
    criteria: list[Criterion]


def load_rubric(path: str | Path | None = None) -> Rubric:
    path = Path(path or Path(__file__).resolve().parent.parent / "rubric.yaml")
    return Rubric.model_validate(yaml.safe_load(path.read_text()))


def worst(severities: list[str]) -> str:
    return max(severities, key=lambda s: SEVERITY_RANK[s]) if severities else "pass"
