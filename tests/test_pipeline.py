import json

import httpx
import pytest
from groq import Groq
from fastapi.testclient import TestClient

from app.judge import Finding, GroqJudge, HeuristicJudge, Verdict, make_judge
from app.main import create_app
from app.routing import route
from app.rubric import load_rubric

TASK = "Summarise this policy for a customer in exactly 3 bullet points, in a friendly tone."
SRC = "Refunds are available within 30 days of purchase with a receipt. Refunds arrive within 5-7 business days."
GOOD = "- Refunds within 30 days with a receipt.\n- Money back within 5-7 business days.\n- Thanks for shopping with us."
BAD = "- Refunds within 60 days.\n- Always refundable.\n- Money back within 5-7 business days."


def client(tmp_path, judge=None):
    return TestClient(create_app(f"sqlite:///{tmp_path}/t.db", judge=judge))


def submit(c, response):
    return c.post("/submissions", json={"annotator_id": "ann-01", "task": TASK, "source": SRC, "response": response}).json()["id"]


def test_heuristic_passes_faithful_answer():
    v = HeuristicJudge().review(load_rubric(), TASK, SRC, GOOD)
    assert v.overall == "pass"


def test_heuristic_flags_invented_terms_as_critical():
    v = HeuristicJudge().review(load_rubric(), TASK, SRC, BAD)
    f = {x.criterion: x for x in v.findings}
    assert f["faithfulness"].severity == "critical"
    assert "60" in f["faithfulness"].rationale and "always" in f["faithfulness"].rationale
    assert v.rework_note


def test_routing_rules():
    assert route(1, "critical") == "rework"
    assert route(1, "major") == "human_review"
    assert {route(i, "pass") for i in range(200)} == {"approved", "audit"}


def test_critical_goes_back_to_annotator(tmp_path):
    c = client(tmp_path)
    sid = submit(c, BAD)
    r = c.post(f"/submissions/{sid}/ai-review").json()
    assert r["route"] == "rework" and r["status"] == "returned_for_rework"
    assert c.post(f"/submissions/{sid}/ai-review").status_code == 409


class FixedJudge:
    name = "fixed"

    def __init__(self, sev):
        self.sev = sev

    def review(self, rubric, task, source, response):
        return Verdict(findings=[Finding(criterion=c.id, severity=self.sev, rationale="test") for c in rubric.criteria],
                       rework_note="")


def test_major_goes_to_human_queue_and_agreement_is_tracked(tmp_path):
    c = client(tmp_path, judge=FixedJudge("major"))
    sid = submit(c, GOOD)
    c.post(f"/submissions/{sid}/ai-review")
    q = c.get("/queue").json()
    assert [x["id"] for x in q] == [sid]
    r = c.post(f"/submissions/{sid}/human-review",
               json={"reviewer_id": "rev-1", "overall": "major", "decision": "rework", "note": "fix bullet 2"}).json()
    assert r["status"] == "returned_for_rework"
    m = c.get("/metrics").json()
    assert m["ai_human_agreement"] == {"pairs": 1, "rate": 1.0}
    assert c.get("/queue").json() == []


def test_human_review_rejected_for_auto_routes(tmp_path):
    c = client(tmp_path, judge=FixedJudge("critical"))
    sid = submit(c, BAD)
    c.post(f"/submissions/{sid}/ai-review")
    r = c.post(f"/submissions/{sid}/human-review", json={"reviewer_id": "r", "overall": "pass", "decision": "approve"})
    assert r.status_code == 409


def test_unknown_submission_404(tmp_path):
    assert client(tmp_path).post("/submissions/999/ai-review").status_code == 404


def mock_groq(handler):
    return GroqJudge(client=Groq(
        api_key="test", max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    ))


def completion(content, finish="stop"):
    return httpx.Response(200, json={
        "id": "test", "created": 1, "model": "openai/gpt-oss-120b", "object": "chat.completion",
        "choices": [{"index": 0, "finish_reason": finish,
                     "message": {"role": "assistant", "content": content}}],
    })


def test_groq_structured_review(monkeypatch):
    monkeypatch.delenv("JUDGE_MODEL", raising=False)
    rubric = load_rubric()
    expected = FixedJudge("pass").review(rubric, TASK, SRC, GOOD)

    def handler(request):
        body = json.loads(request.content)
        assert request.url.path.endswith("/chat/completions")
        assert body["model"] == "openai/gpt-oss-120b"
        assert SRC in body["messages"][1]["content"]
        fmt = body["response_format"]
        assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"]
        schema = fmt["json_schema"]["schema"]
        assert schema["additionalProperties"] is False
        assert schema["$defs"]["Finding"]["additionalProperties"] is False
        return completion(expected.model_dump_json())

    assert mock_groq(handler).review(rubric, TASK, SRC, GOOD) == expected


@pytest.mark.parametrize("reply", [
    completion("invalid"),
    completion(None, "length"),
    completion('{"findings":[],"rework_note":""}'),
    httpx.Response(429, json={"error": {"message": "rate limit"}}),
])
def test_groq_unavailable_routes_to_human(reply):
    verdict = mock_groq(lambda request: reply).review(load_rubric(), TASK, SRC, GOOD)
    assert route(1, verdict.overall) == "human_review"


def test_groq_configuration(monkeypatch):
    monkeypatch.setenv("JUDGE_BACKEND", "groq")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        make_judge()
    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setenv("JUDGE_MODEL", "custom-model")
    judge = make_judge()
    assert judge.name == "groq" and judge.model == "custom-model"
