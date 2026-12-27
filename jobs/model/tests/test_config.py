import pytest

from stockexpert.config import HORIZON_DAYS, SETTINGS


def test_settings_match_design():
    s = SETTINGS
    assert HORIZON_DAYS == {"1m": 20, "12m": 252}
    assert (s.top_n, s.min_traded_value, s.liquidity_days) == (10, 10_000_000, 60)
    assert (s.min_traded_share, s.min_history) == (0.95, {"1m": 130, "12m": 252})
    assert (s.cost_per_side, s.download_days) == (0.005, 400)
    assert s.price_limit == 0.10 and s.price_limit_min_pkr == 1.0
    for weights in s.weights.values():
        assert sum(weights.values()) == pytest.approx(1.0)
