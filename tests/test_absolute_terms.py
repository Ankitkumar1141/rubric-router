from app.judge import HeuristicJudge
from app.rubric import Criterion, Rubric


def review(source, response):
    criterion = Criterion(id="faithfulness", question="Check", critical_if="Mismatch")
    rubric = Rubric(name="Test", description="Test", criteria=[criterion])
    return HeuristicJudge().review(rubric, "", source, response).overall


def test_absolute_terms():
    assert review("Call us", "Call us whenever convenient") == "pass"
    assert review("Call whenever convenient", "Never call") == "critical"
