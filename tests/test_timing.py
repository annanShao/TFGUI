import time
from tfgui.timing import measure

def test_measure_collects_samples():
    r = measure(lambda: time.sleep(0.01), n=5)
    assert r["n"] == 5
    assert r["mean_ms"] >= 10
    assert "p50_ms" in r and "min_ms" in r and "max_ms" in r
