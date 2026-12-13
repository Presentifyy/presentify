# Presentify — Cloud database setup

This guide covers the PostgreSQL database used by Presentify's university prototype. The database is hosted by Supabase; the backend and dashboard use the same connection URL. SQLite is available for isolated local development.

## 1. Choose the database

If the team already has a Supabase project, use that project with authorization. Do not create a second shared database or reapply schema changes unnecessarily. For independent testing, use a separate test project or SQLite and fictional records only.

For a new authorized demo project:

1. Open the [Supabase dashboard](https://supabase.com/dashboard) and create or select an organization.
2. Create a project, select an appropriate region and save a strong database password securely. The free tier is suitable for a small prototype, subject to its limits.
3. The application connects through PostgreSQL rather than the Data API, so public API access is not required.
4. Open **SQL Editor → New query**. Review and run the current [`sql/schema_postgres.sql`](../sql/schema_postgres.sql) from the repository.
5. In **Table Editor**, select the `public` schema. Confirm the seven application tables exist.

Do not use an older Telegram-era schema. For an existing database, review migration changes with the team before applying them; `CREATE TABLE IF NOT EXISTS` does not update existing columns or constraints.

## 2. Connection string

In Supabase, open **Connect**, select the PostgreSQL URI format and the **Session pooler** method. This method uses port 5432 and supports IPv4 clients. Copy the exact URI shown by Supabase, substitute the database password and require TLS.

Example (placeholders only):

```text
postgresql://postgres.PROJECT_REF:PASSWORD@POOLER_HOST:5432/postgres?sslmode=require
```

URL-encode reserved characters in the password. If the URL already has query parameters, append additional parameters with `&` rather than another `?`. Use verified TLS (`sslmode=verify-full` with appropriate CA trust) for production.

See the [Supabase connection documentation](https://supabase.com/docs/guides/database/connecting-to-postgres).

## 3. Configure the backend

Use the Python environment and dependencies specified by the project README. From the repository root, create `.env` from `.env.example` only if it does not already exist. Keep other existing settings intact.

```dotenv
DB_BACKEND=postgres
DATABASE_URL=YOUR_SESSION_POOLER_URI
```

The backend reads these variables from the root `.env` through `backend/config.py`. For local-only testing, `DB_BACKEND=sqlite` selects the SQLite adapter instead. The two databases are independent; switching backends does not synchronize their records.

## 4. Configure the dashboard

For local development launched from the repository root, use `.streamlit/secrets.toml`. For an authorized cloud deployment, use the deployment's server-side Secrets settings. Set the same database URL and a separate strong dashboard password. Preserve existing application settings.

```toml
DATABASE_URL = "YOUR_SESSION_POOLER_URI"
ADMIN_PASSWORD = "YOUR_DASHBOARD_PASSWORD"
```

Keep the dashboard private and use fictional records in prototype tests. Never place database credentials in browser-side code.

## 5. Verify connectivity and schema

With the project's virtual environment active, run from the repository root:

```powershell
python -m pip install psycopg2-binary python-dotenv
python scripts/test_supabase.py
python scripts/verify_schema.py
```

The first script checks an encrypted PostgreSQL connection using `SELECT 1`. The second checks the seven expected tables, required columns and data types, and RLS flags. Both use read-only transactions and never select student records. A nonzero exit status indicates a failed check.

These tests do not prove that writes, business rules, notifications, or dashboard authentication work. The existing `backend/db.py` self-test performs additional operations, including schema initialization and test writes; review it and use an isolated test database before running it.

## 6. Protect secrets and personal information

```powershell
git check-ignore -v .env .streamlit/secrets.toml data/
git status --short
```

Keep credentials, personal records and local biometric files out of Git. If a credential is exposed, revoke or rotate it and update authorized configurations. RLS is enabled by the application schema, but an owner-level database connection can bypass it. Use limited database roles and stronger authentication before any real deployment. Do not share personal or biometric data in test logs or screenshots.

See [Database schema](DATABASE_SCHEMA.md) and [Troubleshooting](TROUBLESHOOTING.md).
