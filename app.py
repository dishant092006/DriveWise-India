"""Flask application and JSON API for DriveWise India."""

from datetime import date
from math import isfinite
import csv
from io import BytesIO, StringIO
import os
import sqlite3
import tempfile
from typing import Any

from flask import Flask, Response, g, jsonify, redirect, request, send_from_directory
import json
from pathlib import Path
from PIL import Image, ImageOps, UnidentifiedImageError
from accounts import register_accounts
from data_science.catalogue_price import catalogue, estimate, trained
from werkzeug.exceptions import HTTPException

from database.db import DEFAULT_DATABASE_PATH, get_connection, initialize_database
from database.seed import seed_database
from data_science.feedback_analysis import (
    SENTIMENT_LIMITATION,
    SENTIMENT_METHOD,
    analyze_feedback,
    feedback_analysis_summary,
)
from data_science.forecasting import (
    MAXIMUM_HORIZON_MONTHS,
    InsufficientHistoryError,
    generate_forecasts,
)


MAX_SQLITE_INTEGER = (1 << 63) - 1


class ApiError(Exception):
    """An expected request or domain error returned as a JSON response."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _payload() -> dict[str, Any]:
    if not request.is_json:
        raise ApiError("Request body must use application/json.")
    payload = request.get_json()
    if not isinstance(payload, dict):
        raise ApiError("JSON request body must be an object.")
    return payload


def _text(payload: dict[str, Any], field: str, *, required: bool = True) -> str | None:
    value = payload.get(field)
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise ApiError(f"{field} must be a string.")
    value = value.strip()
    if required and not value:
        raise ApiError(f"{field} is required.")
    return value or None


def _integer(payload: dict[str, Any], field: str, *, minimum: int | None = None) -> int:
    value = payload.get(field)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ApiError(f"{field} must be an integer.")
    if not -(1 << 63) <= value <= MAX_SQLITE_INTEGER:
        raise ApiError(f"{field} is outside the supported integer range.")
    if minimum is not None and value < minimum:
        raise ApiError(f"{field} must be at least {minimum}.")
    return value


def _optional_positive_integer(
    payload: dict[str, Any], field: str, *, maximum: int | None = None
) -> int | None:
    value = payload.get(field)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ApiError(f"{field} must be an integer.")
    if value <= 0 or value > (maximum or MAX_SQLITE_INTEGER):
        raise ApiError(f"{field} is outside its supported positive range.")
    return value


def _amount(payload: dict[str, Any], field: str, default: int | None = None) -> float:
    value = payload.get(field, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ApiError(f"{field} must be a non-negative number.")
    if not isfinite(value) or value < 0:
        raise ApiError(f"{field} must be a finite, non-negative number.")
    return float(value)


def _date(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ApiError(f"{field} must be an ISO date (YYYY-MM-DD).")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise ApiError(f"{field} must be an ISO date (YYYY-MM-DD).") from error
    if parsed.isoformat() != value:
        raise ApiError(f"{field} must be an ISO date (YYYY-MM-DD).")
    return parsed.isoformat()


def _pagination() -> tuple[int, int]:
    try:
        limit = int(request.args.get("limit", "50"))
        offset = int(request.args.get("offset", "0"))
    except ValueError as error:
        raise ApiError("limit and offset must be integers.") from error
    if not 1 <= limit <= 200:
        raise ApiError("limit must be between 1 and 200.")
    if not 0 <= offset <= MAX_SQLITE_INTEGER:
        raise ApiError("offset is outside the supported range.")
    return limit, offset


def _paged_result(
    items: list[dict[str, Any]], total: int, limit: int, offset: int
) -> dict[str, Any]:
    return {
        "items": items,
        "pagination": {
            "limit": limit,
            "offset": offset,
            "total": total,
            "has_more": offset + len(items) < total,
        },
    }


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create the Flask app, initialize its database, and seed an empty one."""
    app = Flask(__name__, static_folder="preview", static_url_path="/preview")
    app.config.from_mapping(
        DATABASE=os.environ.get("AUTOINSIGHT_DATABASE", str(DEFAULT_DATABASE_PATH)),
        ADMIN_SETUP_TOKEN=os.environ.get("ADMIN_SETUP_TOKEN"),
    )
    if test_config:
        app.config.update(test_config)

    initialize_database(app.config["DATABASE"])
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
    app.config["DEMO_DATA_IMPORTED"] = seed_database(app.config["DATABASE"], demo=app.config.get("IMPORT_TEST_FIXTURES", False))
    if not app.config.get("TESTING") and (
        app.config.get("IMPORT_USED_LISTINGS")
        or str(app.config["DATABASE"]) == str(DEFAULT_DATABASE_PATH)
    ):
        from database.used_cars import import_used_cars
        app.config["USED_LISTINGS_IMPORTED"] = import_used_cars(app.config["DATABASE"])
    register_accounts(app)
    _, model_metrics = trained()
    photo_index = Path(app.static_folder) / "photos" / "credits.json"
    photos = json.loads(photo_index.read_text(encoding="utf-8")) if photo_index.exists() else {}

    family_ids = {(r["brand"].casefold(), r["model"].casefold()):r["modelId"] for r in catalogue().values()}

    def enrich(car):
        source = catalogue().get((car["brand"],car["model"],car["variant"]))
        if source:
            car.update(body_style=source["bodyStyle"],engine=source["engine"],gearbox=source["transmission"],trim=source["trim"])
        if not car.get("image_url"):
            family = family_ids.get((car["brand"].casefold(),car["model"].casefold()))
            photo = photos.get(family)
            if photo:
                car.update(image_url=photo["src"], photo_source=photo["source"], photo_model=photo["model"])
        return car

    @app.get("/admin")
    def admin_portal():
        return app.send_static_file("index.html")

    @app.get("/api/catalogue-summary")
    def catalogue_summary():
        with get_connection(app.config["DATABASE"]) as db:
            fuels = db.execute("SELECT fuel_type, COUNT(*) AS variants FROM cars WHERE data_source='public' AND manufacturing_year IS NULL GROUP BY fuel_type ORDER BY variants DESC").fetchall()
            prices = db.execute("SELECT MIN(price) AS minimum, MAX(price) AS maximum, COUNT(DISTINCT brand) AS brands, COUNT(*) AS variants FROM cars WHERE data_source='public' AND manufacturing_year IS NULL").fetchone()
            featured = db.execute("""SELECT c.* FROM cars c JOIN (
                SELECT MIN(id) AS id FROM cars GROUP BY brand
            ) b ON b.id=c.id ORDER BY c.brand""").fetchall()
        return jsonify(featured=[enrich(dict(row)) for row in featured],fuels=[dict(row) for row in fuels], prices=dict(prices), model=model_metrics)

    @app.get("/api/cars/<int:car_id>/photo")
    def photo(car_id):
        with get_connection(app.config["DATABASE"]) as db:
            row = db.execute("SELECT jpeg FROM car_media WHERE car_id=?", (car_id,)).fetchone()
        if not row:
            raise ApiError("Photo unavailable.",404)
        return Response(row[0], mimetype="image/jpeg")

    @app.post("/api/cars/<int:car_id>/listing")
    def update_listing(car_id):
        raw_price = request.form.get("price")
        new_price = None
        if raw_price:
            try:
                new_price = _amount({"price":float(raw_price)},"price")
            except ValueError:
                raise ApiError("Enter a valid INR price.")
        image = request.files.get("photo")
        jpeg = None
        if image:
            try:
                with Image.open(image.stream, formats=["JPEG","PNG","WEBP"]) as src:
                    if src.width * src.height > 20000000:
                        raise ApiError("Choose an image below 20 megapixels.")
                    src.thumbnail((1400,1000))
                    buf = BytesIO()
                    ImageOps.exif_transpose(src).convert("RGB").save(buf,"JPEG",quality=86)
                    jpeg = buf.getvalue()
            except (UnidentifiedImageError,Image.DecompressionBombError,OSError,ValueError):
                raise ApiError("Choose a readable JPEG, PNG or WebP photo.")
        if new_price is None and not jpeg:
            raise ApiError("Enter a price or choose a photo.")
        with get_connection(app.config["DATABASE"]) as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM cars WHERE id=?",(car_id,)).fetchone():
                raise ApiError("Car not found.",404)
            if jpeg:
                db.execute("INSERT OR REPLACE INTO car_media VALUES(?,?)",(car_id,jpeg))
                db.execute("UPDATE cars SET image_url=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(f"/api/cars/{car_id}/photo",car_id))
            if new_price is not None:
                db.execute("UPDATE cars SET price=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(new_price,car_id))
                db.execute("UPDATE car_estimates SET auto_priced=0 WHERE car_id=?",(car_id,))
        return jsonify(ok=True)


    @app.errorhandler(ApiError)
    def handle_api_error(error: ApiError):
        return jsonify({"error": error.message}), error.status_code

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        return jsonify({"error": error.description}), error.code or 500

    @app.get("/")
    def index():
        return redirect("/preview/index.html")

    @app.get("/project")
    @app.get("/landing")
    def project_landing():
        return send_from_directory(str(Path(__file__).resolve().parent / "landing"), "index.html")

    @app.get("/project-assets/<path:filename>")
    def project_asset(filename):
        return send_from_directory(str(Path(__file__).resolve().parent / "landing"), filename)

    @app.get("/api")
    def api_index():
        return jsonify(
            {
                "name": "DriveWise India API",
                "endpoints": [
                    "GET /api/health",
                    "GET /api/dashboard",
                    "GET /api/cars",
                    "POST /api/cars",
                    "GET /api/cars/<id>",
                    "GET /api/inventory",
                    "POST /api/inventory/<car_id>/adjustments",
                    "GET /api/bookings",
                    "POST /api/bookings",
                    "POST /api/bookings/<id>/confirm",
                    "POST /api/bookings/<id>/reject",
                    "POST /api/bookings/<id>/payment",
                    "GET /api/sales",
                    "POST /api/sales",
                    "POST /api/sales/<id>/cancel",
                    "POST /api/sales/<id>/payment",
                    "GET /api/customers",
                    "POST /api/customers",
                    "GET /api/feedback",
                    "POST /api/feedback",
                    "GET /api/feedback/analysis",
                    "POST /api/feedback/analyze",
                    "GET /api/predictions",
                    "POST /api/predictions/forecast",
                    "GET /api/reports/monthly-sales",
                    "GET /api/reports/sales-by-car",
                    "GET /api/admin/accounts",
                    "POST /api/admin/accounts",
                    "POST /api/admin/accounts/<id>/status",
                    "POST /api/admin/accounts/<id>/reset-password",
                    "GET /api/admin/audit",
                    "GET /api/admin/cars/export.csv",
                    "POST /api/admin/cars/import.csv",
                    "GET /api/admin/backup",
                    "POST /api/account/password",
                ],
            }
        )

    @app.get("/api/health")
    def health():
        with get_connection(app.config["DATABASE"]) as connection:
            row = connection.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM cars) AS cars,
                    (SELECT COUNT(*) FROM sales) AS sales,
                    (SELECT COUNT(*) FROM feedback) AS feedback
                """
            ).fetchone()
        return jsonify({"status": "ok", "records": dict(row)})

    @app.get("/api/dashboard")
    def dashboard():
        with get_connection(app.config["DATABASE"]) as connection:
            sales = connection.execute(
                """
                SELECT COUNT(*) AS orders,
                       COALESCE(SUM(quantity), 0) AS units,
                       COALESCE(SUM(total_amount), 0) AS revenue_inr
                FROM sales
                WHERE status = 'Completed'
                """
            ).fetchone()
            catalogue = connection.execute(
                "SELECT COUNT(*) AS cars FROM cars"
            ).fetchone()
            inventory = connection.execute(
                """
                SELECT COUNT(i.car_id) AS recorded_cars,
                       COUNT(c.id) - COUNT(i.car_id) AS unrecorded_cars,
                       COALESCE(SUM(i.quantity_available), 0) AS available_units,
                       COALESCE(SUM(
                           CASE WHEN i.quantity_available > 0
                                 AND i.quantity_available <= i.reorder_level
                                THEN 1 ELSE 0 END
                       ), 0) AS low_stock_cars
                FROM cars c
                LEFT JOIN inventory i ON i.car_id = c.id
                """
            ).fetchone()
            feedback = connection.execute(
                """
                SELECT COUNT(*) AS reviews, AVG(rating) AS average_rating
                FROM feedback
                """
            ).fetchone()
            sentiment = connection.execute(
                """
                SELECT f.data_source, a.sentiment, COUNT(*) AS reviews
                FROM feedback_analysis a
                JOIN feedback f ON f.id = a.feedback_id
                WHERE a.attribute IS NULL
                GROUP BY f.data_source, a.sentiment
                ORDER BY f.data_source, a.sentiment
                """
            ).fetchall()
            customers = connection.execute("SELECT COUNT(*) AS customers FROM customers").fetchone()
            sources = connection.execute(
                """
                SELECT data_source, COUNT(*) AS orders,
                       COALESCE(SUM(quantity), 0) AS units,
                       COALESCE(SUM(total_amount), 0) AS revenue_inr
                FROM sales
                WHERE status = 'Completed'
                GROUP BY data_source
                ORDER BY data_source
                """
            ).fetchall()
        return jsonify(
            {
                "sales": dict(sales),
                "catalogue": dict(catalogue),
                "customers": dict(customers),
                "inventory": dict(inventory),
                "feedback": {
                    "reviews": feedback["reviews"],
                    "average_rating": (
                        round(feedback["average_rating"], 2)
                        if feedback["average_rating"] is not None
                        else None
                    ),
                    "sentiment_by_source": [dict(row) for row in sentiment],
                },
                "sales_by_source": [dict(row) for row in sources],
            }
        )

    @app.get("/api/cars")
    def list_cars():
        limit, offset = _pagination()
        query = request.args.get("q", "").strip()
        if len(query) > 100:
            raise ApiError("q cannot exceed 100 characters.")
        fuel = request.args.get("fuel", "").strip()
        if fuel and fuel not in {"Petrol", "Diesel", "Hybrid", "Electric", "CNG", "Other"}:
            raise ApiError("fuel is not a supported category.")
        where = []
        parameters: list[Any] = []
        if query:
            where.append(
                "(c.brand || ' ' || c.model || ' ' || c.variant) LIKE ? COLLATE NOCASE"
            )
            parameters.append(f"%{query}%")
        if fuel:
            where.append("c.fuel_type = ?")
            parameters.append(fuel)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        with get_connection(app.config["DATABASE"]) as connection:
            total = connection.execute(
                f"SELECT COUNT(*) FROM cars c {clause}", parameters
            ).fetchone()[0]
            rows = connection.execute(
                f"""
                SELECT c.id, c.brand, c.model, c.variant, c.manufacturing_year,
                       c.fuel_type, c.transmission, c.engine_capacity_cc,
                       c.max_power_ps, c.max_torque_nm, c.mileage_kmpl,
                       c.seating_capacity, c.price, c.image_url, c.data_source, e.auto_priced,
                       i.quantity_available, i.reorder_level
                FROM cars c
                LEFT JOIN inventory i ON i.car_id = c.id
                LEFT JOIN car_estimates e ON e.car_id=c.id
                {clause}
                ORDER BY c.brand, c.model, c.variant, c.id
                LIMIT ? OFFSET ?
                """,
                [*parameters, limit, offset],
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["inventory_status"] = (
                "Not recorded"
                if item["quantity_available"] is None
                else (
                    "Out of stock"
                    if item["quantity_available"] == 0
                    else (
                        "Low stock"
                        if item["quantity_available"] <= item["reorder_level"]
                        else "In stock"
                    )
                )
            )
            items.append(enrich(item))
        return jsonify(_paged_result(items, total, limit, offset))

    @app.post("/api/cars")
    def create_car():
        payload = _payload()
        brand = _text(payload, "brand")
        model = _text(payload, "model")
        variant = _text(payload, "variant", required=False) or ""
        fuel_type = _text(payload, "fuel_type")
        transmission = _text(payload, "transmission")
        if fuel_type not in {"Petrol", "Diesel", "Hybrid", "Electric", "CNG", "Other"}:
            raise ApiError("fuel_type is not a supported category.")
        if transmission not in {"Manual", "Automatic", "Other"}:
            raise ApiError("transmission is not a supported category.")
        manufacturing_year = payload.get("manufacturing_year")
        if manufacturing_year is not None and (
            isinstance(manufacturing_year, bool)
            or not isinstance(manufacturing_year, int)
            or not 1886 <= manufacturing_year <= 2200
        ):
            raise ApiError("manufacturing_year must be between 1886 and 2200.")
        engine_capacity_cc = _optional_positive_integer(
            payload, "engine_capacity_cc"
        )
        seating_capacity = _optional_positive_integer(
            payload, "seating_capacity"
        )

        optional_specs: dict[str, float | None] = {}
        for field in ("max_power_ps", "max_torque_nm", "mileage_kmpl"):
            value = payload.get(field)
            if value is None:
                optional_specs[field] = None
            else:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ApiError(f"{field} must be a positive number.")
                if not isfinite(value) or value <= 0:
                    raise ApiError(f"{field} must be a positive finite number.")
                optional_specs[field] = float(value)

        estimated_price = estimate(brand,model,variant,fuel_type,transmission,seating_capacity)
        auto_priced = payload.get("price") is None
        price = estimated_price if auto_priced else _amount(payload,"price")
        image_url = _text(payload, "image_url", required=False)
        if image_url is not None and len(image_url) > 2048:
            raise ApiError("image_url cannot exceed 2048 characters.")
        with get_connection(app.config["DATABASE"]) as connection:
            cursor = connection.execute(
                """
                INSERT INTO cars (
                    brand, model, variant, manufacturing_year, fuel_type,
                    transmission, engine_capacity_cc, max_power_ps,
                    max_torque_nm, mileage_kmpl, seating_capacity, price,
                    image_url, data_source
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual')
                """,
                (
                    brand,
                    model,
                    variant,
                    manufacturing_year,
                    fuel_type,
                    transmission,
                    engine_capacity_cc,
                    optional_specs["max_power_ps"],
                    optional_specs["max_torque_nm"],
                    optional_specs["mileage_kmpl"],
                    seating_capacity,
                    price,
                    image_url,
                ),
            )
            car_id = int(cursor.lastrowid)
            connection.execute("INSERT INTO car_estimates VALUES(?,?,?)",(car_id,estimated_price,int(auto_priced)))
            car = connection.execute(
                """
                SELECT id, brand, model, variant, manufacturing_year, fuel_type,
                       transmission, engine_capacity_cc, max_power_ps,
                       max_torque_nm, mileage_kmpl, seating_capacity, price,
                       image_url, data_source
                FROM cars WHERE id = ?
                """,
                (car_id,),
            ).fetchone()
        return jsonify({"car": {**dict(car), "estimate_inr":estimated_price,"auto_priced":auto_priced}, "inventory_status": "Not recorded"}), 201

    @app.get("/api/admin/cars/export.csv")
    def export_cars_csv():
        columns = ("brand", "model", "variant", "manufacturing_year", "fuel_type", "transmission",
                   "engine_capacity_cc", "max_power_ps", "mileage_kmpl", "seating_capacity", "price", "image_url")
        with get_connection(app.config["DATABASE"]) as db:
            rows = db.execute(f"SELECT {','.join(columns)} FROM cars ORDER BY brand,model,variant,manufacturing_year").fetchall()
        output = StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(columns)
        for row in rows:
            writer.writerow(["" if row[column] is None else row[column] for column in columns])
        response = Response(output.getvalue().encode("utf-8-sig"), mimetype="text/csv; charset=utf-8")
        response.headers["Content-Disposition"] = 'attachment; filename="drivewise-cars.csv"'
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/admin/cars/import.csv")
    def import_cars_csv():
        upload = request.files.get("file")
        if upload is None or not upload.filename or Path(upload.filename).suffix.casefold() != ".csv":
            raise ApiError("Choose a .csv file to import.")
        if request.content_length and request.content_length > 5 * 1024 * 1024:
            raise ApiError("CSV upload must be smaller than 5 MB.")
        try:
            text = upload.read(5 * 1024 * 1024 + 1).decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ApiError("CSV must use UTF-8 encoding.") from error
        if len(text.encode("utf-8")) > 5 * 1024 * 1024:
            raise ApiError("CSV upload must be smaller than 5 MB.")
        try:
            reader = csv.DictReader(StringIO(text, newline=""))
            required = {"brand", "model", "fuel_type", "transmission"}
            if not reader.fieldnames or not required.issubset({name.strip() for name in reader.fieldnames if name}):
                raise ApiError("CSV needs these columns: brand, model, fuel_type, transmission. Download the template first.")
            inserted = duplicates = read_rows = 0
            errors = []
            with get_connection(app.config["DATABASE"]) as db:
                for line_number, raw in enumerate(reader, start=2):
                    if not any(value and value.strip() for value in raw.values() if isinstance(value, str)):
                        continue
                    read_rows += 1
                    if read_rows > 5000:
                        errors.append("Import stopped at the 5,000 row limit.")
                        break
                    db.execute("SAVEPOINT import_car_row")
                    try:
                        row = {str(key).strip(): value for key, value in raw.items() if key}
                        payload = {key: (row.get(key) or "").strip() for key in (
                            "brand", "model", "variant", "manufacturing_year", "fuel_type", "transmission",
                            "engine_capacity_cc", "max_power_ps", "mileage_kmpl", "seating_capacity", "price", "image_url"
                        )}
                        brand = _text(payload, "brand")
                        model = _text(payload, "model")
                        variant = _text(payload, "variant", required=False) or ""
                        fuel_type = _text(payload, "fuel_type")
                        transmission = _text(payload, "transmission")
                        if fuel_type not in {"Petrol", "Diesel", "Hybrid", "Electric", "CNG", "Other"}:
                            raise ApiError("fuel_type must be Petrol, Diesel, Hybrid, Electric, CNG or Other.")
                        if transmission not in {"Manual", "Automatic", "Other"}:
                            raise ApiError("transmission must be Manual, Automatic or Other.")

                        def optional_integer(name, minimum=1, maximum=MAX_SQLITE_INTEGER):
                            value = payload[name]
                            if not value:
                                return None
                            try:
                                parsed = int(value)
                            except ValueError as error:
                                raise ApiError(f"{name} must be a whole number.") from error
                            if not minimum <= parsed <= maximum:
                                raise ApiError(f"{name} is outside the supported range.")
                            return parsed

                        manufacturing_year = optional_integer("manufacturing_year", 1886, 2200)
                        engine_capacity_cc = optional_integer("engine_capacity_cc")
                        seating_capacity = optional_integer("seating_capacity")

                        def optional_positive_float(name):
                            value = payload[name]
                            if not value:
                                return None
                            try:
                                parsed = float(value)
                            except ValueError as error:
                                raise ApiError(f"{name} must be numeric.") from error
                            if not isfinite(parsed) or parsed <= 0:
                                raise ApiError(f"{name} must be a positive finite number.")
                            return parsed

                        max_power_ps = optional_positive_float("max_power_ps")
                        mileage_kmpl = optional_positive_float("mileage_kmpl")
                        price_value = optional_positive_float("price")
                        image_url = _text(payload, "image_url", required=False)
                        if image_url and len(image_url) > 2048:
                            raise ApiError("image_url cannot exceed 2048 characters.")
                        duplicate = db.execute(
                            """SELECT 1 FROM cars WHERE brand=? COLLATE NOCASE AND model=? COLLATE NOCASE
                               AND COALESCE(variant,'')=? COLLATE NOCASE
                               AND ((manufacturing_year IS NULL AND ? IS NULL) OR manufacturing_year=?) LIMIT 1""",
                            (brand, model, variant, manufacturing_year, manufacturing_year),
                        ).fetchone()
                        if duplicate:
                            duplicates += 1
                            db.execute("RELEASE import_car_row")
                            continue
                        estimated_price = estimate(brand, model, variant, fuel_type, transmission, seating_capacity)
                        auto_priced = price_value is None
                        price = estimated_price if auto_priced else price_value
                        car_id = db.execute(
                            """INSERT INTO cars(brand,model,variant,manufacturing_year,fuel_type,transmission,
                               engine_capacity_cc,max_power_ps,mileage_kmpl,seating_capacity,price,image_url,data_source)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'manual')""",
                            (brand,model,variant,manufacturing_year,fuel_type,transmission,engine_capacity_cc,
                             max_power_ps,mileage_kmpl,seating_capacity,price,image_url),
                        ).lastrowid
                        db.execute("INSERT INTO car_estimates VALUES(?,?,?)", (car_id, estimated_price, int(auto_priced)))
                        inserted += 1
                        db.execute("RELEASE import_car_row")
                    except (ApiError, ValueError, OverflowError, sqlite3.IntegrityError) as error:
                        db.execute("ROLLBACK TO import_car_row")
                        db.execute("RELEASE import_car_row")
                        if len(errors) < 25:
                            errors.append(f"Row {line_number}: {getattr(error, 'message', str(error))}")
            return jsonify(inserted=inserted, duplicates=duplicates, rows_read=read_rows, errors=errors)
        except csv.Error as error:
            raise ApiError("Could not parse this CSV file.") from error

    @app.get("/api/admin/backup")
    def download_database_backup():
        handle = tempfile.NamedTemporaryFile(
            prefix=".drivewise-backup-", suffix=".sqlite3",
            dir=str(Path(app.config["DATABASE"]).resolve().parent), delete=False,
        )
        backup_path = Path(handle.name)
        handle.close()
        try:
            source = sqlite3.connect(app.config["DATABASE"])
            destination = sqlite3.connect(str(backup_path))
            try:
                source.backup(destination)
            finally:
                destination.close()
                source.close()
            content = backup_path.read_bytes()
        finally:
            backup_path.unlink(missing_ok=True)
        stamp = date.today().isoformat()
        response = Response(content, mimetype="application/vnd.sqlite3")
        response.headers["Content-Disposition"] = f'attachment; filename="drivewise-backup-{stamp}.sqlite3"'
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/cars/<int:car_id>")
    def get_car(car_id: int):
        with get_connection(app.config["DATABASE"]) as connection:
            car = connection.execute(
                """
                SELECT c.*, i.quantity_available, i.reorder_level, e.estimate_inr, e.auto_priced
                FROM cars c
                LEFT JOIN inventory i ON i.car_id = c.id
                LEFT JOIN car_estimates e ON e.car_id=c.id
                WHERE c.id = ?
                """,
                (car_id,),
            ).fetchone()
            if car is None:
                raise ApiError("Car not found.", 404)
            sales = connection.execute(
                """
                SELECT COUNT(*) AS orders, COALESCE(SUM(quantity), 0) AS units,
                       COALESCE(SUM(total_amount), 0) AS revenue_inr
                FROM sales
                WHERE car_id = ? AND status = 'Completed'
                """,
                (car_id,),
            ).fetchone()
            price_history = connection.execute(
                """
                SELECT substr(s.sale_date, 1, 7) AS month,
                       ROUND(AVG(s.unit_price), 0) AS average_price,
                       COUNT(*) AS transactions
                FROM sales s JOIN cars sold_car ON sold_car.id = s.car_id
                WHERE sold_car.brand = ? AND sold_car.model = ?
                  AND s.status = 'Completed'
                GROUP BY substr(s.sale_date, 1, 7)
                ORDER BY month DESC LIMIT 12
                """,
                (car["brand"], car["model"]),
            ).fetchall()
            comparable_prices = connection.execute(
                """
                SELECT id, variant, manufacturing_year, price, data_source
                FROM cars WHERE brand = ? AND model = ? AND price > 0
                ORDER BY price ASC LIMIT 12
                """,
                (car["brand"], car["model"]),
            ).fetchall()
            reviews = connection.execute(
                """
                SELECT f.id, f.rating, f.review_text, f.review_date,
                       f.data_source, c.name AS customer_name,
                       a.sentiment
                FROM feedback f
                LEFT JOIN customers c ON c.id = f.customer_id
                LEFT JOIN feedback_analysis a
                    ON a.feedback_id = f.id AND a.attribute IS NULL
                WHERE f.car_id = ?
                ORDER BY f.review_date DESC, f.id DESC
                """,
                (car_id,),
            ).fetchall()
        return jsonify(
            {
                "car": enrich(dict(car)),
                "sales": dict(sales),
                "feedback": [dict(row) for row in reviews],
                "price_history": [dict(row) for row in reversed(price_history)],
                "comparable_prices": [dict(row) for row in comparable_prices],
            }
        )

    @app.put("/api/cars/<int:car_id>")
    def update_car(car_id: int):
        payload = _payload()
        allowed = {"brand", "model", "variant", "manufacturing_year", "fuel_type",
                   "transmission", "engine_capacity_cc", "max_power_ps", "mileage_kmpl",
                   "seating_capacity", "price"}
        changes = {key: payload[key] for key in allowed if key in payload}
        if not changes:
            raise ApiError("Provide at least one car field to update.")
        for key in ("price", "mileage_kmpl", "max_power_ps"):
            if key in changes and (isinstance(changes[key], bool) or not isinstance(changes[key], (int,float)) or not isfinite(changes[key]) or changes[key] <= 0):
                raise ApiError(f"{key} must be a positive finite number.")
        columns = ", ".join(f"{key} = ?" for key in changes)
        with get_connection(app.config["DATABASE"]) as db:
            cursor = db.execute(f"UPDATE cars SET {columns}, updated_at=CURRENT_TIMESTAMP WHERE id=?",[*changes.values(),car_id])
            if not cursor.rowcount:
                raise ApiError("Car not found.",404)
            row = db.execute("SELECT * FROM cars WHERE id=?",(car_id,)).fetchone()
        return jsonify(car=enrich(dict(row)))

    @app.delete("/api/cars/<int:car_id>")
    def delete_car(car_id: int):
        with get_connection(app.config["DATABASE"]) as db:
            try:
                db.execute("DELETE FROM car_media WHERE car_id=?",(car_id,))
                db.execute("DELETE FROM car_estimates WHERE car_id=?",(car_id,))
                db.execute("DELETE FROM inventory WHERE car_id=?",(car_id,))
                cursor = db.execute("DELETE FROM cars WHERE id=?",(car_id,))
            except sqlite3.IntegrityError as error:
                raise ApiError("This car has sales or inventory history and cannot be removed.",409) from error
            if not cursor.rowcount:
                raise ApiError("Car not found.",404)
        return jsonify(ok=True)

    @app.get("/api/inventory")
    def list_inventory():
        limit, offset = _pagination()
        with get_connection(app.config["DATABASE"]) as connection:
            total = connection.execute("SELECT COUNT(*) FROM cars").fetchone()[0]
            rows = connection.execute(
                """
                SELECT c.id AS car_id, c.brand, c.model, c.variant, c.price,
                       c.data_source, i.quantity_available, i.reorder_level,
                       CASE WHEN i.car_id IS NULL THEN 'Not recorded'
                            WHEN i.quantity_available = 0 THEN 'Out of stock'
                            WHEN i.quantity_available <= i.reorder_level THEN 'Low stock'
                            ELSE 'In stock' END AS status
                FROM cars c
                LEFT JOIN inventory i ON i.car_id = c.id
                ORDER BY c.brand, c.model, c.variant, c.id
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
        return jsonify(_paged_result([dict(row) for row in rows], total, limit, offset))

    @app.post("/api/inventory/<int:car_id>/adjustments")
    def adjust_inventory(car_id: int):
        payload = _payload()
        change = _integer(payload, "quantity_change")
        if change == 0:
            raise ApiError("quantity_change cannot be zero.")
        movement_type = _text(payload, "movement_type", required=False)
        movement_type = movement_type or ("Restock" if change > 0 else "Adjustment")
        if movement_type not in {"Restock", "Adjustment"}:
            raise ApiError("movement_type must be Restock or Adjustment.")
        if movement_type == "Restock" and change < 0:
            raise ApiError("Restock quantity_change must be positive.")
        reorder_level = payload.get("reorder_level")
        if reorder_level is not None and (
            isinstance(reorder_level, bool)
            or not isinstance(reorder_level, int)
            or not 0 <= reorder_level <= MAX_SQLITE_INTEGER
        ):
            raise ApiError("reorder_level must be a non-negative integer.")
        notes = _text(payload, "notes", required=False)
        if notes is not None and len(notes) > 500:
            raise ApiError("notes cannot exceed 500 characters.")
        movement_date = payload.get("movement_date")
        if movement_date is not None:
            movement_date = _date(movement_date, "movement_date")

        with get_connection(app.config["DATABASE"]) as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute(
                "SELECT 1 FROM cars WHERE id = ?", (car_id,)
            ).fetchone() is None:
                raise ApiError("Car not found.", 404)
            current = connection.execute(
                "SELECT quantity_available, reorder_level FROM inventory WHERE car_id = ?",
                (car_id,),
            ).fetchone()
            old_quantity = current["quantity_available"] if current else 0
            new_quantity = old_quantity + change
            if new_quantity < 0:
                raise ApiError("Inventory cannot become negative.", 409)
            if new_quantity > MAX_SQLITE_INTEGER:
                raise ApiError("Inventory exceeds the supported quantity range.", 409)
            new_reorder = (
                reorder_level
                if reorder_level is not None
                else (current["reorder_level"] if current else 0)
            )
            connection.execute(
                """
                INSERT INTO inventory (car_id, quantity_available, reorder_level)
                VALUES (?, ?, ?)
                ON CONFLICT(car_id) DO UPDATE SET
                    quantity_available = excluded.quantity_available,
                    reorder_level = excluded.reorder_level,
                    last_updated = CURRENT_TIMESTAMP
                """,
                (car_id, new_quantity, new_reorder),
            )
            connection.execute(
                """
                INSERT INTO stock_movements (
                    car_id, movement_type, quantity_change, movement_date, notes
                )
                VALUES (?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP), ?)
                """,
                (car_id, movement_type, change, movement_date, notes),
            )
        return jsonify(
            {
                "car_id": car_id,
                "quantity_available": new_quantity,
                "reorder_level": new_reorder,
            }
        )

    @app.post("/api/bookings")
    def create_booking():
        payload = _payload()
        car_id = _integer(payload, "car_id", minimum=1)
        quantity = _integer(payload, "quantity", minimum=1)
        customer_id = (
            g.account["customer_id"] if g.account["role"] == "user"
            else _integer(payload, "customer_id", minimum=1)
        )
        payment_method = _text(payload, "payment_method")
        if payment_method not in {"Cash", "Card", "UPI", "Finance", "Other"}:
            raise ApiError("payment_method is not supported.")
        payment_status = payload.get("payment_status", "Pending")
        if not isinstance(payment_status, str) or payment_status not in {"Paid", "Pending", "Partial"}:
            raise ApiError("payment_status is not supported.")
        with get_connection(app.config["DATABASE"]) as connection:
            connection.execute("BEGIN IMMEDIATE")
            car = connection.execute(
                "SELECT price FROM cars WHERE id = ?", (car_id,)
            ).fetchone()
            if car is None:
                raise ApiError("Car not found.", 404)
            if connection.execute(
                "SELECT 1 FROM customers WHERE id = ?", (customer_id,)
            ).fetchone() is None:
                raise ApiError("Customer not found.", 404)
            inventory = connection.execute(
                "SELECT quantity_available FROM inventory WHERE car_id = ?", (car_id,)
            ).fetchone()
            if inventory is None:
                raise ApiError("Inventory is not recorded for this car.", 409)
            held = connection.execute(
                "SELECT COALESCE(SUM(quantity), 0) FROM booking_requests WHERE car_id=? AND status='Pending'",
                (car_id,),
            ).fetchone()[0]
            if inventory["quantity_available"] - held < quantity:
                raise ApiError("Not enough unreserved stock is available.", 409)
            cursor = connection.execute(
                "INSERT INTO booking_requests(car_id,customer_id,quantity,unit_price,payment_method,payment_status) VALUES(?,?,?,?,?,?)",
                (car_id, customer_id, quantity, car["price"], payment_method, payment_status),
            )
        return jsonify({"id": cursor.lastrowid, "status": "Pending", "car_id": car_id}), 201

    @app.get("/api/bookings")
    def list_bookings():
        with get_connection(app.config["DATABASE"]) as connection:
            rows = connection.execute(
                """SELECT b.id,b.car_id,b.customer_id,b.quantity,b.unit_price,b.payment_method,
                          b.payment_status,
                          b.status,b.requested_at,c.brand,c.model,c.variant,c.image_url,
                          cu.name AS customer_name
                   FROM booking_requests b JOIN cars c ON c.id=b.car_id
                   JOIN customers cu ON cu.id=b.customer_id
                   WHERE b.status='Pending' ORDER BY b.requested_at,b.id"""
            ).fetchall()
        return jsonify(items=[enrich(dict(row)) for row in rows])

    @app.post("/api/bookings/<int:booking_id>/confirm")
    def confirm_booking(booking_id: int):
        with get_connection(app.config["DATABASE"]) as connection:
            connection.execute("BEGIN IMMEDIATE")
            booking = connection.execute(
                "SELECT * FROM booking_requests WHERE id=?", (booking_id,)
            ).fetchone()
            if booking is None:
                raise ApiError("Booking not found.", 404)
            if booking["status"] != "Pending":
                raise ApiError("This booking has already been processed.", 409)
            stock = connection.execute(
                "SELECT quantity_available FROM inventory WHERE car_id=?", (booking["car_id"],)
            ).fetchone()
            other_holds = connection.execute(
                "SELECT COALESCE(SUM(quantity),0) FROM booking_requests WHERE car_id=? AND status='Pending' AND id<>?",
                (booking["car_id"], booking_id),
            ).fetchone()[0]
            if stock is None or stock["quantity_available"] - other_holds < booking["quantity"]:
                raise ApiError("Stock is no longer available for this booking.", 409)
            total = booking["quantity"] * booking["unit_price"]
            sale_id = connection.execute(
                """INSERT INTO sales(car_id,customer_id,quantity,unit_price,total_amount,sale_date,
                   payment_method,payment_status,status,data_source)
                   VALUES(?,?,?,?,?,date('now'),?,?, 'Completed','manual')""",
                (booking["car_id"],booking["customer_id"],booking["quantity"],booking["unit_price"],total,booking["payment_method"],booking["payment_status"]),
            ).lastrowid
            connection.execute(
                "UPDATE inventory SET quantity_available=quantity_available-?,last_updated=CURRENT_TIMESTAMP WHERE car_id=?",
                (booking["quantity"],booking["car_id"]),
            )
            connection.execute(
                "INSERT INTO stock_movements(car_id,movement_type,quantity_change,reference_sale_id) VALUES(?,'Sale',?,?)",
                (booking["car_id"],-booking["quantity"],sale_id),
            )
            connection.execute(
                "UPDATE booking_requests SET status='Confirmed',sale_id=?,processed_at=CURRENT_TIMESTAMP WHERE id=?",
                (sale_id,booking_id),
            )
        return jsonify({"ok":True,"sale_id":sale_id,"status":"Confirmed"})

    @app.post("/api/bookings/<int:booking_id>/reject")
    def reject_booking(booking_id: int):
        with get_connection(app.config["DATABASE"]) as connection:
            cursor = connection.execute(
                "UPDATE booking_requests SET status='Rejected',processed_at=CURRENT_TIMESTAMP WHERE id=? AND status='Pending'",
                (booking_id,),
            )
            if cursor.rowcount != 1:
                raise ApiError("Pending booking not found.", 404)
        return jsonify({"ok":True,"status":"Rejected"})

    @app.post("/api/bookings/<int:booking_id>/payment")
    def update_booking_payment(booking_id: int):
        payload = _payload()
        payment_status = payload.get("payment_status")
        if not isinstance(payment_status, str) or payment_status not in {"Paid", "Pending", "Partial"}:
            raise ApiError("payment_status must be Paid, Pending or Partial.")
        with get_connection(app.config["DATABASE"]) as connection:
            cursor = connection.execute(
                "UPDATE booking_requests SET payment_status=? WHERE id=? AND status='Pending'",
                (payment_status, booking_id),
            )
            if cursor.rowcount != 1:
                raise ApiError("Pending booking not found.", 404)
        return jsonify({"ok": True, "booking_id": booking_id, "payment_status": payment_status})

    @app.get("/api/sales")
    def list_sales():
        limit, offset = _pagination()
        query = request.args.get("q", "").strip()
        if len(query) > 100:
            raise ApiError("q cannot exceed 100 characters.")
        conditions = []
        parameters: list[Any] = []
        for field, column in (
            ("status", "s.status"),
            ("payment_status", "s.payment_status"),
            ("payment_method", "s.payment_method"),
        ):
            value = request.args.get(field, "").strip()
            if value:
                conditions.append(f"{column} = ?")
                parameters.append(value)
        date_from = request.args.get("date_from")
        date_to = request.args.get("date_to")
        if date_from:
            date_from = _date(date_from, "date_from")
            conditions.append("s.sale_date >= ?")
            parameters.append(date_from)
        if date_to:
            date_to = _date(date_to, "date_to")
            conditions.append("s.sale_date <= ?")
            parameters.append(date_to)
        if date_from and date_to and date_from > date_to:
            raise ApiError("date_from cannot be after date_to.")
        if query:
            conditions.append(
                "(CAST(s.id AS TEXT) LIKE ? OR c.brand || ' ' || c.model || ' ' || "
                "c.variant LIKE ? COLLATE NOCASE OR cu.name LIKE ? COLLATE NOCASE)"
            )
            parameters.extend([f"%{query}%"] * 3)
        clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        with get_connection(app.config["DATABASE"]) as connection:
            total = connection.execute(
                f"""
                SELECT COUNT(*)
                FROM sales s
                JOIN cars c ON c.id = s.car_id
                JOIN customers cu ON cu.id = s.customer_id
                {clause}
                """,
                parameters,
            ).fetchone()[0]
            rows = connection.execute(
                f"""
                SELECT s.id, s.sale_date, s.car_id, c.brand, c.model, c.variant,
                       s.customer_id, cu.name AS customer_name, s.quantity,
                       s.unit_price, s.discount, s.tax, s.total_amount,
                       s.payment_method, s.payment_status, s.status,
                       s.data_source
                FROM sales s
                JOIN cars c ON c.id = s.car_id
                JOIN customers cu ON cu.id = s.customer_id
                {clause}
                ORDER BY s.sale_date DESC, s.id DESC
                LIMIT ? OFFSET ?
                """,
                [*parameters, limit, offset],
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["sale_code"] = f"S-{item['id']:06d}"
            items.append(item)
        return jsonify(_paged_result(items, total, limit, offset))

    @app.post("/api/sales")
    def create_sale():
        payload = _payload()
        car_id = _integer(payload, "car_id", minimum=1)
        customer_id = (g.account["customer_id"] if g.account["role"] == "user"
                       else _integer(payload, "customer_id", minimum=1))
        quantity = _integer(payload, "quantity", minimum=1)
        if g.account["role"] == "user":
            with get_connection(app.config["DATABASE"]) as db:
                car_price = db.execute("SELECT price FROM cars WHERE id=?",(car_id,)).fetchone()
            if car_price is None:
                raise ApiError("Car not found.",404)
            unit_price = float(car_price["price"])
        else:
            unit_price = _amount(payload, "unit_price")
        discount = _amount(payload, "discount", 0)
        tax = _amount(payload, "tax", 0)
        total_amount = quantity * unit_price - discount + tax
        if not isfinite(total_amount):
            raise ApiError("Sale total must be finite.")
        if total_amount < 0:
            raise ApiError("discount cannot exceed the sale amount plus tax.")
        sale_date = _date(payload.get("sale_date"), "sale_date")
        payment_method = _text(payload, "payment_method")
        payment_status = payload.get("payment_status", "Pending")
        if payment_method not in {"Cash", "Card", "UPI", "Finance", "Other"}:
            raise ApiError("payment_method is not supported.")
        if not isinstance(payment_status, str) or payment_status not in {"Paid", "Pending", "Partial"}:
            raise ApiError("payment_status is not supported.")

        with get_connection(app.config["DATABASE"]) as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute(
                "SELECT 1 FROM cars WHERE id = ?", (car_id,)
            ).fetchone() is None:
                raise ApiError("Car not found.", 404)
            if connection.execute(
                "SELECT 1 FROM customers WHERE id = ?", (customer_id,)
            ).fetchone() is None:
                raise ApiError("Customer not found.", 404)
            inventory = connection.execute(
                "SELECT quantity_available FROM inventory WHERE car_id = ?",
                (car_id,),
            ).fetchone()
            if inventory is None:
                raise ApiError(
                    "Inventory is not recorded for this car; restock it before recording a sale.",
                    409,
                )
            if inventory["quantity_available"] < quantity:
                raise ApiError("Insufficient inventory for this sale.", 409)
            cursor = connection.execute(
                """
                INSERT INTO sales (
                    car_id, customer_id, quantity, unit_price, discount, tax,
                    total_amount, sale_date, payment_method, payment_status,
                    status, data_source
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Completed', 'manual')
                """,
                (
                    car_id,
                    customer_id,
                    quantity,
                    unit_price,
                    discount,
                    tax,
                    total_amount,
                    sale_date,
                    payment_method,
                    payment_status,
                ),
            )
            sale_id = int(cursor.lastrowid)
            connection.execute(
                """
                UPDATE inventory
                SET quantity_available = quantity_available - ?,
                    last_updated = CURRENT_TIMESTAMP
                WHERE car_id = ?
                """,
                (quantity, car_id),
            )
            connection.execute(
                """
                INSERT INTO stock_movements (
                    car_id, movement_type, quantity_change, reference_sale_id
                )
                VALUES (?, 'Sale', ?, ?)
                """,
                (car_id, -quantity, sale_id),
            )
        return jsonify(
            {
                "id": sale_id,
                "sale_code": f"S-{sale_id:06d}",
                "car_id": car_id,
                "customer_id": customer_id,
                "quantity": quantity,
                "unit_price": unit_price,
                "discount": discount,
                "tax": tax,
                "total_amount": total_amount,
                "sale_date": sale_date,
                "payment_method": payment_method,
                "payment_status": payment_status,
                "status": "Completed",
                "data_source": "manual",
            }
        ), 201

    @app.post("/api/sales/<int:sale_id>/cancel")
    def cancel_sale(sale_id: int):
        with get_connection(app.config["DATABASE"]) as connection:
            connection.execute("BEGIN IMMEDIATE")
            sale = connection.execute(
                "SELECT car_id, quantity, status, payment_status, data_source FROM sales WHERE id = ?",
                (sale_id,),
            ).fetchone()
            if sale is None:
                raise ApiError("Sale not found.", 404)
            if sale["status"] == "Cancelled":
                raise ApiError("Sale is already cancelled.", 409)
            if sale["data_source"] != "manual":
                raise ApiError("Synthetic demo sales are read-only.", 409)
            if sale["payment_status"] != "Pending":
                raise ApiError(
                    "Only unpaid sales can be cancelled. Paid or partially paid sales require a refund workflow.",
                    409,
                )
            has_stock_movement = connection.execute(
                """
                SELECT 1 FROM stock_movements
                WHERE reference_sale_id = ? AND movement_type = 'Sale'
                """,
                (sale_id,),
            ).fetchone()
            if has_stock_movement is None:
                raise ApiError("No stock movement exists for this sale.", 409)
            connection.execute(
                """
                UPDATE sales
                SET status = 'Cancelled', cancelled_at = CURRENT_TIMESTAMP,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (sale_id,),
            )
            connection.execute(
                """
                INSERT INTO inventory (car_id, quantity_available)
                VALUES (?, ?)
                ON CONFLICT(car_id) DO UPDATE SET
                    quantity_available = inventory.quantity_available + excluded.quantity_available,
                    last_updated = CURRENT_TIMESTAMP
                """,
                (sale["car_id"], sale["quantity"]),
            )
            connection.execute(
                """
                INSERT INTO stock_movements (
                    car_id, movement_type, quantity_change, reference_sale_id
                )
                VALUES (?, 'Sale cancellation', ?, ?)
                """,
                (sale["car_id"], sale["quantity"], sale_id),
            )
        return jsonify({"id": sale_id, "status": "Cancelled"})

    @app.post("/api/sales/<int:sale_id>/payment")
    def update_sale_payment(sale_id: int):
        payload = _payload()
        payment_status = payload.get("payment_status")
        if not isinstance(payment_status, str) or payment_status not in {"Paid", "Pending", "Partial"}:
            raise ApiError("payment_status must be Paid, Pending or Partial.")
        with get_connection(app.config["DATABASE"]) as connection:
            connection.execute("BEGIN IMMEDIATE")
            sale = connection.execute(
                "SELECT status,payment_status,data_source FROM sales WHERE id=?", (sale_id,)
            ).fetchone()
            if sale is None:
                raise ApiError("Sale not found.", 404)
            if sale["status"] != "Completed":
                raise ApiError("Payment status can only be changed for completed sales.", 409)
            if sale["data_source"] == "synthetic":
                raise ApiError("Synthetic demo sales are read-only.", 409)
            if sale["payment_status"] == "Paid":
                raise ApiError(
                    "Paid sales are locked. A refund or reversal workflow is required to change payment status.",
                    409,
                )
            connection.execute(
                "UPDATE sales SET payment_status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (payment_status, sale_id),
            )
        return jsonify({"ok": True, "sale_id": sale_id, "payment_status": payment_status})

    @app.get("/api/customers")
    def list_customers():
        limit, offset = _pagination()
        query = request.args.get("q", "").strip()
        if len(query) > 100:
            raise ApiError("q cannot exceed 100 characters.")
        clause = "WHERE (cu.name LIKE ? COLLATE NOCASE OR cu.city LIKE ? COLLATE NOCASE)" if query else ""
        parameters: list[Any] = [f"%{query}%", f"%{query}%"] if query else []
        with get_connection(app.config["DATABASE"]) as connection:
            total = connection.execute(
                f"SELECT COUNT(*) FROM customers cu {clause}", parameters
            ).fetchone()[0]
            rows = connection.execute(
                f"""
                SELECT cu.id, cu.name, cu.phone, cu.email, cu.city, cu.data_source,
                       COUNT(CASE WHEN s.status = 'Completed' THEN 1 END) AS orders,
                       COALESCE(SUM(CASE WHEN s.status = 'Completed'
                                         THEN s.total_amount ELSE 0 END), 0) AS spend_inr,
                       MAX(CASE WHEN s.status = 'Completed'
                                THEN s.sale_date END) AS last_purchase
                FROM customers cu
                LEFT JOIN sales s ON s.customer_id = cu.id
                {clause}
                GROUP BY cu.id
                ORDER BY cu.name COLLATE NOCASE, cu.id
                LIMIT ? OFFSET ?
                """,
                [*parameters, limit, offset],
            ).fetchall()
        return jsonify(_paged_result([dict(row) for row in rows], total, limit, offset))

    @app.post("/api/customers")
    def create_customer():
        payload = _payload()
        name = _text(payload, "name")
        city = _text(payload, "city", required=False)
        phone = _text(payload, "phone", required=False)
        email = _text(payload, "email", required=False)
        if phone is not None and len(phone) > 40:
            raise ApiError("phone cannot exceed 40 characters.")
        if email is not None and len(email) > 254:
            raise ApiError("email cannot exceed 254 characters.")
        if city is not None and len(city) > 100:
            raise ApiError("city cannot exceed 100 characters.")
        with get_connection(app.config["DATABASE"]) as connection:
            try:
                cursor = connection.execute(
                    """
                    INSERT INTO customers (name, phone, email, city, data_source)
                    VALUES (?, ?, ?, ?, 'manual')
                    """,
                    (name, phone, email, city),
                )
            except sqlite3.IntegrityError as error:
                raise ApiError("A customer with that phone or email already exists.", 409) from error
            customer_id = int(cursor.lastrowid)
            row = connection.execute(
                "SELECT id, name, phone, email, city, data_source FROM customers WHERE id = ?",
                (customer_id,),
            ).fetchone()
        return jsonify(dict(row)), 201

    @app.get("/api/feedback")
    def list_feedback():
        limit, offset = _pagination()
        rating = request.args.get("rating")
        conditions = []
        parameters: list[Any] = []
        if rating:
            try:
                rating_value = int(rating)
            except ValueError as error:
                raise ApiError("rating must be an integer from 1 to 5.") from error
            if not 1 <= rating_value <= 5:
                raise ApiError("rating must be an integer from 1 to 5.")
            conditions.append("f.rating = ?")
            parameters.append(rating_value)
        query = request.args.get("q", "").strip()
        if len(query) > 100:
            raise ApiError("q cannot exceed 100 characters.")
        if query:
            conditions.append(
                "(f.review_text LIKE ? COLLATE NOCASE OR c.brand || ' ' || "
                "c.model || ' ' || c.variant LIKE ? COLLATE NOCASE)"
            )
            parameters.extend([f"%{query}%"] * 2)
        clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        with get_connection(app.config["DATABASE"]) as connection:
            total = connection.execute(
                f"""
                SELECT COUNT(*) FROM feedback f
                JOIN cars c ON c.id = f.car_id
                {clause}
                """,
                parameters,
            ).fetchone()[0]
            rows = connection.execute(
                f"""
                SELECT f.id, f.car_id, c.brand, c.model, c.variant,
                       f.customer_id, cu.name AS customer_name, f.rating,
                       f.review_text, f.review_date, f.data_source,
                       a.sentiment
                FROM feedback f
                JOIN cars c ON c.id = f.car_id
                LEFT JOIN customers cu ON cu.id = f.customer_id
                LEFT JOIN feedback_analysis a
                    ON a.feedback_id = f.id AND a.attribute IS NULL
                {clause}
                ORDER BY f.review_date DESC, f.id DESC
                LIMIT ? OFFSET ?
                """,
                [*parameters, limit, offset],
            ).fetchall()
        return jsonify(_paged_result([dict(row) for row in rows], total, limit, offset))

    @app.get("/api/feedback/analysis")
    def get_feedback_analysis():
        return jsonify(feedback_analysis_summary(app.config["DATABASE"]))

    @app.post("/api/feedback/analyze")
    def process_feedback_analysis():
        payload = _payload()
        force = payload.get("force", False)
        if not isinstance(force, bool):
            raise ApiError("force must be a boolean.")
        run = analyze_feedback(app.config["DATABASE"], force=force)
        return jsonify(
            {
                **run,
                "summary": feedback_analysis_summary(app.config["DATABASE"]),
                "method": SENTIMENT_METHOD,
                "limitation": SENTIMENT_LIMITATION,
            }
        )

    @app.post("/api/feedback")
    def create_feedback():
        payload = _payload()
        car_id = _integer(payload, "car_id", minimum=1)
        customer_id = payload.get("customer_id") if g.account["role"] == "admin" else g.account["customer_id"]
        if customer_id is not None and (
            isinstance(customer_id, bool)
            or not isinstance(customer_id, int)
            or not 1 <= customer_id <= MAX_SQLITE_INTEGER
        ):
            raise ApiError("customer_id must be a positive integer or null.")
        rating = _integer(payload, "rating", minimum=1)
        if rating > 5:
            raise ApiError("rating must be between 1 and 5.")
        review_text = _text(payload, "review_text", required=False) or ""
        if len(review_text) > 5000:
            raise ApiError("review_text cannot exceed 5000 characters.")
        review_date = _date(payload.get("review_date"), "review_date")
        with get_connection(app.config["DATABASE"]) as connection:
            if connection.execute(
                "SELECT 1 FROM cars WHERE id = ?", (car_id,)
            ).fetchone() is None:
                raise ApiError("Car not found.", 404)
            if customer_id is not None and connection.execute(
                "SELECT 1 FROM customers WHERE id = ?", (customer_id,)
            ).fetchone() is None:
                raise ApiError("Customer not found.", 404)
            cursor = connection.execute(
                """
                INSERT INTO feedback (
                    car_id, customer_id, rating, review_text, review_date,
                    data_source
                )
                VALUES (?, ?, ?, ?, ?, 'manual')
                """,
                (car_id, customer_id, rating, review_text, review_date),
            )
            feedback_id = int(cursor.lastrowid)
        return jsonify(
            {
                "id": feedback_id,
                "car_id": car_id,
                "customer_id": customer_id,
                "rating": rating,
                "review_text": review_text,
                "review_date": review_date,
                "data_source": "manual",
            }
        ), 201

    @app.get("/api/reports/monthly-sales")
    def monthly_sales_report():
        try:
            months = int(request.args.get("months", "12"))
        except ValueError as error:
            raise ApiError("months must be an integer from 1 to 60.") from error
        if not 1 <= months <= 60:
            raise ApiError("months must be between 1 and 60.")
        with get_connection(app.config["DATABASE"]) as connection:
            rows = connection.execute(
                """
                SELECT substr(sale_date, 1, 7) AS month,
                       COUNT(*) AS orders,
                       SUM(quantity) AS units,
                       SUM(total_amount) AS revenue_inr
                FROM sales
                WHERE status = 'Completed'
                GROUP BY substr(sale_date, 1, 7)
                ORDER BY month DESC
                LIMIT ?
                """,
                (months,),
            ).fetchall()
        return jsonify(
            {
                "items": [dict(row) for row in reversed(rows)],
                "source_note": (
                    "Metrics include completed recorded sales; synthetic and manual "
                    "records are not a representative market sample."
                ),
            }
        )

    @app.get("/api/predictions")
    def list_predictions():
        limit, offset = _pagination()
        prediction_type = request.args.get("prediction_type", "").strip()
        if prediction_type and prediction_type not in {"Sales quantity", "Revenue"}:
            raise ApiError("prediction_type must be Sales quantity or Revenue.")
        training_source = request.args.get("source", "").strip()
        if training_source and training_source not in {
            "synthetic",
            "manual",
            "mixed",
            "public",
        }:
            raise ApiError("source must be synthetic, manual, mixed, or public.")
        conditions = []
        parameters: list[Any] = []
        if prediction_type:
            conditions.append("prediction_type = ?")
            parameters.append(prediction_type)
        if training_source:
            conditions.append("training_source = ?")
            parameters.append(training_source)
        clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        with get_connection(app.config["DATABASE"]) as connection:
            total = connection.execute(
                f"SELECT COUNT(*) FROM predictions {clause}",
                parameters,
            ).fetchone()[0]
            rows = connection.execute(
                f"""
                SELECT id, prediction_type, car_id, target_period,
                       predicted_value, model_name, mae, rmse, r_squared,
                       training_cutoff, training_source, created_at
                FROM predictions
                {clause}
                ORDER BY created_at DESC, target_period, model_name, id
                LIMIT ? OFFSET ?
                """,
                [*parameters, limit, offset],
            ).fetchall()
        return jsonify(_paged_result([dict(row) for row in rows], total, limit, offset))

    @app.post("/api/predictions/forecast")
    def create_forecasts():
        payload = _payload()
        horizon = payload.get("horizon", 6)
        if isinstance(horizon, bool) or not isinstance(horizon, int):
            raise ApiError("horizon must be an integer.")
        if not 1 <= horizon <= MAXIMUM_HORIZON_MONTHS:
            raise ApiError(
                f"horizon must be between 1 and {MAXIMUM_HORIZON_MONTHS}."
            )
        source = payload.get("source", "all")
        if not isinstance(source, str):
            raise ApiError("source must be a string.")
        if source not in {"all", "synthetic", "manual", "public"}:
            raise ApiError("source must be all, synthetic, manual, or public.")
        try:
            result = generate_forecasts(
                app.config["DATABASE"],
                horizon=horizon,
                source=source,
            )
        except InsufficientHistoryError as error:
            raise ApiError(str(error), 422) from error
        return jsonify(result)

    @app.get("/api/reports/sales-by-car")
    def sales_by_car_report():
        try:
            limit = int(request.args.get("limit", "10"))
        except ValueError as error:
            raise ApiError("limit must be an integer from 1 to 100.") from error
        if not 1 <= limit <= 100:
            raise ApiError("limit must be between 1 and 100.")
        with get_connection(app.config["DATABASE"]) as connection:
            rows = connection.execute(
                """
                SELECT s.car_id, c.brand, c.model, c.variant, s.data_source,
                       COUNT(*) AS orders,
                       SUM(s.quantity) AS units,
                       SUM(s.total_amount) AS revenue_inr
                FROM sales s
                JOIN cars c ON c.id = s.car_id
                WHERE s.status = 'Completed'
                GROUP BY s.car_id, s.data_source
                ORDER BY units DESC, revenue_inr DESC, c.brand, c.model
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return jsonify(
            {
                "items": [dict(row) for row in rows],
                "source_note": (
                    "Completed sales are grouped by data source. Synthetic records "
                    "are demonstrations, not representative market observations."
                ),
            }
        )

    return app


if __name__ == "__main__":
    application = create_app()
    with get_connection(application.config["DATABASE"]) as db:
        if not db.execute("SELECT 1 FROM accounts WHERE role='admin'").fetchone():
            print("First admin setup at /admin. One-time code:", application.extensions["admin_setup_token"])
    application.run(host="127.0.0.1", port=5000, debug=False)
