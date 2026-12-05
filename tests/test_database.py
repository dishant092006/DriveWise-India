import sqlite3
import tempfile
import unittest
from pathlib import Path

from database.db import get_connection, initialize_database


class DatabaseInitializationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "autoinsight-test.db"
        initialize_database(self.database_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_initialization_is_repeatable_and_creates_required_tables(self) -> None:
        initialize_database(self.database_path)
        with get_connection(self.database_path) as connection:
            table_names = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            self.assertTrue(
                {
                    "cars",
                    "inventory",
                    "customers",
                    "sales",
                    "feedback",
                    "feedback_analysis",
                    "stock_movements",
                    "predictions",
                    "dataset_imports",
                }.issubset(table_names)
            )
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 4)
            prediction_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(predictions)")
            }
            self.assertIn("training_source", prediction_columns)

    def test_initialization_migrates_prediction_source_metadata(self) -> None:
        path = Path(self.temp_dir.name) / "legacy-v2.db"
        with get_connection(path) as connection:
            connection.execute(
                """
                CREATE TABLE predictions (
                    id INTEGER PRIMARY KEY,
                    prediction_type TEXT NOT NULL,
                    car_id INTEGER,
                    target_period TEXT,
                    predicted_value REAL,
                    model_name TEXT,
                    mae REAL,
                    rmse REAL,
                    r_squared REAL,
                    training_cutoff TEXT,
                    created_at TEXT
                )
                """
            )
            connection.execute(
                """
                INSERT INTO predictions (
                    id, prediction_type, target_period, predicted_value, model_name
                )
                VALUES (1, 'Revenue', '2025-01', 1000, 'Legacy model')
                """
            )
            connection.execute("PRAGMA user_version = 2")

        initialize_database(path)
        with get_connection(path) as connection:
            prediction = connection.execute(
                "SELECT training_source FROM predictions WHERE id = 1"
            ).fetchone()
            self.assertEqual(prediction["training_source"], "mixed")
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 4)

    def test_foreign_keys_are_enabled_for_each_connection(self) -> None:
        with get_connection(self.database_path) as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO inventory (car_id, quantity_available) VALUES (999, 4)"
                )

    def test_connection_rolls_back_when_work_raises(self) -> None:
        with self.assertRaises(RuntimeError):
            with get_connection(self.database_path) as connection:
                connection.execute(
                    """
                    INSERT INTO cars (brand, model, fuel_type, transmission, price)
                    VALUES ('Northstar', 'Aster', 'Petrol', 'Manual', 785000)
                    """
                )
                raise RuntimeError("force rollback")

        with get_connection(self.database_path) as connection:
            count = connection.execute("SELECT COUNT(*) FROM cars").fetchone()[0]
            self.assertEqual(count, 0)

    def test_schema_rejects_invalid_stock_sales_and_ratings(self) -> None:
        with get_connection(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO cars (brand, model, fuel_type, transmission, price)
                VALUES ('Northstar', 'Aster', 'Petrol', 'Manual', 785000)
                """
            )
            car_id = connection.execute("SELECT id FROM cars").fetchone()["id"]
            connection.execute(
                "INSERT INTO customers (name) VALUES ('Demo Customer')"
            )
            customer_id = connection.execute("SELECT id FROM customers").fetchone()["id"]

            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO inventory (car_id, quantity_available) VALUES (?, -1)",
                    (car_id,),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    INSERT INTO sales
                        (car_id, customer_id, quantity, unit_price, total_amount, sale_date, payment_method)
                    VALUES (?, ?, 0, 100, 100, '2025-01-01', 'Cash')
                    """,
                    (car_id, customer_id),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    INSERT INTO feedback (car_id, customer_id, rating, review_date)
                    VALUES (?, ?, 6, '2025-01-01')
                    """,
                    (car_id, customer_id),
                )

    def test_car_with_sales_history_cannot_be_deleted(self) -> None:
        with get_connection(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO cars (brand, model, fuel_type, transmission, price)
                VALUES ('Northstar', 'Aster', 'Petrol', 'Manual', 785000)
                """
            )
            car_id = connection.execute("SELECT id FROM cars").fetchone()["id"]
            connection.execute("INSERT INTO customers (name) VALUES ('Demo Customer')")
            customer_id = connection.execute("SELECT id FROM customers").fetchone()["id"]
            connection.execute(
                """
                INSERT INTO sales
                    (car_id, customer_id, quantity, unit_price, total_amount, sale_date, payment_method)
                VALUES (?, ?, 1, 785000, 785000, '2025-01-01', 'Cash')
                """,
                (car_id, customer_id),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("DELETE FROM cars WHERE id = ?", (car_id,))


if __name__ == "__main__":
    unittest.main()
