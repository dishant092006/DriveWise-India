"""Import complete, range-checked listings from the public Indian used-car CSV."""
import csv
from pathlib import Path

from database.db import DEFAULT_DATABASE_PATH, DatabasePath, get_connection

DATASET = Path(__file__).resolve().parents[1] / "datasets" / "raw" / "used_car_data.csv"


def import_used_cars(database_path: DatabasePath = DEFAULT_DATABASE_PATH) -> int:
    with DATASET.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    inserted = 0
    with get_connection(database_path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS used_listing_imports(
            dataset TEXT PRIMARY KEY, imported INTEGER NOT NULL)""")
        if db.execute("SELECT 1 FROM used_listing_imports WHERE dataset='cardekho-6019' ").fetchone():
            return 0
        db.execute("BEGIN IMMEDIATE")
        for row in rows:
            try:
                name = row["Name"].strip()
                year = int(float(row["Year"]))
                kms = int(float(row["Kilometers_Driven"]))
                mileage = float(str(row["Mileage"]).split()[0])
                engine = int(float(str(row["Engine"]).split()[0]))
                power = float(str(row["Power"]).split()[0])
                seats = int(float(row["Seats"]))
                price_inr = round(float(row["Price"]) * 100000)
                fuel = row["Fuel_Type"].strip().title()
                if fuel.upper() == "CNG":
                    fuel = "CNG"
                elif fuel not in {"Petrol", "Diesel", "Electric", "Hybrid"}:
                    fuel = "Other"
                transmission = row["Transmission"].title()
            except (KeyError, TypeError, ValueError, IndexError):
                continue
            if not (name and 1990 <= year <= 2026 and 0 <= kms <= 800000 and
                    3 <= mileage <= 50 and 500 <= engine <= 7000 and
                    20 <= power <= 700 and 2 <= seats <= 10 and
                    20000 <= price_inr <= 50000000 and
                    fuel in {"Petrol", "Diesel", "CNG", "Electric", "Hybrid", "Other"} and
                    transmission in {"Manual", "Automatic"}):
                continue
            parts = name.split()
            brand = parts[0]
            model = " ".join(parts[1:3]) if len(parts) > 2 else parts[-1]
            db.execute("""INSERT INTO cars(brand,model,variant,manufacturing_year,fuel_type,
                transmission,engine_capacity_cc,max_power_ps,mileage_kmpl,seating_capacity,
                price,data_source) VALUES(?,?,?,?,?,?,?,?,?,?,?,'public')""",
                (brand,model,name,year,fuel,transmission,engine,round(power*1.01387,1),mileage,seats,price_inr))
            inserted += 1
        db.execute("INSERT INTO used_listing_imports VALUES('cardekho-6019',?)",(inserted,))
    return inserted
