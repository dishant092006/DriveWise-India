"""Generate reproducible synthetic Indian transaction and feedback records."""

from calendar import monthrange
from datetime import date
from pathlib import Path
import random

import pandas as pd

from data_science.data_loader import PROCESSED_CATALOGUE_PATH, prepare_car_catalogue


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_DIR = PROJECT_ROOT / "tests" / "fixtures"
INDIAN_CITIES = (
    "Ahmedabad",
    "Bengaluru",
    "Chennai",
    "Delhi",
    "Hyderabad",
    "Jaipur",
    "Kochi",
    "Kolkata",
    "Lucknow",
    "Mumbai",
    "Pune",
)

REVIEW_TEMPLATES = {
    "Positive": (
        "Mileage feels strong for everyday city travel and the cabin is comfortable.",
        "The engine response is smooth and the features feel good for the price.",
        "Comfort and reliability have both been positive in my experience.",
        "Fuel efficiency is impressive, with manageable maintenance so far.",
    ),
    "Neutral": (
        "The engine is adequate; mileage and comfort are about what I expected.",
        "The car is acceptable overall, though the price is worth comparing.",
        "Performance is fine, but maintenance costs are not clear yet.",
        "Comfort is reasonable; fuel efficiency could be better.",
    ),
    "Negative": (
        "Engine noise is high and fuel efficiency is disappointing.",
        "Maintenance feels expensive for the price of this car.",
        "The ride is uncomfortable and performance feels inconsistent.",
        "Reliability has been a concern, and the engine needs attention.",
    ),
}


def _months_from(start: date, count: int) -> list[tuple[int, int]]:
    months = []
    year, month = start.year, start.month
    for _ in range(count):
        months.append((year, month))
        month += 1
        if month == 13:
            year += 1
            month = 1
    return months


def generate_demo_datasets(
    catalogue: pd.DataFrame,
    *,
    seed: int = 42,
    start_month: date = date(2023, 1, 1),
    months: int = 36,
    orders_per_month: int = 24,
    feedback_count: int = 360,
    customer_count: int = 80,
) -> dict[str, pd.DataFrame]:
    """Build deterministic synthetic Indian records tied to catalogue variants."""
    if catalogue.empty:
        raise ValueError("Cannot generate demo records without catalogue variants")
    if months <= 0 or orders_per_month <= 0 or feedback_count < 0 or customer_count <= 0:
        raise ValueError("Demo record counts must be positive (feedback may be zero)")
    required = {"source_key", "price_inr"}
    if not required.issubset(catalogue.columns):
        raise ValueError("Catalogue must include normalized source_key and price_inr columns")

    rng = random.Random(seed)
    variants = catalogue.loc[:, ["source_key", "price_inr"]].to_dict("records")
    customer_keys = [f"SYN-CUST-{number:04d}" for number in range(1, customer_count + 1)]
    customers = [
        {
            "customer_key": key,
            "name": f"Synthetic Customer {number:04d}",
            "city": rng.choice(INDIAN_CITIES),
            "data_source": "synthetic",
        }
        for number, key in enumerate(customer_keys, start=1)
    ]

    sales = []
    month_list = _months_from(start_month, months)
    for year, month in month_list:
        seasonal_delta = 4 if month in {10, 11} else 1 if month in {3, 4, 8} else 0
        monthly_orders = max(1, orders_per_month + seasonal_delta + rng.randint(-3, 3))
        for _ in range(monthly_orders):
            variant = rng.choice(variants)
            quantity = 1 if rng.random() < 0.94 else 2
            year_age = max(0, month_list[-1][0] - year)
            price_factor = max(0.84, 1 - year_age * 0.025) * rng.uniform(0.97, 1.03)
            unit_price = max(1, round(int(variant["price_inr"]) * price_factor))
            discount = round(unit_price * quantity * rng.uniform(0, 0.035))
            sale_day = rng.randint(1, monthrange(year, month)[1])
            cancelled = rng.random() < 0.02
            sales.append(
                {
                    "transaction_key": f"SYN-SALE-{len(sales) + 1:06d}",
                    "source_car_key": variant["source_key"],
                    "customer_key": rng.choice(customer_keys),
                    "sale_date": date(year, month, sale_day).isoformat(),
                    "quantity": quantity,
                    "unit_price_inr": unit_price,
                    "discount_inr": discount,
                    "tax_inr": 0,
                    "total_amount_inr": max(0, quantity * unit_price - discount),
                    "payment_method": rng.choice(("Cash", "Card", "UPI", "Finance")),
                    "payment_status": rng.choices(
                        ("Paid", "Pending", "Partial"), weights=(78, 14, 8), k=1
                    )[0],
                    "status": "Cancelled" if cancelled else "Completed",
                    "data_source": "synthetic",
                }
            )

    feedback = []
    sentiments = ("Positive", "Neutral", "Negative")
    sentiment_weights = (0.62, 0.25, 0.13)
    rating_by_sentiment = {
        "Positive": (4, 5),
        "Neutral": (3,),
        "Negative": (1, 2),
    }
    for number in range(1, feedback_count + 1):
        variant = rng.choice(variants)
        sentiment = rng.choices(sentiments, weights=sentiment_weights, k=1)[0]
        year, month = rng.choice(month_list)
        review_day = rng.randint(1, monthrange(year, month)[1])
        feedback.append(
            {
                "feedback_key": f"SYN-FEEDBACK-{number:06d}",
                "source_car_key": variant["source_key"],
                "customer_key": rng.choice(customer_keys),
                "rating": rng.choice(rating_by_sentiment[sentiment]),
                "review_text": rng.choice(REVIEW_TEMPLATES[sentiment]),
                "review_date": date(year, month, review_day).isoformat(),
                "data_source": "synthetic",
            }
        )

    return {
        "customers": pd.DataFrame(customers),
        "sales": pd.DataFrame(sales),
        "feedback": pd.DataFrame(
            feedback,
            columns=(
                "feedback_key",
                "source_car_key",
                "customer_key",
                "rating",
                "review_text",
                "review_date",
                "data_source",
            ),
        ),
    }


def write_demo_datasets(
    output_dir: str | Path = SYNTHETIC_DIR,
    *,
    seed: int = 42,
) -> dict[str, pd.DataFrame]:
    """Prepare the public catalogue and write labelled synthetic datasets."""
    catalogue_path = PROCESSED_CATALOGUE_PATH
    if catalogue_path.exists():
        catalogue = pd.read_csv(catalogue_path)
    else:
        catalogue = prepare_car_catalogue()

    datasets = generate_demo_datasets(catalogue, seed=seed)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    for name, frame in datasets.items():
        frame.to_csv(destination / f"{name}.csv", index=False)
    return datasets


if __name__ == "__main__":
    generated = write_demo_datasets()
    print(
        "Generated synthetic datasets: "
        + ", ".join(f"{name}={len(frame)} rows" for name, frame in generated.items())
    )
