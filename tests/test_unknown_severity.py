from app.routing import route


def test_unknown_severity_never_auto_approves():
    for severity in ("", "majo", "unknown"):
        assert route(1, severity) == "human_review"
    assert route(1, "pass") in {"approved", "audit"}
