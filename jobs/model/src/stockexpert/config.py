"""Fixed settings from docs/03-design.md. Changing any of them makes a new model version."""

from dataclasses import dataclass, field
from typing import Literal

Horizon = Literal["1m", "12m"]
HORIZON_DAYS: dict[Horizon, int] = {"1m": 20, "12m": 252}


def _weights() -> dict[Horizon, dict[str, float]]:
    return {
        "1m": {
            "mom_3m": 0.30,
            "rel_1m": 0.20,
            "near_high": 0.20,
            "vol_trend": 0.15,
            "low_vol_60": 0.15,
        },
        "12m": {
            "mom_12m": 0.40,
            "above_200d": 0.20,
            "low_vol_252": 0.20,
            "small_drawdown": 0.20,
        },
    }


@dataclass(frozen=True)
class Settings:
    top_n: int = 10
    min_traded_value: float = 10_000_000  # PKR a day, median
    liquidity_days: int = 60
    min_traded_share: float = 0.95
    min_history: dict[Horizon, int] = field(default_factory=lambda: {"1m": 130, "12m": 252})
    cost_per_side: float = 0.005
    download_days: int = 430  # calendar days, the same window the past-data test uses
    price_limit: float = 0.10
    # Assumption: check against PSX's circuit-breaker rules before using real data.
    price_limit_min_pkr: float = 1.0
    ordinary_type: str = "Common Stock"
    max_failed_downloads: float = 0.05
    weights: dict[Horizon, dict[str, float]] = field(default_factory=_weights)


SETTINGS = Settings()
VERSION = "v1.0"  # change this whenever a setting or rule above changes
