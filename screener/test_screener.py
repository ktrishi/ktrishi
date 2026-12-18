"""Self-check on synthetic data: python -m pytest screener/ (or python screener/test_screener.py)."""
import numpy as np
import pandas as pd
from screener import analyse, levels, run


def frame(close, vol=1e6):
    close = np.asarray(close, float)
    idx = pd.bdate_range("2025-01-01", periods=len(close))
    v = np.full(len(close), vol)
    return pd.DataFrame({"open": close, "high": close * 1.01, "low": close * 0.99, "close": close, "volume": v}, idx)


def test_breakout_detected_with_sane_plan():
    rng = np.random.default_rng(0)
    up = np.linspace(100, 160, 240) + rng.normal(0, 1, 240)
    base = 160 + rng.normal(0, 1.5, 40)  # 2-month base under ~163
    c = np.r_[up, base, 170]
    df = frame(c)
    df.iloc[-1, df.columns.get_loc("volume")] = 3e6   # 3x volume on breakout
    df.iloc[-1, df.columns.get_loc("low")] = 163       # closes near day high
    r = analyse(df, frame(np.linspace(100, 110, len(c))))
    assert r["setup"] == "BREAKOUT", r
    assert r["stop"] < r["entry"] < r["target"]
    assert r["rs_vs_nifty"] > 0 and r["trend_pts"] >= 5


def test_downtrend_is_avoid():
    r = analyse(frame(np.linspace(200, 100, 300)), frame(np.linspace(100, 110, 300)))
    assert r["setup"] == "AVOID" and np.isnan(r["entry"])


def test_levels_cluster_repeated_tops():
    c = np.tile(np.r_[np.linspace(90, 100, 10), np.linspace(100, 90, 10)], 6)
    zones = levels(frame(c))
    assert any(abs(p - 101) < 1.5 and n >= 4 for p, n in zones), zones


def test_run_applies_liquidity_gate():
    c = np.linspace(100, 150, 300)
    data = {"NIFTY": frame(c), "LIQ": frame(c, 1e6), "ILLIQ": frame(c, 1e3)}
    res = run(["LIQ", "ILLIQ", "MISSING"], data.get)
    assert list(res.index) == ["LIQ"]


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f(); print("ok", name)
