from app.rules import evaluate, evaluate_metrics, guess_activity


def P(x, y, helmet=True):
    return {"cls": "person", "box": [x, y, 0.04, 0.15], "helmet": helmet}


def kinds(objs, zones=None):
    return {f.kind for f in evaluate(objs, zones)}


def test_no_helmet():
    assert kinds([P(0.1, 0.5), P(0.3, 0.5, False)]) == {"no_helmet"}
    assert kinds([P(0.1, 0.5)]) == set()


def test_under_load():
    load = {"cls": "crane_load", "box": [0.4, 0.1, 0.2, 0.1]}
    assert "under_load" in kinds([load, P(0.45, 0.5)])
    assert "under_load" not in kinds([load, P(0.9, 0.5)])


def test_near_machine_levels():
    exc = {"cls": "excavator", "box": [0.5, 0.5, 0.2, 0.2]}
    f = evaluate([exc, P(0.55, 0.55)])
    assert f[0].kind == "near_machine" and f[0].level == "h"
    assert not evaluate([exc, P(0.0, 0.0)])


def test_zone():
    z = [{"name": "開口", "box": [0.8, 0.4, 0.2, 0.5], "level": "h"}]
    assert kinds([P(0.85, 0.5)], z) == {"zone"}


def test_wind():
    assert evaluate_metrics({"weather": {"wind": 12}}, 10)[0].kind == "wind"
    assert evaluate_metrics({"weather": {"wind": 5}}, 10) == []


def test_activity():
    assert guess_activity([{"cls": "rebar"}, {"cls": "person"}]) == "鋼筋作業"
    assert guess_activity([]) == "無人作業"
