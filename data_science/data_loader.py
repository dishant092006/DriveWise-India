"""Load and prepare source datasets without altering the raw originals."""

from pathlib import Path

import pandas as pd

from data_science.data_cleaning import clean_car_catalogue


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_CATALOGUE_PATH = PROJECT_ROOT / "datasets" / "raw" / "variantwise_catalogue.csv"
PROCESSED_CATALOGUE_PATH = PROJECT_ROOT / "datasets" / "processed" / "car_catalogue.csv"


def load_car_catalogue(source_path: str | Path = RAW_CATALOGUE_PATH) -> pd.DataFrame:
    """Read the pinned source CSV and return its validated processed form."""
    raw = pd.read_csv(source_path, comment="#")
    return clean_car_catalogue(raw)


def prepare_car_catalogue(
    source_path: str | Path = RAW_CATALOGUE_PATH,
    output_path: str | Path = PROCESSED_CATALOGUE_PATH,
) -> pd.DataFrame:
    """Write a normalized catalogue while preserving the original source file."""
    catalogue = load_car_catalogue(source_path)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    catalogue.to_csv(output, index=False)
    return catalogue


if __name__ == "__main__":
    prepared = prepare_car_catalogue()
    print(
        f"Prepared {len(prepared)} catalogue variants across "
        f"{prepared['brand'].nunique()} brands and {prepared['modelId'].nunique()} models."
    )
