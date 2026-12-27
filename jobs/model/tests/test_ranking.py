import pandas as pd
import pytest
from helpers import bars_from

from stockexpert.config import SETTINGS
from stockexpert.ranking import CAUTIONS, REASONS, rank_stocks, top_picks
from stockexpert.sample import make_bars, make_securities
from stockexpert.trading import locked_days


def rank(bars, n, horizon="1m"):
    return rank_stocks(bars, make_securities(n), bars.date.max(), horizon)


@pytest.fixture(scope="module")
def ranked():
    return rank(make_bars(drift={"S007": 0.012}), 30)


def test_strongest_trend_ranks_near_the_top(ranked):
    """Volume and steadiness are random here, so another share may still be first."""
    row = ranked.set_index("symbol").loc["S007"]
    assert row["rank"] <= 3
    assert [row.signals[n] for n in ("mom_3m", "rel_1m", "near_high")] == [100, 100, 100]
    assert ranked["rank"].tolist() == list(range(1, 31))


def test_score_is_the_share_ranked_below(ranked):
    assert ranked.score.between(0, 100).all()
    assert ranked.score.iloc[0] == pytest.approx(100 * 29 / 30, abs=0.1)
    assert ranked.score.iloc[-1] == 0


def test_equal_scores_are_ordered_by_symbol():
    one = bars_from([100.0] * 300, volume=1_000_000)
    bars = pd.concat([one.assign(symbol=s) for s in ("S002", "S000", "S001")], ignore_index=True)
    r = rank(bars, 3)
    assert r.symbol.tolist() == ["S000", "S001", "S002"]
    assert r.score.nunique() == 1


def test_short_and_empty_lists():
    assert len(top_picks(rank(make_bars(n_symbols=6), 6))) == 6
    assert len(top_picks(rank(make_bars(n_symbols=12), 12))) == 10
    empty = rank(make_bars(n_symbols=6, n_days=50), 6)
    assert empty.empty and list(empty.columns) == [
        "symbol", "rank", "score", "risk", "reasons", "caution", "signals",
    ]  # fmt: skip
    assert top_picks(empty).empty


def test_risk_thirds(ranked):
    assert ranked.risk.value_counts().to_dict() == {"Low": 10, "Medium": 10, "High": 10}


def test_locked_stock_is_high_risk():
    bars = make_bars()
    calm = rank(bars, 30).query("risk == 'Low'").symbol.iloc[0]
    row = bars[bars.symbol == calm].index[-2]
    bars.loc[row, ["high", "close", "adjusted_close"]] = bars.close[row - 1] * 1.10
    assert rank(bars, 30).set_index("symbol").risk[calm] == "High"


def test_reasons_and_caution_are_plain_text(ranked):
    top = ranked.iloc[0]
    weights = SETTINGS.weights["1m"]
    assert set(top.signals) == set(weights)
    parts = sorted(weights, key=lambda n: -weights[n] * top.signals[n])
    assert top.reasons == [REASONS[parts[0]], REASONS[parts[1]]]
    assert top.caution == CAUTIONS[min(weights, key=lambda n: top.signals[n])]


def test_every_signal_has_texts():
    names = {n for w in SETTINGS.weights.values() for n in w}
    assert names == set(REASONS) == set(CAUTIONS)


@pytest.mark.parametrize(
    ("previous", "open_", "close", "expected"),
    [
        (100, 105, 109.4, (False, False, False, False)),
        (100, 109.6, 105, (True, False, False, False)),
        (100, 105, 109.6, (False, True, False, False)),
        (100, 90.4, 95, (False, False, True, False)),
        (100, 95, 90.4, (False, False, False, True)),
        (5, 5.5, 5.5, (False, False, False, False)),  # the limit is PKR 1, not 10%
        (5, 5.99, 4.01, (True, False, False, True)),
    ],
)
def test_locked_days(previous, open_, close, expected):
    d = locked_days(bars_from([previous, close], opens=[previous, open_]))
    assert tuple(d.iloc[1][["open_up", "close_up", "open_down", "close_down"]]) == expected
    assert not d.iloc[0][["open_up", "close_up", "open_down", "close_down"]].any()


def test_split_is_not_a_lock():
    bars = bars_from([100.0, 50.0])
    bars.loc[0, "adjusted_close"] = 50.0
    bars.loc[1, "open"] = 50.0
    assert not locked_days(bars).iloc[1][["open_down", "close_down"]].any()
