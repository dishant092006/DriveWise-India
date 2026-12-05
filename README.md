# DriveWise India

DriveWise India is a Flask and SQLite dealership workspace for an Indian car catalogue, indicative catalogue-price estimates, inventory, bookings, sales, customer feedback, reporting, and forecasting. The browser interface is plain HTML, CSS, and JavaScript. It reads and writes the same SQLite database through the Flask JSON API.

## What is included

- Public catalogue of 1,167 variants across 17 brands and 130 model families, with model photos and Delhi ex-showroom reference prices.
- Catalogue search, vehicle details, photo/specification display, and a Ridge-based indicative price estimate when adding a listing without a price.
- Account roles: visitors browse; registered users can book vehicles and submit feedback; administrators manage listings, prices, photos, inventory, bookings, sales, customers, reports, forecasts, imports, exports, and backups.
- Booking and payment statuses tracked separately. Confirming a booking creates one sale and updates stock transactionally. Payment status changes do not create sales or alter revenue totals.
- Inventory adjustments, sale movements, and cancellation movements stored with related records in SQLite transactions.
- Feedback sentiment and attribute analysis using an explainable English lexicon heuristic.
- Monthly sales/revenue forecasting compared with a seasonal-naive baseline.

## Requirements

- Python 3.10 or newer. Python 3.13 is supported when compatible wheels are available for the listed packages.
- Git for cloning or using Source Control. Git is not required to run a copy of the project files.
- Windows PowerShell commands are shown below. On macOS/Linux, use `python3 -m venv .venv`, `source .venv/bin/activate`, and `python3 app.py`.

## Local setup on Windows

1. Clone the repository (or open the project folder you already have):

   ```powershell
   git clone https://github.com/dishant092006/DriveWise-India.git
   cd DriveWise-India
   ```

2. Create and activate a virtual environment:

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, run the environment's Python directly with `\.venv\Scripts\python.exe`.

3. Install dependencies:

   ```powershell
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

4. For a first-time administrator setup, generate a private one-time setup code in the terminal and start the server:

   ```powershell
   $env:ADMIN_SETUP_TOKEN = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
   python app.py
   ```

   The server prints the one-time code when no administrator exists. Keep it private and enter it in the first-admin setup form at `http://127.0.0.1:5000/admin`. Create your own administrator name, email, and password. There are no built-in demo account passwords. Once the administrator is created, first-admin setup closes. The code is not needed for normal sign-in.

5. Open these local addresses:

   - Dealership workspace: `http://127.0.0.1:5000/`
   - Admin sign-in/setup: `http://127.0.0.1:5000/admin`
   - Project overview: `http://127.0.0.1:5000/project`
   - API index: `http://127.0.0.1:5000/api`
   - Health check: `http://127.0.0.1:5000/api/health`

Stop the local server with `Ctrl+C`.

## Database and private configuration

The default database is `database/autoinsight.db`. A fresh database initializes the schema and imports the public catalogue. The local SQLite database and backups are ignored by Git. Keep customer, account, booking, payment, sales, inventory, and uploaded-photo data private.

To use a different database, set its path before starting the server. Create the parent directory first:

```powershell
$env:AUTOINSIGHT_DATABASE = 'C:\DriveWiseData\drivewise.db'
```

The first-admin token can be supplied through `ADMIN_SETUP_TOKEN` in the process environment. Keep it out of source files, screenshots, shell history, and commits. Never paste real passwords, tokens, database files, or backups into README files or public repositories. `.gitignore` excludes `.env` files, local databases, virtual environments, Python caches, and the entire local `docs/` folder. Ignore rules do not remove files that were already committed in a Git history; this project has not been committed or pushed by this setup.

## Backend integration and main workflows

The frontend under `preview/` calls Flask routes in `app.py` and `accounts.py`. The API uses SQLite connections with foreign keys enabled and validates inputs before writes. Administrator API routes require an active admin session; customer booking and feedback routes require sign-in.

