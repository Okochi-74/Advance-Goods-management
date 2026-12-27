Tables are defined in `backend/app/db.py` and created on first start (SQLite by default, PostgreSQL via `DATABASE_URL`).
There are no versioned migrations yet: add Alembic before changing the schema of a live database.

Relationships: shops 1-n users, products, invoices, cases, audit_log; invoices 1-n invoice_lines n-1 products.
