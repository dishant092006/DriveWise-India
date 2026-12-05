"""Validation and normalization for the public Indian car catalogue."""

import pandas as pd


SOURCE_COLUMNS = (
    "market",
    "currency",
    "priceStyle",
    "priceBasis",
    "brand",
    "model",
    "modelId",
    "bodyStyle",
    "seats",
    "trim",
    "trimId",
    "variantId",
    "variant",
    "engine",
    "engineId",
    "fuel",
    "transmission",
    "gearbox",
    "price",
)

FUEL_TYPES = {
    "petrol": "Petrol",
    "diesel": "Diesel",
    "electric": "Electric",
    "hybrid": "Hybrid",
    "plug-in-hybrid": "Hybrid",
    "cng": "CNG",
}


def clean_car_catalogue(source: pd.DataFrame) -> pd.DataFrame:
    """Validate source records and add normalized, rupee-denominated fields."""
    missing_columns = sorted(set(SOURCE_COLUMNS) - set(source.columns))
    if missing_columns:
        raise ValueError(f"Catalogue is missing required columns: {', '.join(missing_columns)}")

    cleaned = source.loc[:, SOURCE_COLUMNS].copy()
    string_columns = set(SOURCE_COLUMNS) - {"seats", "price"}
    for column in string_columns:
        cleaned[column] = cleaned[column].astype("string").str.strip()

    cleaned["seats"] = pd.to_numeric(cleaned["seats"], errors="coerce")
    cleaned["price"] = pd.to_numeric(cleaned["price"], errors="coerce")

    required_text = (
        "market",
        "currency",
        "priceStyle",
        "priceBasis",
        "brand",
        "model",
        "modelId",
        "trim",
        "trimId",
        "variantId",
        "variant",
        "engine",
        "engineId",
        "fuel",
        "transmission",
        "gearbox",
    )
    for column in required_text:
        if cleaned[column].isna().any() or cleaned[column].eq("").any():
            raise ValueError(f"Catalogue contains missing or blank values in {column}")

    if set(cleaned["market"].dropna()) != {"IN"}:
        raise ValueError("Catalogue contains records outside the expected Indian market (IN)")
    if set(cleaned["currency"].dropna()) != {"INR"}:
        raise ValueError("Catalogue prices must be denominated in INR")
    if set(cleaned["priceStyle"].dropna()) != {"lakh"}:
        raise ValueError("Catalogue price units must be INR lakh")
    if set(cleaned["priceBasis"].dropna()) != {"ex-showroom Delhi"}:
        raise ValueError("Catalogue price basis must be ex-showroom Delhi")
    if cleaned["price"].isna().any() or (cleaned["price"] <= 0).any():
        raise ValueError("Catalogue prices must be positive numeric values")
    if cleaned["seats"].isna().any() or (cleaned["seats"] <= 0).any():
        raise ValueError("Catalogue seating capacity must be positive")

    source_key = cleaned["modelId"] + ":" + cleaned["variantId"]
    if source_key.duplicated().any():
        raise ValueError("Catalogue has duplicate modelId/variantId pairs")
    if not cleaned["fuel"].str.lower().isin(FUEL_TYPES).all():
        raise ValueError("Catalogue contains an unsupported fuel category")
    if not cleaned["gearbox"].str.lower().isin({"manual", "automatic"}).all():
        raise ValueError("Catalogue contains an unsupported gearbox category")

    cleaned["source_key"] = source_key
    cleaned["fuel_type"] = cleaned["fuel"].str.lower().map(FUEL_TYPES)
    cleaned["transmission_type"] = cleaned["gearbox"].str.lower().map(
        {"manual": "Manual", "automatic": "Automatic"}
    )
    cleaned["price_inr"] = (cleaned["price"] * 100_000).round().astype("int64")
    cleaned["manufacturing_year"] = pd.Series(pd.NA, index=cleaned.index, dtype="Int64")
    cleaned["engine_capacity_cc"] = pd.Series(pd.NA, index=cleaned.index, dtype="Int64")
    cleaned["mileage_kmpl"] = pd.Series(pd.NA, index=cleaned.index, dtype="Float64")
    cleaned["max_power_ps"] = pd.Series(pd.NA, index=cleaned.index, dtype="Float64")
    cleaned["max_torque_nm"] = pd.Series(pd.NA, index=cleaned.index, dtype="Float64")
    cleaned["source_name"] = "VariantWise Open Dataset"
    cleaned["source_data_as_of"] = "2026-09-30"
    cleaned["data_source"] = "public"

    return cleaned