1. **Catalogue and estimates:** visitors can search/read cars. Admins add/edit vehicles, upload listing photos, and import/export validated CSV files. Blank add-car prices use the catalogue estimator; the estimate is indicative, not a valuation.
2. **Inventory:** administrators record stock explicitly. Every adjustment creates a stock movement. Catalogue entries do not imply physical stock.
3. **Bookings:** signed-in users submit a car, quantity, payment method, and recorded payment status. Admins can update payment status separately, then confirm or reject the booking. Confirmation checks reserved stock and atomically creates one sale, decrements inventory, records the stock movement, and links the booking to the sale. It copies the booking's payment status into the sale. Updating payment status alone does not create a sale.
4. **Sales:** administrators can record direct sales, track Paid/Pending/Partial status, and cancel only eligible unpaid sales. Paid or partially paid sales require a refund/reversal workflow before cancellation. Payment status changes do not change completed-sales revenue totals or graphs.
5. **Customers and feedback:** users create accounts and submit vehicle feedback. Administrators can list customers, analyze feedback, and review sentiment by source. Sentiment analysis is a heuristic and may misread context or non-English text.
6. **Reports and forecasts:** dashboard/report totals use completed recorded sales. Forecasting requires at least 24 consecutive observed months and compares seasonal Ridge with a seasonal-naive baseline. Synthetic or short histories are demonstrations, not market predictions.
7. **Admin tools:** the admin workspace supports account lifecycle management, an admin activity log, car CSV import/export, and a consistent SQLite backup download. Store backups securely.

### API route groups

- Accounts: `POST /api/account/register`, `/login`, `/setup`, `/password`; `GET /api/account`; `POST /api/account/logout`.
- Catalogue: `GET /api/catalogue-summary`; `GET/POST /api/cars`; `GET/PUT/DELETE /api/cars/<id>`; `GET /api/cars/<id>/photo`; `POST /api/cars/<id>/listing`.
- Inventory: `GET /api/inventory`; `POST /api/inventory/<car_id>/adjustments`.
- Bookings: `GET/POST /api/bookings`; `POST /api/bookings/<id>/confirm`, `/reject`, `/payment`.
- Sales: `GET/POST /api/sales`; `POST /api/sales/<id>/cancel`, `/payment`.
- Customers and feedback: `GET/POST /api/customers`; `GET/POST /api/feedback`; `GET /api/feedback/analysis`; `POST /api/feedback/analyze`.
- Analytics: `GET /api/health`, `/api/dashboard`, `/api/reports/monthly-sales`, `/api/reports/sales-by-car`, `/api/predictions`; `POST /api/predictions/forecast`.
- Admin data: `GET/POST /api/admin/accounts`; `POST /api/admin/accounts/<id>/status`, `/reset-password`; `GET /api/admin/audit`; `GET /api/admin/cars/export.csv`; `POST /api/admin/cars/import.csv`; `GET /api/admin/backup`.

List endpoints use `limit` and `offset` pagination where applicable. API errors return JSON with an `error` field. See route implementations for payload fields and validation rules.

## Verify the backend is running

With the app running, use PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:5000/api/health | ConvertTo-Json -Depth 4
Invoke-RestMethod http://127.0.0.1:5000/api | ConvertTo-Json -Depth 5
```

The health response should contain `"status": "ok"`. Sign in as the administrator and check that catalogue, inventory, bookings, sales, feedback, and admin pages load. To run the existing automated suite:

```powershell
python -m unittest discover -s tests -v
```

## Data notes and limitations

The public catalogue is a pinned price list, not a transaction history or resale valuation dataset. Missing model years and specifications stay unknown rather than being fabricated. Sales forecasts need continuous observed history; customer sentiment is rule-based. SQLite is intended for this small academic demonstration, not a high-concurrency production deployment. The application does not process online payments, send email verification, provide self-service password recovery, or implement a refund workflow.

Local deployment and dataset notes remain in `docs/`; Git ignores that folder by design. Do not remove that ignore rule if the documents are meant to remain private.
