import tempfile
import unittest
from pathlib import Path

from data_science.feedback_analysis import (
    analyze_feedback,
    analyze_review,
    feedback_analysis_summary,
)
from data_science.generate_demo_data import REVIEW_TEMPLATES
from database.db import get_connection, initialize_database


class ReviewSentimentTests(unittest.TestCase):
    def test_negation_and_contrast_are_scored_per_aspect(self) -> None:
        sentiment, attributes = analyze_review(
            "The engine is not smooth, but the cabin is comfortable."
        )
        self.assertEqual(sentiment, "Neutral")
        self.assertEqual(attributes["Engine"], "Negative")
        self.assertEqual(attributes["Comfort"], "Positive")

    def test_empty_and_unscored_text_is_neutral(self) -> None:
        self.assertEqual(analyze_review(""), ("Neutral", {}))
        self.assertEqual(analyze_review("A car for city travel."), ("Neutral", {}))

    def test_lexicon_handles_the_pinned_synthetic_review_templates(self) -> None:
        for expected, reviews in REVIEW_TEMPLATES.items():
            for review in reviews:
                with self.subTest(expected=expected, review=review):
                    actual, _ = analyze_review(review)
                    self.assertEqual(actual, expected)

    def test_database_processing_is_idempotent_and_preserves_original_reviews(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "feedback.db"
            initialize_database(path)
            with get_connection(path) as connection:
                connection.execute(
                    """
                    INSERT INTO cars (brand, model, fuel_type, transmission, price)
                    VALUES ('Local', 'Car', 'Petrol', 'Manual', 100000)
                    """
                )
                car_id = connection.execute(
                    "SELECT id FROM cars"
                ).fetchone()["id"]
                connection.execute(
                    "INSERT INTO customers (name) VALUES ('Synthetic Customer')"
                )
                customer_id = connection.execute(
                    "SELECT id FROM customers"
                ).fetchone()["id"]
                connection.execute(
                    """
                    INSERT INTO feedback (
                        car_id, customer_id, rating, review_text, review_date,
                        data_source
                    )
                    VALUES (?, ?, 4, ?, '2025-01-01', 'manual')
                    """,
                    (
                        car_id,
                        customer_id,
                        "The engine is not smooth, but the cabin is comfortable.",
                    ),
                )

            first = analyze_feedback(path)
            second = analyze_feedback(path)
            self.assertEqual(first["processed"], 1)
            self.assertEqual(second["processed"], 0)
            summary = feedback_analysis_summary(path)
            self.assertEqual(summary["processed_reviews"], 1)
            self.assertEqual(
                {(row["attribute"], row["sentiment"]) for row in summary["attributes_by_source"]},
                {("Comfort", "Positive"), ("Engine", "Negative")},
            )

            with get_connection(path) as connection:
                original = connection.execute(
                    "SELECT review_text FROM feedback"
                ).fetchone()["review_text"]
                analysis_rows = connection.execute(
                    "SELECT COUNT(*) FROM feedback_analysis"
                ).fetchone()[0]
            self.assertEqual(
                original,
                "The engine is not smooth, but the cabin is comfortable.",
            )
            self.assertEqual(analysis_rows, 3)


if __name__ == "__main__":
    unittest.main()
