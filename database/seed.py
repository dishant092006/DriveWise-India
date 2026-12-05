"""Import the pinned catalogue and labelled synthetic records into SQLite."""

import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
import sqlite3

from database.db import DEFAULT_DATABASE_PATH, DatabasePath, get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASET_NAME = "autoinsight-demo-v1"
PUBLIC_CATALOGUE = PROJECT_ROOT / "datasets" / "processed" / "car_catalogue.csv"
RAW_CATALOGUE = PROJECT_ROOT / "datasets" / "raw" / "variantwise_catalogue.csv"
SYNTHETIC_DIR = PROJECT_ROOT / "tests" / "fixtures"
DATA_FILES = {
    "customers": SYNTHETIC_DIR / "customers.csv",
    "sales": SYNTHETIC_DIR / "sales.csv",
    "feedback": SYNTHETIC_DIR / "feedback.csv",
}

REQUIRED_COLUMNS = {
    "catalogue": {
        "source_key",
        "brand",
        "model",
        "variant",
        "manufacturing_year",
        "fuel_type",
        "transmission_type",
        "engine_capacity_cc",
        "max_power_ps",
        "max_torque_nm",
        "mileage_kmpl",
        "seats",
        "price_inr",
        "data_source",
    },
    "customers": {"customer_key", "name", "city", "data_source"},
    "sales": {
        "transaction_key",
        "source_car_key",
        "customer_key",
        "sale_date",
        "quantity",
        "unit_price_inr",
        "discount_inr",
        "tax_inr",
        "total_amount_inr",
        "payment_method",
        "payment_status",
        "status",
        "data_source",
    },
    "feedback": {
        "feedback_key",
        "source_car_key",
        "customer_key",
        "rating",
        "review_text",
        "review_date",
        "data_source",
    },
}


def _read_csv(path: Path, dataset_key: str) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        missing = REQUIRED_COLUMNS[dataset_key] - set(reader.fieldnames or ())
        if missing:
            raise ValueError(
                f"{path} is missing required columns: {', '.join(sorted(missing))}"
            )
        rows = list(reader)
    if not rows:
        raise ValueError(f"{path} contains no data rows")
    return rows


def _integer(value: str, field: str, *, optional: bool = False) -> int | None:
    if optional and value.strip() == "":
        return None
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"{field} must be a whole number") from error
    if not number.is_finite() or number != number.to_integral_value():
        raise ValueError(f"{field} must be a whole number")
    return int(number)


def _number(value: str, field: str, *, optional: bool = False) -> float | None:
    if optional and value.strip() == "":
        return None
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"{field} must be numeric") from error
    if not number.is_finite():
        raise ValueError(f"{field} must be finite")
    return float(number)


