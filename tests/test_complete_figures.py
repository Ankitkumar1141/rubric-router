from app.judge import HeuristicJudge
from app.rubric import Criterion, Rubric


def review(source, response):
    criterion = Criterion(id="completeness", question="Check", critical_if="Mismatch")
    rubric = Rubric(name="Test", description="Test", criteria=[criterion])
    return HeuristicJudge().review(rubric, "", source, response).overall


def test_complete_figures():
    assert review("5 days", "15 days") == "major"
    assert review("3 - 5 days", "3-5 days") == "pass"
