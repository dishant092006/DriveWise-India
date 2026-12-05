# AutoInsight database

The SQLite schema is defined in [schema.sql](./schema.sql). Connection and initialization helpers are in [db.py](./db.py).

## Initialize

From the project root, run:

```powershell
python -c "from database.db import initialize_database; initialize_database()"
```

This creates `database\autoinsight.db` if it does not exist, enables the schema at version 4, and is safe to run again. Connections enable SQLite foreign-key enforcement. The context manager commits successful work and rolls back if an exception leaves the block.

Initialization upgrades existing version 2 prediction tables by adding `training_source`; pre-existing prediction rows receive the neutral `mixed` default.

Running `python app.py` also imports the pinned public catalogue into a new, empty database. The import is atomic and recorded in `dataset_imports`, so it is not repeated on later startups. Existing dealership records are not overwritten or mixed with a demo import. Since the catalogue has no verified stock counts, imported cars have no inventory row until stock is explicitly recorded.

Run the database tests with:

```powershell
python -m unittest discover -s tests -v
```

## Tables and data integrity

- `cars` stores catalogue specifications and price.
- `inventory` stores one non-negative stock balance and reorder level per car.
- `customers` stores the minimum customer profile fields used by the project.
- `sales` stores actual transactions, payment state, totals, and a completed/cancelled status. Cars and customers with sales history cannot be deleted.
- `feedback` preserves the original review and rating.
- `feedback_analysis` stores processed overall and attribute sentiment separately from original reviews.
- `stock_movements` records signed quantity changes. Sale and sale-cancellation movements must reference a sale.
- `predictions` stores forecast values and optional evaluation metrics separately from actual sales.
- `predictions.training_source` records whether a forecast used synthetic, manual, public, or mixed sales history.
- `dataset_imports` records the source-file hash and counts for one-time dataset imports.

Cars, customers, sales, and feedback carry a `data_source` value (`public`, `synthetic`, or `manual`) so imported and generated records can be distinguished. Database constraints reject invalid quantities, ratings, prices, and foreign-key references. Application services must still validate user inputs and update a sale, inventory balance, and stock movement together in one transaction.

The default database file is created on initialization. Tests use temporary databases; API tests seed only their isolated test databases.
