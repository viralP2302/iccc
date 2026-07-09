"""Lightweight, dependency-free cost forecasting engine.

This is our *own* analytics layer (not Azure's forecast). It runs on the monthly
spend history we accumulate in ``subscription_cost_history`` and predicts the next
billing month for any scope (a single subscription or the whole org).

Methodology (mirrors a classic SPSS time-series forecasting study)
------------------------------------------------------------------
1. Treat monthly spend as a univariate time series.
2. Fit several **candidate models** rather than committing to one.
3. **Validate** each with rolling one-step-ahead backtesting and score it with
   **MAE, RMSE and MAPE** (the same metrics SPSS reports).
4. **Auto-select** the model with the lowest validation error (this is the
   "Expert Modeler" idea - the data picks the model, not us).
5. Return the next-month forecast with a **confidence band** and the full model
   **comparison table**, so the UI can show the validation just like a report.

Candidate models
----------------
* ``last``              - naive carry-forward (baseline, always available).
* ``moving_average``    - average of the last up-to-12 months (deck's 12-mo MA).
* ``linear_regression`` - least-squares trend line.
* ``holt``              - Holt's linear / double exponential smoothing (level+trend).
* ``seasonal_naive``    - same month one period (12 mo) ago.
* ``holt_winters``      - triple exponential smoothing (level+trend+season).

Data requirements
-----------------
Trend models (linear/holt) work from ~3-4 points. Seasonal models need a full
period to *forecast* and ~2 periods to *validate*, so with ~13 months they are
offered but usually can't out-validate the trend models yet; the engine will
naturally promote them once ~24+ months of history exist.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

SEASONAL_PERIOD = 12  # monthly data -> yearly season

# A model must clear this many validated one-step predictions before it is allowed
# to *win* selection. Stops a seasonal model winning on a single lucky point.
_MIN_VALIDATION_POINTS = 3
# Trend models need at least this much history to be offered at all.
_MIN_HISTORY_FOR_TREND = 3
_MOVING_AVERAGE_WINDOW = 12

# Predictor signature: (values) -> next single value (one step ahead).
Predictor = Callable[[list[float]], float]


@dataclass
class ModelScore:
    name: str
    mae: float | None
    rmse: float | None
    mape: float | None
    validation_points: int

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "mae": round(self.mae, 2) if self.mae is not None else None,
            "rmse": round(self.rmse, 2) if self.rmse is not None else None,
            "mape": round(self.mape, 4) if self.mape is not None else None,
            "validation_points": self.validation_points,
        }


@dataclass
class Forecast:
    predicted: float
    lower: float
    upper: float
    method: str
    confidence: str  # "high" | "medium" | "low"
    mae: float | None
    rmse: float | None
    mape: float | None
    history_points: int
    comparison: list[ModelScore] = field(default_factory=list)
    candidates: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "predicted": round(self.predicted, 2),
            "lower": round(self.lower, 2),
            "upper": round(self.upper, 2),
            "method": self.method,
            "confidence": self.confidence,
            "mae": round(self.mae, 2) if self.mae is not None else None,
            "rmse": round(self.rmse, 2) if self.rmse is not None else None,
            "mape": round(self.mape, 4) if self.mape is not None else None,
            "history_points": self.history_points,
            "comparison": [score.as_dict() for score in self.comparison],
            "candidates": {k: round(v, 2) for k, v in self.candidates.items()},
        }


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _linear_coeffs(values: list[float]) -> tuple[float, float]:
    """Ordinary least squares fit of value ~ index. Returns (slope, intercept)."""
    n = len(values)
    xs = [float(i) for i in range(n)]
    mx = _mean(xs)
    my = _mean(values)
    denom = sum((x - mx) ** 2 for x in xs) or 1.0
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, values)) / denom
    return slope, my - slope * mx


def _predict_last(values: list[float]) -> float:
    return values[-1]


def _predict_moving_average(values: list[float]) -> float:
    window = values[-_MOVING_AVERAGE_WINDOW:] if len(values) >= _MOVING_AVERAGE_WINDOW else values
    return _mean(window)


def _predict_linear(values: list[float]) -> float:
    slope, intercept = _linear_coeffs(values)
    return intercept + slope * len(values)


def _predict_holt(values: list[float], alpha: float = 0.5, beta: float = 0.3) -> float:
    """Holt's linear (double exponential smoothing), one step ahead."""
    if len(values) < 2:
        return values[-1]
    level = values[0]
    trend = values[1] - values[0]
    for value in values[1:]:
        prev_level = level
        level = alpha * value + (1 - alpha) * (level + trend)
        trend = beta * (level - prev_level) + (1 - beta) * trend
    return level + trend


def _predict_seasonal_naive(values: list[float], period: int = SEASONAL_PERIOD) -> float:
    """Forecast = the value one full period ago."""
    if len(values) < period:
        return values[-1]
    return values[-period]