def _iso_date(value: str, field: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise ValueError(f"{field} must be an ISO date (YYYY-MM-DD)") from error


def _source_hash(paths: list[Path]) -> str:
    digest = sha256()
    for path in paths:
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _database_has_records(connection: sqlite3.Connection) -> bool:
    tables = ("cars", "customers", "sales", "feedback")
    return any(
        connection.execute(f"SELECT EXISTS (SELECT 1 FROM {table})").fetchone()[0]
        for table in tables
    )


def seed_database(database_path: DatabasePath = DEFAULT_DATABASE_PATH, *, demo: bool = False) -> bool:
    """Seed an empty database once; preserve any existing dealership records."""
    with get_connection(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if not demo:
            connection.execute("DELETE FROM predictions WHERE training_source IN ('synthetic','mixed')")
            connection.execute("DELETE FROM stock_movements WHERE reference_sale_id IN (SELECT id FROM sales WHERE data_source='synthetic')")
            connection.execute("DELETE FROM feedback WHERE data_source='synthetic'")
            connection.execute("DELETE FROM sales WHERE data_source='synthetic'")
            connection.execute("""DELETE FROM customers WHERE data_source='synthetic'
                AND id NOT IN (SELECT customer_id FROM sales)
                AND id NOT IN (SELECT customer_id FROM feedback WHERE customer_id IS NOT NULL)
                AND id NOT IN (SELECT customer_id FROM accounts)""")
        imported = connection.execute(
            "SELECT 1 FROM dataset_imports WHERE dataset_name = ?",
            (DATASET_NAME,),
        ).fetchone()
        if imported or _database_has_records(connection):
            return False

        catalogue = _read_csv(PUBLIC_CATALOGUE, "catalogue")
        customers = _read_csv(DATA_FILES["customers"], "customers") if demo else []
        sales = _read_csv(DATA_FILES["sales"], "sales") if demo else []
        feedback = _read_csv(DATA_FILES["feedback"], "feedback") if demo else []

        source_keys = [row["source_key"] for row in catalogue]
        customer_keys = [row["customer_key"] for row in customers]
        if len(set(source_keys)) != len(source_keys):
            raise ValueError("Processed catalogue contains duplicate source_key values")
        if len(set(customer_keys)) != len(customer_keys):
            raise ValueError("Synthetic customers contain duplicate customer_key values")
        if any(row["data_source"] != "public" for row in catalogue):
            raise ValueError("Catalogue rows must be labelled data_source=public")
        if any(row["data_source"] != "synthetic" for row in customers + sales + feedback):
            raise ValueError("Demo records must be labelled data_source=synthetic")

        car_ids: dict[str, int] = {}
        for row in catalogue:
            cursor = connection.execute(
                """
                INSERT INTO cars (
                    brand, model, variant, manufacturing_year, fuel_type,
                    transmission, engine_capacity_cc, max_power_ps,
                    max_torque_nm, mileage_kmpl, seating_capacity, price,
                    data_source
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'public')
                """,
                (
                    row["brand"],
                    row["model"],
                    row["variant"],
                    _integer(row["manufacturing_year"], "manufacturing_year", optional=True),
                    row["fuel_type"],
                    row["transmission_type"],
                    _integer(row["engine_capacity_cc"], "engine_capacity_cc", optional=True),
                    _number(row["max_power_ps"], "max_power_ps", optional=True),
                    _number(row["max_torque_nm"], "max_torque_nm", optional=True),
                    _number(row["mileage_kmpl"], "mileage_kmpl", optional=True),
                    _integer(row["seats"], "seats"),
                    _integer(row["price_inr"], "price_inr"),
                ),
            )
            car_ids[row["source_key"]] = int(cursor.lastrowid)

        customer_ids: dict[str, int] = {}
        for row in customers:
            cursor = connection.execute(
                """
                INSERT INTO customers (name, city, data_source)
                VALUES (?, ?, 'synthetic')
                """,
                (row["name"], row["city"]),
            )
            customer_ids[row["customer_key"]] = int(cursor.lastrowid)

        for row in sales:
            if row["source_car_key"] not in car_ids:
                raise ValueError(f"Sale references unknown car key {row['source_car_key']}")
            if row["customer_key"] not in customer_ids:
                raise ValueError(
                    f"Sale references unknown customer key {row['customer_key']}"
                )
            quantity = _integer(row["quantity"], "quantity")
            unit_price = _integer(row["unit_price_inr"], "unit_price_inr")
            discount = _integer(row["discount_inr"], "discount_inr")
            tax = _integer(row["tax_inr"], "tax_inr")
            total = _integer(row["total_amount_inr"], "total_amount_inr")
            if quantity is None or quantity <= 0:
                raise ValueError("Sale quantities must be positive")
            if unit_price is None or discount is None or tax is None or total is None:
                raise ValueError("Sale amounts must be whole INR values")
            if min(unit_price, discount, tax, total) < 0:
                raise ValueError("Sale amounts cannot be negative")
            if total != quantity * unit_price - discount + tax:
                raise ValueError(f"Sale total does not reconcile for {row['transaction_key']}")
            status = {"Completed": "Completed", "Cancelled": "Cancelled"}.get(
                row["status"]
            )
            if status is None:
                raise ValueError(f"Unsupported sale status {row['status']}")
            connection.execute(
                """
                INSERT INTO sales (
                    car_id, customer_id, quantity, unit_price, discount, tax,
                    total_amount, sale_date, payment_method, payment_status,
                    status, data_source
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'synthetic')
                """,
                (
                    car_ids[row["source_car_key"]],
                    customer_ids[row["customer_key"]],
                    quantity,
                    unit_price,
                    discount,
                    tax,
                    total,
                    _iso_date(row["sale_date"], "sale_date"),
                    row["payment_method"],
                    row["payment_status"],
                    status,
                ),
            )

        for row in feedback:
            if row["source_car_key"] not in car_ids:
                raise ValueError(
                    f"Feedback references unknown car key {row['source_car_key']}"
                )
            if row["customer_key"] not in customer_ids:
                raise ValueError(
                    f"Feedback references unknown customer key {row['customer_key']}"
                )
            rating = _integer(row["rating"], "rating")
            if rating is None or not 1 <= rating <= 5:
                raise ValueError("Feedback ratings must be between 1 and 5")
            connection.execute(
                """
                INSERT INTO feedback (
                    car_id, customer_id, rating, review_text, review_date,
                    data_source
                )
                VALUES (?, ?, ?, ?, ?, 'synthetic')
                """,
                (
                    car_ids[row["source_car_key"]],
                    customer_ids[row["customer_key"]],
                    rating,
                    row["review_text"],
                    _iso_date(row["review_date"], "review_date"),
                ),
            )

        data_paths = [RAW_CATALOGUE, PUBLIC_CATALOGUE, *(DATA_FILES.values() if demo else [])]
        connection.execute(
            """
            INSERT INTO dataset_imports (
                dataset_name, source_sha256, cars_imported, customers_imported,
                sales_imported, feedback_imported
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                DATASET_NAME if demo else "variantwise-catalogue-v1",
                _source_hash(data_paths),
                len(catalogue),
                len(customers),
                len(sales),
                len(feedback),
            ),
        )
        return True
