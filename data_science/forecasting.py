"""Chronological monthly sales forecasts with a seasonal-naive benchmark."""

from datetime import date
from math import ceil, cos, isfinite, pi, sin, sqrt
from typing import Any

from sklearn.base import clone
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from database.db import DEFAULT_DATABASE_PATH, DatabasePath, get_connection


MINIMUM_HISTORY_MONTHS = 24
MAXIMUM_HORIZON_MONTHS = 12
LAG_MONTHS = 12
SEASONAL_RIDGE_NAME = "Seasonal Ridge (trend, month, lags 1/12)"
SEASONAL_NAIVE_NAME = "Seasonal Naive (12-month lag)"
FORECAST_LIMITATION = (
    "Forecasts are demonstrations based on recorded dealership rows. Synthetic "
    "training history is not representative of the Indian car market."
)
FORECAST_METHOD_NOTE = (
    "Evaluation uses a chronological rolling one-month-ahead holdout; each holdout "
    "prediction can use the preceding month's observed sales. Stored rows use horizon-specific recursive backtest errors when available."
)


class InsufficientHistoryError(ValueError):
    """Raised when there are not enough completed monthly sales to evaluate."""


def _month_date(period: str) -> date:
    try:
        year_text, month_text = period.split("-", 1)
        year, month = int(year_text), int(month_text)
        parsed = date(year, month, 1)
    except (ValueError, TypeError) as error:
        raise ValueError(f"Invalid monthly period {period!r}; expected YYYY-MM") from error
    if parsed.strftime("%Y-%m") != period:
        raise ValueError(f"Invalid monthly period {period!r}; expected YYYY-MM")
    return parsed


def _shift_month(period: str, offset: int) -> str:
    parsed = _month_date(period)
    month_index = parsed.year * 12 + parsed.month - 1 + offset
    return f"{month_index // 12:04d}-{month_index % 12 + 1:02d}"


def _complete_months(monthly_totals: dict[str, float]) -> tuple[list[str], list[float]]:
    if not monthly_totals:
        raise InsufficientHistoryError("No completed sales are available for forecasting.")
    start = min(monthly_totals, key=_month_date)
    end = max(monthly_totals, key=_month_date)
    periods = []
    current = start
    while True:
        periods.append(current)
        if current == end:
            break
        current = _shift_month(current, 1)
    if any(period not in monthly_totals for period in periods):
        raise InsufficientHistoryError("Sales history contains unverified gaps. Supply a continuous monthly history.")
    values = [float(monthly_totals[period]) for period in periods]
    return periods, values


def _features(index: int, period: str, history: list[float]) -> list[float]:
    if len(history) < LAG_MONTHS:
        raise ValueError("At least 12 prior observations are required for features")
    month = _month_date(period).month - 1
    angle = 2 * pi * month / 12
    return [
        float(index),
        sin(angle),
        cos(angle),
        history[-1],
        history[-LAG_MONTHS],
    ]


def _metrics(actual: list[float], predicted: list[float]) -> dict[str, float]:
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": sqrt(float(mean_squared_error(actual, predicted))),
        "r_squared": float(r2_score(actual, predicted)),
    }


def _horizon_metrics(pairs):
    if not pairs:
        return {"mae":None, "rmse":None, "r_squared":None}
    actual, predicted = zip(*pairs)
    return {"mae":float(mean_absolute_error(actual,predicted)),
            "rmse":sqrt(mean_squared_error(actual,predicted)),
            "r_squared":float(r2_score(actual,predicted)) if len(actual)>1 else None}


def _rounded_value(value: float) -> int:
    if not isfinite(value):
        raise ValueError("Forecast model produced a non-finite value")
    non_negative = max(0.0, value)
    return int(round(non_negative))