def _predict_holt_winters(
    values: list[float],
    period: int = SEASONAL_PERIOD,
    alpha: float = 0.4,
    beta: float = 0.1,
    gamma: float = 0.3,
) -> float:
    """Additive triple exponential smoothing (Holt-Winters), one step ahead.

    Requires at least two full seasonal periods; otherwise falls back to Holt's
    linear so it never raises on short series."""
    if len(values) < 2 * period:
        return _predict_holt(values)
    # Initial level & trend from the first two seasons.
    season1 = values[:period]
    season2 = values[period : 2 * period]
    level = _mean(season1)
    trend = (_mean(season2) - _mean(season1)) / period
    seasonals = [values[i] - level for i in range(period)]
    for i, value in enumerate(values):
        seasonal = seasonals[i % period]
        prev_level = level
        level = alpha * (value - seasonal) + (1 - alpha) * (level + trend)
        trend = beta * (level - prev_level) + (1 - beta) * trend
        seasonals[i % period] = gamma * (value - level) + (1 - gamma) * seasonal
    return level + trend + seasonals[len(values) % period]


_MODELS: dict[str, Predictor] = {
    "last": _predict_last,
    "moving_average": _predict_moving_average,
    "linear_regression": _predict_linear,
    "holt": _predict_holt,
    "seasonal_naive": _predict_seasonal_naive,
    "holt_winters": _predict_holt_winters,
}


def _min_train_for(name: str) -> int:
    if name in {"seasonal_naive", "holt_winters"}:
        return SEASONAL_PERIOD
    if name in {"linear_regression", "holt"}:
        return _MIN_HISTORY_FOR_TREND
    return 1


def _backtest(values: list[float], name: str) -> ModelScore:
    """Rolling one-step-ahead validation. For each eligible split point t we train
    on values[:t] and predict values[t], collecting absolute / squared /
    percentage errors -> MAE, RMSE, MAPE."""
    predictor = _MODELS[name]
    start = max(_min_train_for(name), 1)
    abs_errors: list[float] = []
    sq_errors: list[float] = []
    pct_errors: list[float] = []
    for split in range(start, len(values)):
        train = values[:split]
        actual = values[split]
        try:
            predicted = predictor(train)
        except Exception:
            continue
        err = predicted - actual
        abs_errors.append(abs(err))
        sq_errors.append(err * err)
        denom = abs(actual) if abs(actual) > 1e-9 else 1.0
        pct_errors.append(abs(err) / denom)
    n = len(abs_errors)
    if n == 0:
        return ModelScore(name, None, None, None, 0)
    mae = _mean(abs_errors)
    rmse = (_mean(sq_errors)) ** 0.5
    mape = _mean(pct_errors)
    return ModelScore(name, mae, rmse, mape, n)


def _confidence_from(mape: float | None, validation_points: int) -> str:
    if mape is None or validation_points < _MIN_VALIDATION_POINTS:
        return "low"
    if mape <= 0.10 and validation_points >= 6:
        return "high"
    if mape <= 0.25:
        return "medium"
    return "low"


def forecast_next(history: list[float]) -> Forecast:
    """Forecast the next month from an ascending list of completed monthly totals.

    Auto-selects the best-backtested model and returns a prediction with a
    confidence band plus the full model-comparison table. Negative predictions are
    clamped to 0 (spend can't be < 0)."""
    values = [float(v) for v in history if v is not None]

    if not values:
        return Forecast(0.0, 0.0, 0.0, "none", "low", None, None, None, 0)
    if len(values) == 1:
        v = max(values[0], 0.0)
        return Forecast(v, v, v, "last", "low", None, None, None, 1, candidates={"last": v})

    # Forward (next-month) prediction for every model that has enough history.
    candidates: dict[str, float] = {}
    for name, predictor in _MODELS.items():
        if len(values) < _min_train_for(name):
            continue
        try:
            candidates[name] = max(predictor(values), 0.0)
        except Exception:
            continue

    comparison = [_backtest(values, name) for name in candidates]

    # Eligible winners: validated on enough points. Prefer lowest MAPE.
    eligible = [s for s in comparison if s.mape is not None and s.validation_points >= _MIN_VALIDATION_POINTS]
    if eligible:
        best = min(eligible, key=lambda s: s.mape)
    else:
        # Not enough history to validate properly: prefer a trend-aware model.
        fallback_order = ["holt", "linear_regression", "moving_average", "last"]
        best_name = next((n for n in fallback_order if n in candidates), next(iter(candidates)))
        best = next((s for s in comparison if s.name == best_name), ModelScore(best_name, None, None, None, 0))

    predicted = candidates[best.name]
    confidence = _confidence_from(best.mape, best.validation_points)

    # Confidence band widens with backtest error (coarse 20% when unvalidated).
    band_pct = best.mape if best.mape is not None else 0.20
    band = predicted * band_pct
    comparison.sort(key=lambda s: (s.mape is None, s.mape if s.mape is not None else 0.0))

    return Forecast(
        predicted=predicted,
        lower=max(predicted - band, 0.0),
        upper=predicted + band,
        method=best.name,
        confidence=confidence,
        mae=best.mae,
        rmse=best.rmse,
        mape=best.mape,
        history_points=len(values),
        comparison=comparison,
        candidates=candidates,
    )
