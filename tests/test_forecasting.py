import math
import unittest

from data_science.forecasting import (
    InsufficientHistoryError,
    forecast_monthly_series,
)


def monthly_periods(start: str, count: int) -> list[str]:
    year, month = map(int, start.split("-"))
    periods = []
    for _ in range(count):
        periods.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            year += 1
            month = 1
    return periods


class MonthlyForecastTests(unittest.TestCase):
    def test_forecast_uses_chronological_holdout_and_returns_future_months(self) -> None:
        periods = monthly_periods("2023-01", 36)
        values = [
            20 + index // 12 + (index % 12 in {3, 4, 9, 10}) * 4
            for index in range(36)
        ]
        result = forecast_monthly_series(
            periods,
            values,
            prediction_type="Sales quantity",
            horizon=6,
        )

        self.assertEqual(result["holdout_months"], periods[-6:])
        self.assertEqual(len(result["models"]), 2)
        for model in result["models"]:
            self.assertEqual(
                [item["target_period"] for item in model["predictions"]],
                monthly_periods("2026-01", 6),
            )
            self.assertTrue(all(item["predicted_value"] >= 0 for item in model["predictions"]))
            self.assertGreaterEqual(model["mae"], 0)
            self.assertGreaterEqual(model["rmse"], 0)
            self.assertTrue(math.isfinite(model["r_squared"]))

    def test_forecast_requires_sufficient_contiguous_history(self) -> None:
        short_periods = monthly_periods("2024-01", 23)
        with self.assertRaises(InsufficientHistoryError):
            forecast_monthly_series(
                short_periods,
                [10.0] * len(short_periods),
                prediction_type="Revenue",
            )

        noncontiguous = monthly_periods("2023-01", 24)
        noncontiguous[10] = "2024-01"
        with self.assertRaisesRegex(ValueError, "sorted and contiguous"):
            forecast_monthly_series(
                noncontiguous,
                [100.0] * 24,
                prediction_type="Revenue",
            )


if __name__ == "__main__":
    unittest.main()
