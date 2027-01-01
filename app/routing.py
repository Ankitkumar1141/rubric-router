"""Route a submission after AI review. Thresholds are deliberately simple and easy to audit."""
from __future__ import annotations

import hashlib

AUDIT_RATE = 0.10        # share of AI-approved work a human still checks
SPOT_CHECK_RATE = 0.30   # share of minor-only work a human checks


def _sample(submission_id: int, rate: float) -> bool:
    h = int(hashlib.sha256(str(submission_id).encode()).hexdigest(), 16)
    return (h % 10_000) / 10_000 < rate


def route(submission_id: int, overall: str) -> str:
    """Return one of: rework, human_review, spot_check, audit, approved."""
    if overall == "critical":
        return "rework"
    if overall == "major":
        return "human_review"
    if overall == "minor":
        return "spot_check" if _sample(submission_id, SPOT_CHECK_RATE) else "approved"
    if overall != "pass":
        return "human_review"
    return "audit" if _sample(submission_id, AUDIT_RATE) else "approved"


NEEDS_HUMAN = {"human_review", "spot_check", "audit"}
