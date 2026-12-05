CREATE TABLE IF NOT EXISTS cars (
    id INTEGER PRIMARY KEY,
    brand TEXT NOT NULL CHECK (length(trim(brand)) > 0),
    model TEXT NOT NULL CHECK (length(trim(model)) > 0),
    variant TEXT NOT NULL DEFAULT '',
    manufacturing_year INTEGER CHECK (manufacturing_year IS NULL OR manufacturing_year BETWEEN 1886 AND 2200),
    fuel_type TEXT NOT NULL CHECK (fuel_type IN ('Petrol', 'Diesel', 'Hybrid', 'Electric', 'CNG', 'Other')),
    transmission TEXT NOT NULL CHECK (transmission IN ('Manual', 'Automatic', 'Other')),
    engine_capacity_cc INTEGER CHECK (engine_capacity_cc IS NULL OR engine_capacity_cc > 0),
    max_power_ps REAL CHECK (max_power_ps IS NULL OR max_power_ps > 0),
    max_torque_nm REAL CHECK (max_torque_nm IS NULL OR max_torque_nm > 0),
    mileage_kmpl REAL CHECK (mileage_kmpl IS NULL OR mileage_kmpl > 0),
    seating_capacity INTEGER CHECK (seating_capacity IS NULL OR seating_capacity > 0),
    price REAL NOT NULL CHECK (price >= 0),
    image_url TEXT,
    data_source TEXT NOT NULL DEFAULT 'manual' CHECK (data_source IN ('public', 'synthetic', 'manual')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS inventory (
    car_id INTEGER PRIMARY KEY,
    quantity_available INTEGER NOT NULL DEFAULT 0 CHECK (quantity_available >= 0),
    reorder_level INTEGER NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
    last_updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (car_id) REFERENCES cars(id) ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    phone TEXT UNIQUE,
    email TEXT UNIQUE,
    city TEXT,
    data_source TEXT NOT NULL DEFAULT 'manual' CHECK (data_source IN ('public', 'synthetic', 'manual')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY,
    car_id INTEGER NOT NULL,
    customer_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price REAL NOT NULL CHECK (unit_price >= 0),
    discount REAL NOT NULL DEFAULT 0 CHECK (discount >= 0),
    tax REAL NOT NULL DEFAULT 0 CHECK (tax >= 0),
    total_amount REAL NOT NULL CHECK (total_amount >= 0),
    sale_date TEXT NOT NULL CHECK (length(trim(sale_date)) > 0),
    payment_method TEXT NOT NULL CHECK (payment_method IN ('Cash', 'Card', 'UPI', 'Finance', 'Other')),
    payment_status TEXT NOT NULL DEFAULT 'Pending' CHECK (payment_status IN ('Paid', 'Pending', 'Partial')),
    status TEXT NOT NULL DEFAULT 'Completed' CHECK (status IN ('Completed', 'Cancelled')),
    notes TEXT,
    data_source TEXT NOT NULL DEFAULT 'manual' CHECK (data_source IN ('public', 'synthetic', 'manual')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cancelled_at TEXT,
    FOREIGN KEY (car_id) REFERENCES cars(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (customer_id) REFERENCES customers(id) ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS booking_requests (
    id INTEGER PRIMARY KEY,
    car_id INTEGER NOT NULL,
    customer_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price REAL NOT NULL CHECK (unit_price >= 0),
    payment_method TEXT NOT NULL CHECK (payment_method IN ('Cash', 'Card', 'UPI', 'Finance', 'Other')),
    payment_status TEXT NOT NULL DEFAULT 'Pending' CHECK (payment_status IN ('Paid', 'Pending', 'Partial')),
    status TEXT NOT NULL DEFAULT 'Pending' CHECK (status IN ('Pending', 'Confirmed', 'Rejected')),
    sale_id INTEGER UNIQUE,
    requested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    processed_at TEXT,
    FOREIGN KEY (car_id) REFERENCES cars(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (customer_id) REFERENCES customers(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (sale_id) REFERENCES sales(id) ON UPDATE CASCADE ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_booking_requests_status_date ON booking_requests(status, requested_at DESC);

CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY,
    car_id INTEGER NOT NULL,
    customer_id INTEGER,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    review_text TEXT NOT NULL DEFAULT '',
    review_date TEXT NOT NULL CHECK (length(trim(review_date)) > 0),
    data_source TEXT NOT NULL DEFAULT 'manual' CHECK (data_source IN ('public', 'synthetic', 'manual')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (car_id) REFERENCES cars(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (customer_id) REFERENCES customers(id) ON UPDATE CASCADE ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS feedback_analysis (
    id INTEGER PRIMARY KEY,
    feedback_id INTEGER NOT NULL,
    sentiment TEXT NOT NULL CHECK (sentiment IN ('Positive', 'Neutral', 'Negative')),
    attribute TEXT CHECK (
        attribute IS NULL OR attribute IN (
            'Engine', 'Mileage', 'Fuel efficiency', 'Performance', 'Comfort',
            'Maintenance', 'Price', 'Reliability'
        )
    ),
    attribute_sentiment TEXT CHECK (attribute_sentiment IS NULL OR attribute_sentiment IN ('Positive', 'Neutral', 'Negative')),
    processed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (
        (attribute IS NULL AND attribute_sentiment IS NULL)
        OR (attribute IS NOT NULL AND attribute_sentiment IS NOT NULL)
    ),
    UNIQUE (feedback_id, attribute),
    FOREIGN KEY (feedback_id) REFERENCES feedback(id) ON UPDATE CASCADE ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS stock_movements (
    id INTEGER PRIMARY KEY,
    car_id INTEGER NOT NULL,
    movement_type TEXT NOT NULL CHECK (movement_type IN ('Restock', 'Sale', 'Sale cancellation', 'Adjustment')),
    quantity_change INTEGER NOT NULL CHECK (quantity_change <> 0),
    movement_date TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP CHECK (length(trim(movement_date)) > 0),
    reference_sale_id INTEGER,
    notes TEXT,
    FOREIGN KEY (car_id) REFERENCES cars(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (reference_sale_id) REFERENCES sales(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    CHECK (
        (movement_type IN ('Restock', 'Sale cancellation') AND quantity_change > 0)
        OR (movement_type = 'Sale' AND quantity_change < 0)
        OR movement_type = 'Adjustment'
    ),
    CHECK (
        movement_type NOT IN ('Sale', 'Sale cancellation')
        OR reference_sale_id IS NOT NULL
    )
);

CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY,
    prediction_type TEXT NOT NULL CHECK (prediction_type IN ('Sales quantity', 'Revenue')),
    car_id INTEGER,
    target_period TEXT NOT NULL CHECK (length(trim(target_period)) > 0),
    predicted_value REAL NOT NULL CHECK (predicted_value >= 0),
    model_name TEXT NOT NULL CHECK (length(trim(model_name)) > 0),
    mae REAL CHECK (mae IS NULL OR mae >= 0),
    rmse REAL CHECK (rmse IS NULL OR rmse >= 0),
    r_squared REAL,
    training_cutoff TEXT,
    training_source TEXT NOT NULL DEFAULT 'mixed'
        CHECK (training_source IN ('synthetic', 'manual', 'mixed', 'public')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (car_id) REFERENCES cars(id) ON UPDATE CASCADE ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS dataset_imports (
    dataset_name TEXT PRIMARY KEY CHECK (length(trim(dataset_name)) > 0),
    source_sha256 TEXT NOT NULL CHECK (length(source_sha256) = 64),
    cars_imported INTEGER NOT NULL CHECK (cars_imported >= 0),
    customers_imported INTEGER NOT NULL CHECK (customers_imported >= 0),
    sales_imported INTEGER NOT NULL CHECK (sales_imported >= 0),
    feedback_imported INTEGER NOT NULL CHECK (feedback_imported >= 0),
    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_sales_sale_date_status ON sales (sale_date, status);
CREATE INDEX IF NOT EXISTS idx_sales_car_id ON sales (car_id);
CREATE INDEX IF NOT EXISTS idx_sales_customer_id ON sales (customer_id);
CREATE INDEX IF NOT EXISTS idx_feedback_car_date ON feedback (car_id, review_date);
CREATE INDEX IF NOT EXISTS idx_feedback_customer_id ON feedback (customer_id);
CREATE INDEX IF NOT EXISTS idx_feedback_analysis_sentiment ON feedback_analysis (sentiment);
CREATE INDEX IF NOT EXISTS idx_stock_movements_car_date ON stock_movements (car_id, movement_date);
CREATE INDEX IF NOT EXISTS idx_predictions_type_period ON predictions (prediction_type, target_period);

CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('user','admin')),
    customer_id INTEGER NOT NULL UNIQUE REFERENCES customers(id),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
    must_change_password INTEGER NOT NULL DEFAULT 0 CHECK(must_change_password IN (0,1))
);
DROP INDEX IF EXISTS single_admin;
CREATE INDEX IF NOT EXISTS idx_accounts_role ON accounts(role);
CREATE TABLE IF NOT EXISTS login_sessions (
    token TEXT PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id), expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS admin_audit_log (
    id INTEGER PRIMARY KEY,
    actor_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    path TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    details TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_admin_audit_log_created ON admin_audit_log(created_at DESC, id DESC);
CREATE TABLE IF NOT EXISTS car_media (
    car_id INTEGER PRIMARY KEY REFERENCES cars(id), jpeg BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS car_estimates (
    car_id INTEGER PRIMARY KEY REFERENCES cars(id), estimate_inr INTEGER NOT NULL, auto_priced INTEGER NOT NULL
);
