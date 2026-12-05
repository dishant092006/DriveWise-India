import unittest

import pandas as pd

from data_science.data_cleaning import clean_car_catalogue
from data_science.data_loader import RAW_CATALOGUE_PATH, load_car_catalogue
from data_science.generate_demo_data import generate_demo_datasets


class CatalogueCleaningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalogue = load_car_catalogue()

    def test_pinned_public_catalogue_is_normalized_without_inventing_missing_specs(self) -> None:
        self.assertEqual(len(self.catalogue), 1167)
        self.assertEqual(self.catalogue["brand"].nunique(), 17)
        self.assertEqual(self.catalogue["modelId"].nunique(), 130)
        self.assertTrue((self.catalogue["data_source"] == "public").all())
        self.assertEqual(int(self.catalogue.iloc[0]["price_inr"]), 1_799_000)
        self.assertTrue(self.catalogue["manufacturing_year"].isna().all())
        self.assertTrue(self.catalogue["mileage_kmpl"].isna().all())

    def test_duplicate_model_variant_pairs_are_rejected(self) -> None:
        source = pd.read_csv(RAW_CATALOGUE_PATH, comment="#")
        duplicate = pd.concat([source.iloc[:1], source.iloc[:1]], ignore_index=True)
        with self.assertRaisesRegex(ValueError, "duplicate modelId/variantId"):
            clean_car_catalogue(duplicate)


class SyntheticDatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalogue = load_car_catalogue()

    def test_synthetic_transaction_records_are_labelled_and_reproducible(self) -> None:
        options = {
            "seed": 19,
            "months": 3,
            "orders_per_month": 4,
            "feedback_count": 8,
            "customer_count": 5,
        }
        first = generate_demo_datasets(self.catalogue, **options)
        second = generate_demo_datasets(self.catalogue, **options)
        for name in first:
            pd.testing.assert_frame_equal(first[name], second[name])
            self.assertTrue((first[name]["data_source"] == "synthetic").all())
        self.assertEqual(len(first["customers"]), 5)
        self.assertGreaterEqual(len(first["sales"]), 3 * 4 - 9)
        self.assertEqual(len(first["feedback"]), 8)
        self.assertTrue(
            set(first["sales"]["source_car_key"]).issubset(set(self.catalogue["source_key"]))
        )
        self.assertTrue(first["customers"]["name"].str.startswith("Synthetic Customer").all())


if __name__ == "__main__":
    unittest.main()
