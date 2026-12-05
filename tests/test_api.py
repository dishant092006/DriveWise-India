import tempfile
import unittest
from pathlib import Path

from app import create_app
from database.db import get_connection, initialize_database
from database.seed import seed_database


class AutoInsightApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "autoinsight-api.db"
        self.app = create_app(
            {
                "TESTING": True, "IMPORT_TEST_FIXTURES": True, "ADMIN_SETUP_TOKEN": "test-setup",
                "DATABASE": str(self.database_path),
            }
        )
        self.client = self.app.test_client()
        response = self.client.post("/api/account/setup", json={"name":"Test Admin","email":"admin@example.test",
            "password":"testing-only-123","token":"test-setup"})
        self.assertEqual(response.status_code, 200)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_startup_seeds_demo_records_once_and_keeps_stock_unrecorded(self) -> None:
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(
            health.json["records"],
            {"cars": 1167, "sales": 897, "feedback": 360},
        )
        self.assertFalse(seed_database(self.database_path, demo=True))

        inventory = self.client.get("/api/inventory?limit=1").json["items"][0]
        self.assertIsNone(inventory["quantity_available"])
        self.assertEqual(inventory["status"], "Not recorded")

        with get_connection(self.database_path) as connection:
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM dataset_imports"
                ).fetchone()[0],
                1,
            )
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM cars WHERE data_source = 'public'"
                ).fetchone()[0],
                1167,
            )
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM sales WHERE data_source = 'synthetic'"
                ).fetchone()[0],
                897,
            )

    def test_dashboard_and_catalogue_filters_use_database_records(self) -> None:
        dashboard = self.client.get("/api/dashboard")
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.json["catalogue"]["cars"], 1167)
        self.assertEqual(dashboard.json["sales"]["orders"], 884)
        self.assertEqual(
            dashboard.json["sales_by_source"][0]["data_source"], "synthetic"
        )

        page = self.client.get("/api/cars?fuel=Electric&limit=2")
        self.assertEqual(page.status_code, 200)
        self.assertLessEqual(len(page.json["items"]), 2)
        self.assertTrue(
            all(item["fuel_type"] == "Electric" for item in page.json["items"])
        )
        self.assertEqual(
            self.client.get("/api/cars?limit=0").json,
            {"error": "limit must be between 1 and 200."},
        )

    def test_sales_require_recorded_stock_and_cancel_restores_it_once(self) -> None:
        with get_connection(self.database_path) as connection:
            demo_sale_id = connection.execute(
                "SELECT id FROM sales WHERE data_source = 'synthetic' "
                "AND status = 'Completed' LIMIT 1"
            ).fetchone()["id"]
        demo_cancel = self.client.post(f"/api/sales/{demo_sale_id}/cancel")
        self.assertEqual(demo_cancel.status_code, 409)
        self.assertEqual(demo_cancel.json["error"], "Synthetic demo sales are read-only.")

        car = self.client.get("/api/cars?limit=1").json["items"][0]
        customer_id = 1
        sale_payload = {
            "car_id": car["id"],
            "customer_id": customer_id,
            "quantity": 1,
            "unit_price": car["price"],
            "sale_date": "2025-12-01",
            "payment_method": "UPI",
            "payment_status": "Paid",
        }
        response = self.client.post("/api/sales", json=sale_payload)
        self.assertEqual(response.status_code, 409)

        restock = self.client.post(
            f"/api/inventory/{car['id']}/adjustments",
            json={"quantity_change": 2, "reorder_level": 1},
        )
        self.assertEqual(restock.status_code, 200)
        sale = self.client.post("/api/sales", json=sale_payload)
        self.assertEqual(sale.status_code, 201)
        self.assertEqual(sale.json["data_source"], "manual")

        cancelled = self.client.post(f"/api/sales/{sale.json['id']}/cancel")
        self.assertEqual(cancelled.status_code, 200)
        duplicate_cancel = self.client.post(
            f"/api/sales/{sale.json['id']}/cancel"
        )
        self.assertEqual(duplicate_cancel.status_code, 409)

        inventory = self.client.get("/api/inventory?limit=200").json["items"]
        updated = next(item for item in inventory if item["car_id"] == car["id"])
        self.assertEqual(updated["quantity_available"], 2)
        self.assertEqual(updated["reorder_level"], 1)

        with get_connection(self.database_path) as connection:
            movements = connection.execute(
                "SELECT movement_type, quantity_change FROM stock_movements "
                "WHERE car_id = ? ORDER BY id",
                (car["id"],),
            ).fetchall()
        self.assertEqual(
            [(row["movement_type"], row["quantity_change"]) for row in movements],
            [("Restock", 2), ("Sale", -1), ("Sale cancellation", 1)],
        )

    def test_customer_and_feedback_creation_validate_and_mark_manual_records(self) -> None:
        customer = self.client.post(
            "/api/customers",
            json={"name": "  Asha Rao ", "city": "Pune", "phone": "9000000000"},
        )
        self.assertEqual(customer.status_code, 201)
        self.assertEqual(customer.json["name"], "Asha Rao")
        self.assertEqual(customer.json["data_source"], "manual")

        duplicate = self.client.post(
            "/api/customers",
            json={"name": "Another Customer", "phone": "9000000000"},
        )
        self.assertEqual(duplicate.status_code, 409)

        car = self.client.get("/api/cars?limit=1").json["items"][0]
        review = self.client.post(
            "/api/feedback",
            json={
                "car_id": car["id"],
                "customer_id": customer.json["id"],
                "rating": 5,
                "review_text": "Comfortable for city driving.",
                "review_date": "2025-12-02",
            },
        )
        self.assertEqual(review.status_code, 201)
        self.assertEqual(review.json["data_source"], "manual")
        invalid = self.client.post(
            "/api/feedback",
            json={"car_id": car["id"], "rating": 6, "review_date": "2025-12-02"},
        )
        self.assertEqual(invalid.status_code, 400)

    def test_car_creation_keeps_unknown_specs_and_inventory_explicit(self) -> None:
        response = self.client.post(
            "/api/cars",
            json={
                "brand": "Local",
                "model": "Demo",
                "variant": "Base",
                "fuel_type": "Electric",
                "transmission": "Automatic",
                "price": 1250000,
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["car"]["data_source"], "manual")
        self.assertIsNone(response.json["car"]["manufacturing_year"])
        self.assertEqual(response.json["inventory_status"], "Not recorded")

        invalid = self.client.post(
            "/api/cars",
            json={
                "brand": "Local",
                "model": "Invalid",
                "fuel_type": "Warp",
                "transmission": "Manual",
                "price": 100000,
            },
        )
        self.assertEqual(invalid.status_code, 400)

    def test_seed_does_not_mix_demo_rows_into_an_existing_database(self) -> None:
        path = Path(self.temp_dir.name) / "existing.db"
        initialize_database(path)
        with get_connection(path) as connection:
            connection.execute(
                """
                INSERT INTO cars (brand, model, fuel_type, transmission, price)
                VALUES ('Local', 'Car', 'Petrol', 'Manual', 100000)
                """
            )
        self.assertFalse(seed_database(path))
        with get_connection(path) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM cars").fetchone()[0], 1)
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM sales").fetchone()[0], 0
            )

    def test_dashboard_entrypoint_and_api_errors_are_json(self) -> None:
        landing = self.client.get("/", follow_redirects=True)
        self.assertEqual(landing.status_code, 200)
        self.assertEqual(landing.request.path, "/preview/index.html")
        self.assertIn(b"AutoInsight", landing.data)
        self.assertIn(b'src="/preview/app.js"', landing.data)
        self.assertIn(b'id="api-dialog"', landing.data)
        landing.close()
        app_script = self.client.get("/preview/app.js")
        self.assertEqual(app_script.status_code, 200)
        app_script.close()
        self.assertEqual(self.client.get("/preview/preview.js").status_code, 404)
        self.assertEqual(self.client.get("/api").status_code, 200)

        not_found = self.client.get("/api/cars/999999")
        self.assertEqual(not_found.status_code, 404)
        self.assertEqual(not_found.json, {"error": "Car not found."})

        invalid = self.client.post(
            "/api/sales",
            json={
                "car_id": 1,
                "customer_id": 1,
                "quantity": 1,
                "unit_price": 100000,
                "sale_date": "not-a-date",
                "payment_method": "Cash",
            },
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("ISO date", invalid.json["error"])

    def test_monthly_report_excludes_cancelled_transactions(self) -> None:
        report = self.client.get("/api/reports/monthly-sales?months=3")
        self.assertEqual(report.status_code, 200)
        self.assertLessEqual(len(report.json["items"]), 3)
        self.assertTrue(all(item["orders"] > 0 for item in report.json["items"]))
        self.assertIn("synthetic", report.json["source_note"])

        by_car = self.client.get("/api/reports/sales-by-car?limit=5")
        self.assertEqual(by_car.status_code, 200)
        self.assertLessEqual(len(by_car.json["items"]), 5)
        self.assertTrue(
            all(item["data_source"] == "synthetic" for item in by_car.json["items"])
        )

    def test_feedback_analysis_is_visible_and_repeatable(self) -> None:
        before = self.client.get("/api/feedback/analysis")
        self.assertEqual(before.status_code, 200)
        self.assertEqual(before.json["processed_reviews"], 0)

        first_run = self.client.post("/api/feedback/analyze", json={})
        self.assertEqual(first_run.status_code, 200)
        self.assertEqual(first_run.json["processed"], 360)
        self.assertIn("not a trained", first_run.json["limitation"])
        self.assertEqual(first_run.json["summary"]["processed_reviews"], 360)
        self.assertTrue(
            all(
                row["data_source"] == "synthetic"
                for row in first_run.json["summary"]["overall_by_source"]
            )
        )

        review = self.client.get("/api/feedback?limit=1").json["items"][0]
        self.assertIn(review["sentiment"], {"Positive", "Neutral", "Negative"})
        second_run = self.client.post("/api/feedback/analyze", json={})
        self.assertEqual(second_run.json["processed"], 0)
        forced_run = self.client.post(
            "/api/feedback/analyze", json={"force": True}
        )
        self.assertEqual(forced_run.json["processed"], 360)

    def test_forecast_is_chronological_source_labelled_and_idempotent(self) -> None:
        sales_before = self.client.get("/api/health").json["records"]["sales"]
        insufficient = self.client.post(
            "/api/predictions/forecast",
            json={"horizon": 3, "source": "manual"},
        )
        self.assertEqual(insufficient.status_code, 422)
        invalid_source = self.client.post(
            "/api/predictions/forecast",
            json={"horizon": 3, "source": "unknown"},
        )
        self.assertEqual(invalid_source.status_code, 400)

        response = self.client.post(
            "/api/predictions/forecast",
            json={"horizon": 3, "source": "synthetic"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["training_source"], "synthetic")
        self.assertEqual(response.json["training_cutoff"], "2025-12-31")
        self.assertIn("not representative", response.json["limitation"])
        self.assertEqual(len(response.json["forecasts"]), 2)
        for forecast in response.json["forecasts"]:
            self.assertEqual(forecast["history_months"], 36)
            self.assertEqual(forecast["holdout_months"][-1], "2025-12")
            for model in forecast["models"]:
                self.assertGreaterEqual(model["mae"], 0)
                self.assertGreaterEqual(model["rmse"], 0)
                self.assertEqual(len(model["holdout"]), 6)
                self.assertEqual(
                    [item["target_period"] for item in model["predictions"]],
                    ["2026-01", "2026-02", "2026-03"],
                )

        predictions = self.client.get(
            "/api/predictions?source=synthetic&limit=200"
        )
        self.assertEqual(predictions.status_code, 200)
        self.assertEqual(predictions.json["pagination"]["total"], 12)
        self.assertTrue(
            all(item["training_source"] == "synthetic" for item in predictions.json["items"])
        )
        self.assertTrue(all(item["mae"] >= 0 for item in predictions.json["items"]))

        rerun = self.client.post(
            "/api/predictions/forecast",
            json={"horizon": 3, "source": "synthetic"},
        )
        self.assertEqual(rerun.status_code, 200)
        after_rerun = self.client.get(
            "/api/predictions?source=synthetic&limit=200"
        )
        self.assertEqual(after_rerun.json["pagination"]["total"], 12)
        self.assertEqual(
            self.client.get("/api/health").json["records"]["sales"],
            sales_before,
        )


if __name__ == "__main__":
    unittest.main()
