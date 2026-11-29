from app.metrics import count_metrics


def test_count_metrics():
    m = count_metrics([(10, 10), (12, 10), (7, 10)])
    assert m["n"] == 3
    assert abs(m["mae"] - 5 / 3) < 1e-9
    assert abs(m["bias"] - (-1 / 3)) < 1e-9
    assert abs(m["mape"] - 0.5 / 3) < 1e-9
    assert m["total_pred"] == 29 and m["total_ref"] == 30
    assert abs(m["total_accuracy"] - (1 - 1 / 30)) < 1e-9


def test_count_metrics_empty():
    assert count_metrics([]) is None
