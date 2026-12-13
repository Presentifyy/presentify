# Presentify — Database and dependency troubleshooting

Use fictional test data. Do not paste connection strings, SMTP passwords, student records or biometric files into issue reports. The following checks are intended for the team's development environment.

## 1. Database connectivity

Run `python scripts/test_supabase.py` from the project root with the virtual environment active.

| Symptom | What to check |
| --- | --- |
| `DATABASE_URL` missing | Confirm the root `.env` exists and contains the connection variable. |
| Password authentication failed | Check the database password, project reference, and URL encoding. |
| Connection timeout | Check internet access, project state and the pooler hostname. |
| IPv6/network unreachable | Confirm the Session pooler URI is being used on an IPv4 network. |
| `ModuleNotFoundError: psycopg2` | Install `psycopg2-binary` in the active environment. |
| Application writes to local SQLite | Check `DB_BACKEND=postgres` in the backend configuration. |

The connection script deliberately suppresses raw exception details to avoid leaking credentials. Inspect errors locally if more detail is required.

## 2. Schema differences

Run:

```powershell
python scripts/verify_schema.py
```

Missing tables, missing required columns, mismatched types or disabled RLS will be reported. The script does not apply migrations. Review `sql/schema_postgres.sql` and `backend/db.py` with the team before changing the shared database.

An earlier checkout used a different PostgreSQL schema filename. The current adapter expects `sql/schema_postgres.sql`. Pull the current approved branch before making a local rename; avoid introducing duplicate schema files.

For older installations, the current email-based application expects `students.email` and `alerts.sent_email`. Legacy Telegram fields are not part of the current canonical schema. Do not automatically drop legacy columns: review data-retention requirements and dependencies first.

## 3. Streamlit table rendering: PyArrow and NumPy

During local testing on Windows with Python 3.11, the dashboard launched and some pages loaded, but table views failed with an import error stating that the installed PyArrow required NumPy 2.0 or newer. The environment had NumPy 1.26.4 and PyArrow 26.0.1. A successful `pip check` had not detected this runtime import error.

Check actual imports:

```powershell
python -m pip check
python -c "import numpy, pandas; print(numpy.__version__, pandas.__version__)"
python -c "import pyarrow; print(pyarrow.__version__)"
```

If the same incompatibility occurs, stop Streamlit and other Python processes using the environment. In the legacy NumPy 1.26.4 environment, one candidate fix is to install PyArrow 20.0.0 without upgrading NumPy:

```powershell
python -m pip install "pyarrow==20.0.0" "numpy==1.26.4"
```

This candidate must be tested on the target machine; it is not a verified lockfile for every Python/Pandas/Streamlit combination. For new environments, prefer the team's supported Python version and a jointly compatible dependency set. See [PyArrow 20 installation documentation](https://arrow.apache.org/docs/20.0/python/install.html).

Validate using a fictional data frame:

```powershell
python -c "import pandas as pd, pyarrow as pa; print(pa.Table.from_pandas(pd.DataFrame({'Label':['Demo']})))"
python -m pip check
```

If conversion still fails, report the versions and redacted traceback. Do not blindly upgrade NumPy in a working backend environment. A separate dashboard virtual environment may avoid conflicting dependency needs.

## 4. Dashboard authentication and connection

If the local dashboard reports an unconfigured admin password, confirm `.streamlit/secrets.toml` is located relative to the directory from which Streamlit was launched. Check that `ADMIN_PASSWORD` and `DATABASE_URL` are set without printing them. Deployed applications use their own server-side secrets; local file changes do not update cloud settings.

If a local dashboard connects but a deployed dashboard does not, ask the deployment owner to verify its configuration privately. Never publish secrets to fix authentication problems.

## 5. Git hygiene

Before committing, inspect:

```powershell
git status --short
git check-ignore -v .env .streamlit/secrets.toml data/ .venv/
git diff --cached --stat
```

Ignored files that were previously tracked are not automatically untracked. If a secret has been committed, coordinate removal and credential rotation with the team. Do not use force-pushes or rewrite shared history without agreement.

## 6. Reporting a reproducible issue

Include the operating system, Python version, commit ID (`git rev-parse --short HEAD`), exact failing command, redacted error, and whether the issue occurred in an isolated database or the shared prototype. Avoid screenshots or logs containing personal information.