def forecast_monthly_series(
    periods: list[str],
    values: list[float],
    *,
    prediction_type: str,
    horizon: int = 6,
) -> dict[str, Any]:
    """Evaluate two chronological models and recursively forecast future months."""
    if prediction_type not in {"Sales quantity", "Revenue"}:
        raise ValueError("prediction_type must be Sales quantity or Revenue")
    if not 1 <= horizon <= MAXIMUM_HORIZON_MONTHS:
        raise ValueError(f"horizon must be between 1 and {MAXIMUM_HORIZON_MONTHS}")
    if len(periods) != len(values):
        raise ValueError("periods and values must have the same number of entries")
    if len(periods) < MINIMUM_HISTORY_MONTHS:
        raise InsufficientHistoryError(
            f"At least {MINIMUM_HISTORY_MONTHS} chronological months are required; "
            f"received {len(periods)}."
        )
    expected_periods = [_shift_month(periods[0], index) for index in range(len(periods))]
    if periods != expected_periods:
        raise ValueError("Monthly periods must be sorted and contiguous")
    if any(not isfinite(value) or value < 0 for value in values):
        raise ValueError("Monthly sales values must be finite and non-negative")

    sample_indexes = list(range(LAG_MONTHS, len(values)))
    feature_rows = [
        _features(index, periods[index], values[:index]) for index in sample_indexes
    ]
    targets = [values[index] for index in sample_indexes]
    holdout_size = max(3, ceil(len(feature_rows) * 0.25))
    split = len(feature_rows) - holdout_size
    if split < 3:
        raise InsufficientHistoryError("Not enough training months for a chronological holdout.")

    model = make_pipeline(StandardScaler(), Ridge(alpha=1.0))
    model.fit(feature_rows[:split], targets[:split])
    ridge_holdout = [
        max(0.0, float(value))
        for value in model.predict(feature_rows[split:])
    ]
    holdout_values = targets[split:]
    holdout_periods = [periods[index] for index in sample_indexes[split:]]
    naive_holdout = [
        values[index - LAG_MONTHS]
        for index in sample_indexes[split:]
    ]

    ridge_metrics = _metrics(holdout_values, ridge_holdout)
    naive_metrics = _metrics(holdout_values, naive_holdout)
    ridge_holdout_rows = [
        {
            "target_period": period,
            "actual_value": actual,
            "predicted_value": predicted,
        }
        for period, actual, predicted in zip(
            holdout_periods, holdout_values, ridge_holdout
        )
    ]
    naive_holdout_rows = [
        {
            "target_period": period,
            "actual_value": actual,
            "predicted_value": predicted,
        }
        for period, actual, predicted in zip(
            holdout_periods, holdout_values, naive_holdout
        )
    ]
    # Refit using only information available at each historical forecast origin.
    horizon_scores = {name: [[] for _ in range(horizon)] for name in (SEASONAL_RIDGE_NAME, SEASONAL_NAIVE_NAME)}
    for origin in sample_indexes[split:]:
        cutoff = origin - LAG_MONTHS
        fitted = clone(model).fit(feature_rows[:cutoff], targets[:cutoff])
        for name in horizon_scores:
            history = list(values[:origin])
            for step in range(min(horizon,len(values)-origin)):
                idx = origin+step
                guess = history[-12] if name == SEASONAL_NAIVE_NAME else max(0.,float(fitted.predict([_features(idx,periods[idx],history)])[0]))
                history.append(float(_rounded_value(guess)))
                horizon_scores[name][step].append((values[idx],history[-1]))
    model.fit(feature_rows, targets)

    models = []
    for model_name, estimator, metrics, holdout_rows in (
        (SEASONAL_RIDGE_NAME, model, ridge_metrics, ridge_holdout_rows),
        (SEASONAL_NAIVE_NAME, None, naive_metrics, naive_holdout_rows),
    ):
        history = list(values)
        predictions = []
        for step in range(horizon):
            index = len(history)
            period = _shift_month(periods[-1], step + 1)
            if estimator is None:
                predicted = history[index - LAG_MONTHS]
            else:
                feature = _features(index, period, history)
                predicted = max(0.0, float(estimator.predict([feature])[0]))
            stored_value = _rounded_value(predicted)
            predictions.append(
                {"target_period": period, "predicted_value": stored_value,
                 "evaluation_count":len(horizon_scores[model_name][step]),
                 **_horizon_metrics(horizon_scores[model_name][step])}
            )
            history.append(float(stored_value))
        models.append(
            {
                "model_name": model_name,
                **metrics,
                "holdout": holdout_rows,
                "predictions": predictions,
            }
        )

    return {
        "prediction_type": prediction_type,
        "history_months": len(values),
        "holdout_months": holdout_periods,
        "models": models,
    }


