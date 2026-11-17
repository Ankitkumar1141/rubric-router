"""Push the made-up submissions through the pipeline and print a QC report.

    python -m scripts.run_demo                 # offline heuristic judge
    JUDGE_BACKEND=groq python -m scripts.run_demo --limit 10   # Groq judge (needs credentials)
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()
    rows = [json.loads(l) for l in Path("data/sample_submissions.jsonl").read_text().splitlines() if l.strip()]
    rows = rows[: args.limit] if args.limit else rows
    db = os.path.join(tempfile.mkdtemp(), "demo.db")
    c = TestClient(create_app(f"sqlite:///{db}"))

    caught = Counter()
    for r in rows:
        sid = c.post("/submissions", json={k: r[k] for k in ("annotator_id", "task", "source", "response")}).json()["id"]
        res = c.post(f"/submissions/{sid}/ai-review").json()
        flagged = res["ai_review"]["overall"] != "pass"
        caught[(r["injected_issue"], flagged)] += 1

    m = c.get("/metrics").json()
    print(f"Submissions: {m['submissions']}")
    print("Routes:", m["routes"])
    print(f"Share needing a human: {m['human_load_share']:.0%}")
    print("\nInjected issue      flagged / total")
    for kind in sorted({k for k, _ in caught}):
        tot = caught[(kind, True)] + caught[(kind, False)]
        print(f"  {kind:<16}  {caught[(kind, True)]:>3} / {tot}")


if __name__ == "__main__":
    main()
