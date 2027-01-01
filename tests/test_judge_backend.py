import pytest

from app.judge import HeuristicJudge, make_judge


def test_backend_selection():
    with pytest.raises(ValueError, match="backend"):
        make_judge("grqo")
    assert isinstance(make_judge("HEURISTIC"), HeuristicJudge)