def generate_forecasts(
    database_path: DatabasePath = DEFAULT_DATABASE_PATH,
    *,
    horizon: int = 6,
    source: str = "all",
) -> dict[str, Any]:
    """Train, evaluate, persist, and return source-labelled monthly forecasts."""
    if not 1 <= horizon <= MAXIMUM_HORIZON_MONTHS:
        raise ValueError(f"horizon must be between 1 and {MAXIMUM_HORIZON_MONTHS}")
    if source not in {"all", "synthetic", "manual", "public"}:
        raise ValueError("source must be all, synthetic, manual, or public")

    with get_connection(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        source_clause = "" if source == "all" else "AND data_source = ?"
        month_start = date.today().replace(day=1).isoformat()
        parameters = (month_start,) if source == "all" else (month_start,source)
        rows = connection.execute(
            f"""
            SELECT substr(sale_date, 1, 7) AS period,
                   SUM(quantity) AS units,
                   SUM(total_amount) AS revenue_inr,
                   MAX(sale_date) AS latest_sale_date
            FROM sales
            WHERE status = 'Completed' AND sale_date < ? {source_clause}
            GROUP BY substr(sale_date, 1, 7)
            ORDER BY period
            """,
            parameters,
        ).fetchall()
        if not rows:
            raise InsufficientHistoryError(
                f"No completed sales are available for source={source!r}."
            )

        source_query = (
            "SELECT DISTINCT data_source FROM sales WHERE status = 'Completed' AND sale_date < ?"
            if source == "all"
            else "SELECT DISTINCT data_source FROM sales "
            "WHERE status = 'Completed' AND sale_date < ? AND data_source = ?"
        )
        source_rows = connection.execute(source_query, parameters).fetchall()
        sources = sorted(row["data_source"] for row in source_rows)
        training_source = sources[0] if len(sources) == 1 else "mixed"
        training_cutoff = max(row["latest_sale_date"] for row in rows)

        forecasts = []
        for prediction_type, field in (
            ("Sales quantity", "units"),
            ("Revenue", "revenue_inr"),
        ):
            periods, values = _complete_months(
                {row["period"]: float(row[field]) for row in rows}
            )
            evaluation = forecast_monthly_series(
                periods,
                values,
                prediction_type=prediction_type,
                horizon=horizon,
            )
            for model in evaluation["models"]:
                connection.execute(
                    """
                    DELETE FROM predictions
                    WHERE prediction_type = ? AND car_id IS NULL
                      AND training_source = ? AND model_name = ?
                    """,
                    (prediction_type, training_source, model["model_name"]),
                )
                connection.executemany(
                    """
                    INSERT INTO predictions (
                        prediction_type, car_id, target_period, predicted_value,
                        model_name, mae, rmse, r_squared, training_cutoff,
                        training_source
                    )
                    VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        (
                            prediction_type,
                            item["target_period"],
                            item["predicted_value"],
                            model["model_name"],
                            item["mae"],
                            item["rmse"],
                            item["r_squared"],
                            training_cutoff,
                            training_source,
                        )
                        for item in model["predictions"]
                    ),
                )
            forecasts.append(evaluation)

    return {
        "training_source": training_source,
        "source_filter": source,
        "training_cutoff": training_cutoff,
        "horizon_months": horizon,
        "forecasts": forecasts,
        "evaluation_method": FORECAST_METHOD_NOTE,
        "limitation": FORECAST_LIMITATION,
    }
