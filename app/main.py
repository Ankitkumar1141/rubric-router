"""FastAPI service: submit work, run AI first-pass review, route it, record human decisions, report metrics."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import AIReview, HumanReview, Submission, make_engine, make_sessionmaker
from .judge import Judge, make_judge
from .routing import NEEDS_HUMAN, route
from .rubric import SEVERITY_RANK, load_rubric


class SubmissionIn(BaseModel):
    annotator_id: str
    task: str
    source: str
    response: str

class HumanIn(BaseModel):
    reviewer_id: str
    overall: Literal["pass", "minor", "major", "critical"]
    decision: Literal["approve", "rework"]
    note: str = ""


def create_app(database_url: str | None = None, judge: Judge | None = None) -> FastAPI:
    SessionLocal = make_sessionmaker(make_engine(database_url))
    rubric = load_rubric()
    the_judge = judge or make_judge()
    app = FastAPI(title="LLM data QC pipeline", version="1.0")

    def db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    def as_dict(s: Submission) -> dict:
        out = {"id": s.id, "annotator_id": s.annotator_id, "status": s.status, "route": s.route}
        if s.ai_review:
            out["ai_review"] = {"backend": s.ai_review.backend, "overall": s.ai_review.overall,
                                "findings": s.ai_review.findings, "rework_note": s.ai_review.rework_note}
        if s.human_review:
            out["human_review"] = {"reviewer_id": s.human_review.reviewer_id, "overall": s.human_review.overall,
                                   "decision": s.human_review.decision, "note": s.human_review.note}
        return out

    @app.get("/rubric")
    def get_rubric():
        return rubric.model_dump()

    @app.post("/submissions", status_code=201)
    def submit(body: SubmissionIn, s: Session = Depends(db)):
        sub = Submission(**body.model_dump())
        s.add(sub)
        s.commit()
        return as_dict(sub)

    @app.post("/submissions/{sid}/ai-review")
    def ai_review(sid: int, s: Session = Depends(db)):
        sub = s.get(Submission, sid)
        if not sub:
            raise HTTPException(404, "submission not found")
        if sub.ai_review:
            raise HTTPException(409, "already reviewed")
        v = the_judge.review(rubric, sub.task, sub.source, sub.response)
        s.add(AIReview(submission_id=sub.id, backend=the_judge.name, overall=v.overall,
                       findings=[f.model_dump() for f in v.findings], rework_note=v.rework_note))
        sub.route = route(sub.id, v.overall)
        sub.status = {"rework": "returned_for_rework", "approved": "approved"}.get(sub.route, "awaiting_human")
        s.commit()
        s.refresh(sub)
        return as_dict(sub)

    @app.get("/queue")
    def queue(s: Session = Depends(db)):
        """Human review queue, worst AI severity first."""
        subs = s.scalars(select(Submission).where(Submission.status == "awaiting_human")).all()
        subs.sort(key=lambda x: (-SEVERITY_RANK[x.ai_review.overall], x.id))
        return [as_dict(x) for x in subs]

    @app.post("/submissions/{sid}/human-review")
    def human_review(sid: int, body: HumanIn, s: Session = Depends(db)):
        sub = s.get(Submission, sid)
        if not sub:
            raise HTTPException(404, "submission not found")
        if sub.route not in NEEDS_HUMAN:
            raise HTTPException(409, f"submission is routed to '{sub.route}', not a human queue")
        if sub.human_review:
            raise HTTPException(409, "already human-reviewed")
        s.add(HumanReview(submission_id=sub.id, **body.model_dump()))
        sub.status = "approved" if body.decision == "approve" else "returned_for_rework"
        s.commit()
        s.refresh(sub)
        return as_dict(sub)

    @app.get("/submissions/{sid}")
    def get_one(sid: int, s: Session = Depends(db)):
        sub = s.get(Submission, sid)
        if not sub:
            raise HTTPException(404, "submission not found")
        return as_dict(sub)

    @app.get("/metrics")
    def metrics(s: Session = Depends(db)):
        subs = s.scalars(select(Submission)).all()
        routes = Counter(x.route or "unreviewed" for x in subs)
        both = [x for x in subs if x.ai_review and x.human_review]
        agree = sum(1 for x in both if x.ai_review.overall == x.human_review.overall)
        per = defaultdict(lambda: {"submitted": 0, "critical": 0, "major": 0})
        for x in subs:
            p = per[x.annotator_id]
            p["submitted"] += 1
            if x.ai_review and x.ai_review.overall in ("critical", "major"):
                p[x.ai_review.overall] += 1
        return {
            "submissions": len(subs),
            "routes": dict(routes),
            "human_load_share": round(sum(routes[r] for r in NEEDS_HUMAN) / len(subs), 3) if subs else 0,
            "ai_human_agreement": {"pairs": len(both), "rate": round(agree / len(both), 3) if both else None},
            "annotators": dict(per),
        }

    return app


app = create_app()
