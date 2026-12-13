# KubIQ | See Beyond Your Spending

**KubIQ** is a local-first personal finance dashboard. It processes synthetic or imported transaction alert emails with a grouped classifier and field extractor, stores transactions in a SQLite database, and shows spending summaries, categories, recurring payments, anomalies, insights, and forecasts. A rule-based chat answers questions about the active profile. The app runs as a FastAPI backend with a React/Vite frontend and a Windows launcher.

## What is KubIQ?

KubIQ = Kuber + IQ. It is a personal finance workspace for reviewing transactions, categories, recurring payments, anomalies, insights, and forecasts. The name reflects the project's goal: giving users intelligence (`IQ`) about their spending (`Kuber`). This is a Data Science and AI college project — all evaluation metrics come from synthetic data, and the app is designed for local, single-user use.

## Features

- **Dashboard and transactions**: Month summary, expense chart, recent transactions, filter by date/category, edit category or type, export CSV
- **Categories view**: Organized spending by merchant/category
- **Recurring payment detection**: Identifies recurring payment series
- **Anomaly detection**: Modified z-score (MAD), bill increase, new-merchant spike, double charge
- **Insights list**: Evidence-based insights with transaction IDs
- **Forecast**: Horizon 1–24 months (default 3), for predicted spending trends
- **Import Data**: Load sample transactions or sample emails, view ingestion runs, retry failed emails, delete profile data
- **Model Evaluation page**: Reads saved metrics from `/api/v1/metrics`
- **Chat**: Rule-based, profile-scoped answers, no LLM and no dynamic SQL
- **Light and dark theme**: Saved per browser, including the Chat page and its preview card
- **Optional Gmail read-only import**: Disabled by default; requires Google Cloud OAuth setup

> ⚠️ Gmail import is optional and disabled by default. It requires a Google Cloud OAuth client, a Fernet encryption key, and a sender allowlist or labels. It was not tested with real credentials.

## Architecture

1. `start-kubiq.bat` starts the Vite dev server on `http://127.0.0.1:5173`, then generates a random admin token and starts Uvicorn on `http://127.0.0.1:8000`.
2. The React app signs in with the token, receives an `fws_` session token, and calls the API with it as `Bearer`.
3. The FastAPI backend runs database migrations at start-up and serves the API. The pipelines (email processing, financial analytics) are Python packages imported inside the backend process.
4. No container files, reverse proxy configuration, or cloud deployment configuration exist.

## Repository layout

```text
KubIQ/
├── .env.example              # template; copy to .env and fill only what you need
├── .gitignore               # excludes local-only dirs and files
├── requirements.txt          # authoritative dependency set
├── pytest.ini               # root test suite: testpaths = tests
├── start-kubiq.bat           # Windows launcher (ports 5173 and 8000)
├── Prepare_KubIQ_README_Brief.md   # internal prep file; not published
├── audit_report.md           # internal audit file; not published
├── backend/
│   ├── app/                 # FastAPI app, auth, sessions, services, backup
│   ├── migrations/          # 0001–0005 SQL migrations
│   ├── requirements.txt     # component snapshot
│   └── tests/               # 9 backend test modules
├── frontend/
│   ├── src/                 # React app: pages, components, state, api, auth, styles
│   ├── public/kubi/         # mascot videos served by the app
│   ├── test/                # node:test suites
│   ├── index.html
│   ├── package.json, package-lock.json
│   ├── vite.config.js, tailwind.config.js, postcss.config.js
│   ├── kubiq-dark_transparent.png   # logo / favicon assets
│   ├── kubiq-favicon_dark.png
│   ├── kubiq-favicon_light.png
│   ├── kubiq-light_transparent.png
│   ├── SETUP_NOTES.txt
│   ├── dist/                # build output (gitignored, regeneratable)
│   └── node_modules/        # npm dependencies (gitignored)
├── pipeline/
│   ├── shared/contracts.py  # shared data contracts
│   ├── email_processing/
│   │   ├── models/          # e1_v2.pkl, e1.pkl, e1_v2_candidate_complementnb.pkl
│   │   └── src/             # generator, redaction, extraction, classifier, evaluation
│   ├── financial_analytics/
│   │   ├── models/categorise.joblib   # merchant categoriser
│   │   ├── scripts/, src/, tests/
│   │   └── results/           # pipeline-local metrics
│   │   └── requirements.txt
│   └── notebooks/           # N01–N04, N11 exploration notebooks
├── data/
│   ├── databases/           # runtime SQLite (gitignored; local only)
│   ├── email_processing/
│   │   ├── synthetic/       # stage5_v010_50_final/ = canonical ~50 MB dataset
│   │   │                   # generator 0.10.0, seed 42; referenced by all splits
│   │   ├── default/         # smaller synthetic set (not used by active pipeline)
│   │   └── evaluation_fixtures/  # historical fixtures (gitignored, ~640 MB)
│   ├── financial_analytics/stress_tests/   # cirrus_ledger_v1, v2
│   ├── labels/              # splits_family.csv, splits_merchant.csv, splits_user.csv
│   ├── splits/              # e1_split_v2.csv, e3_split_v1.csv, user_split_v1.csv
│   │   └── JSON sidecars (source hash, seed, ratios, manifest SHA-256)
│   └── import_samples/      # sample payload + builder/validator scripts
├── results/
│   └── metrics.json         # authoritative: E1_v2 macro_f1 0.9990847212461131;
│                             # E2_v2 extraction precision 1.0 recall 0.9831614566548501
│   └── e2_metrics.json
├── tests/                   # 14 root pipeline test modules
└── Screenshots/             # app screenshots (see Privacy section)
```

## Prerequisites (Windows)

- Windows 10/11
- Python 3.14.7 (verified); other versions unconfirmed
- Node.js >= 20.0.0, npm >= 10.0.0

**From the repository root:**

```bat
py -3 -m venv .venv
".venv\Scripts\python.exe" -m pip install -r requirements.txt
cd frontend
npm install
cd ..
```

> The venv and pip commands are derived from the launcher's own failure message. npm install was not executed in this audit, but `node_modules` and `package-lock.json` already exist.

## Installation

1. Create a virtual environment and install dependencies:

```bat
py -3 -m venv .venv
".venv\Scripts\python.exe" -m pip install -r requirements.txt
```

2. Install frontend dependencies:

```bat
cd frontend
npm install
cd ..
```

3. Copy the environment template and adjust if needed:

```bat
copy .env.example .env
```

The `.env.example` contains placeholder-only variable names. Real environment variables set in the operating system override the loaded values. The `start-kubiq.bat` supplies the admin token by itself, so a local `.env` is optional for the default run.

**Backend variables** (names verified in `backend/app/config.py` and `.env.example`):
`KUBIQ_ADMIN_TOKEN`, `KUBIQ_PROFILE_TOKENS` (JSON object of token to profile ID), `KUBIQ_DB_PATH`, `KUBIQ_METRICS_PATH`, `KUBIQ_ENV` (`development`|`test`|`production`, default `development`), `KUBIQ_CORS_ORIGINS`, `KUBIQ_TRUSTED_PROXIES`, `KUBIQ_SESSION_TTL_MINUTES` (default 720), `KUBIQ_ALLOW_STATIC_BEARER`, `KUBIQ_RATE_LIMIT_ENABLED`, `KUBIQ_RATE_LIMIT_REQUESTS`, `KUBIQ_AUTH_RATE_LIMIT_REQUESTS`, `KUBIQ_RATE_LIMIT_WINDOW_SECONDS`.

**Frontend variables**, read by Vite **only from `frontend/.env`**:
`VITE_KUBIQ_API_URL` (default `http://127.0.0.1:8000`), `VITE_KUBIQ_DEMO_MODE` (`"true"` = Preview Mode), `VITE_KUBIQ_ALLOWED_HOSTS`.

> ⚠️ **Do not commit a real `.env`**. `.env` and `.env.*` are gitignored. The template `.env.example` has placeholders only.

## Running KubIQ

### Using the launcher (recommended)

From the repository root:

```bat
start-kubiq.bat
```

This:
1. Checks that `backend/app/main.py`, `frontend/package.json`, and `.venv\\Scripts\\python.exe` exist.
2. Imports the classifier, extractor, adapter, and analytics service to prove the pipeline loads.
3. Refuses to start if port 8000 is busy; if port 5173 is busy it reuses that dev server and warns if it is in Preview Mode.
4. Starts the frontend first, so the Vite process never receives the admin token. It sets `VITE_KUBIQ_DEMO_MODE=false` and `VITE_KUBIQ_API_URL=http://127.0.0.1:8000`.
5. Generates a 32-byte random admin token (43 URL-safe characters) with PowerShell. It never falls back to a fixed token and never writes the token to disk.
6. Starts `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000` in a separate window with `KUBIQ_ADMIN_TOKEN` set.
7. Waits for `/health`, opens `http://127.0.0.1:5173/`, and prints the token to paste into the sign-in screen.

Options: `start-kubiq.bat --no-browser`. To stop, close the two service windows or press Ctrl+C in each. A new run issues a new token.

### Manual alternative

```bat
set KUBIQ_ADMIN_TOKEN=<your-token>
".venv\Scripts\python.exe" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

And in `frontend`: `npm run dev`. Show this as the non-launcher path, not as the main path.

## First sign-in and profiles

1. User pastes the admin token on the sign-in screen.
2. `POST /api/v1/auth/login` exchanges it for an `fws_` session token with an absolute expiry (default 720 minutes). Only the SHA-256 hash of the session token is stored in SQLite.
3. The frontend keeps the session token in `sessionStorage` and attaches it as `Bearer`.
4. On reload it validates the session with `GET /api/v1/auth/session`, then reloads the profile list. Expiry or revocation returns the user to sign-in.
5. Sign-out calls `POST /api/v1/auth/logout`, which revokes the session row, and clears local storage.

### ⚠️ Fresh-database profile limitation (current setup caveat)

A fresh database has **no profiles**. The UI cannot create one automatically. Sign-in then fails with "This token does not have access to a KubIQ profile" until a profile is created through the API:

```bat
curl -X POST http://127.0.0.1:8000/api/v1/profiles
  -H "Authorization: Bearer <fws session token>"
  -H "Content-Type: application/json"
  -d "{"name":"KubIQ Demo","source_type":"synthetic"}"
```

This returned `{"id":1,"name":"KubIQ Demo","source_type":"synthetic",...}`. The profile then appeared in `GET /api/v1/profiles`. The name is only a label; the code does not reserve "KubIQ Demo". Source types allowed: `synthetic`, `sample`, `mbox`, `gmail`.

> ⚠️ **This is a current setup limitation**: the code does not automatically create a default profile. One profile must be created through the API before the dashboard shows data. After the owner decides on automatic profile creation, this step may be automated in a future version.

## Data and privacy

- **Synthetic dataset**: All reported metrics come from synthetic data (`data/email_processing/synthetic/stage5_v010_50_final/`, generator 0.10.0, seed 42). `real_data` is null for all counts. No real financial data was used for evaluation.
- **Runtime database**: The working SQLite database (`data/databases/kubiq.sqlite3`) and its sidecars (`*-wal`, `*-shm`, `*-journal`) stay local and are not published. Migrations recreate an **empty** database on first start.
- **No personal records in the repository**: The repository contains only source code, models, synthetic datasets, and evaluation metrics. No personal transaction or email records are included.
- **Imported or Gmail data**: Personal financial data stays on the user's machine. Deleting a profile via the app removes its emails, runs, transactions, analytics rows, and sessions.
- **Backup tool**: `python -m backend.app.backup {create,verify,restore}` is a local safety step. Never restore an old database file into a fresh clone.
- **Sample payload**: `data/import_samples/sample_import_payload.json` is a synthetic sample and refers to a profile ID that will not exist in a fresh database.

## Evaluation

**Authoritative source**: `results/metrics.json`

- `E1_v2.synthetic_test.standard_test`: macro F1 **0.9990847212461131**, support `[1200, 12412]` (13,612 emails), 6 test families.
- `E2_v2.synthetic_test.standard`: amount extraction precision **1.0**, recall **0.9831614566548501**, support 12,412; date extraction identical.

> ⚠️ **Synthetic-only caveat**: All metrics come from synthetic data with grouped splits (`data/email_processing/synthetic/stage5_v010_50_final/`). `real_data` is null for all counts. There is **no real-world evaluation**. Do not describe these numbers as real-world accuracy.

> ⚠️ **scikit-learn version mismatch**: Artifacts were pickled with scikit-learn **1.8.0** and the environment runs **1.9.1**. Prediction still runs successfully (the classifier was called successfully during this audit). The warning is disclosed without claiming it is resolved or suppressed.

> ⚠️ **Legacy entries**: `results/metrics.json` also contains legacy entries (E1 macro_f1 0.5, E3–E10 `null`). These are not published as results.

## API overview

- **Base path**: `/api/v1`
- **Health**: `GET /health` → `{"status":"ok"}`
- **Interactive docs**: `/docs` (Swagger), `/redoc` (ReDoc), `/openapi.json`; disabled when `KUBIQ_ENV=production`.
- **Auth**: `POST /auth/login`, `GET /auth/session`, `POST /auth/logout`; optional Gmail endpoints under `/auth/gmail/*`. All profile-scoped routes require `Authorization: Bearer <session token>` and a `profile_id`.
- **Profiles**: `GET /profiles`, `POST /profiles` (admin only), `DELETE /profiles/{id}/data`.
- **Transactions**: `GET /transactions` (filters `from`, `to`, `category`), `PATCH /transactions/{id}`, `GET /export/transactions.csv`.
- **Summary**: `GET /summary?month=YYYY-MM`.
- **Analytics**: `GET /analytics`, `/recurring`, `/anomalies`, `/forecast`, `/insights`, `/independent-insights`.
- **Import and ingestion**: `POST /import/sample`, `POST /import/gmail` (gated), `POST /import/mbox` (returns 501), `GET /ingestion-runs`, `GET /ingestion-runs/{id}`, `POST /ingestion-runs/{id}/retry`.
- **Chat**: `POST /chat/query`.
- **Evaluation**: `GET /metrics` (no authentication required; returns saved metrics).

> ⚠️ Every route except `/health`, `/metrics`, and the Gmail OAuth callback requires `Authorization: Bearer <session token>`.

## Testing

All test runs from the repository root (December 13, 2026):

| Check | Command | Result |
|---|---|---|
| Root pipeline tests | `.venv\Scripts\python.exe -m pytest -q` | **189 passed** in 23.30 s |
| Backend tests | `.venv\Scripts\python.exe -m pytest backend/tests -q` | **107 passed** in 11.34 s, 4,342 warnings |
| Financial analytics tests | `.venv\Scripts\python.exe -m pytest pipeline/financial_analytics/tests -q` | **88 passed** in 5.41 s |
| Frontend tests | `cd frontend && npm test` | **74 tests, 74 pass, 0 fail** |
| Frontend build | `cd frontend && npx vite build` | **success**, 6.77 s |

> ⚠️ **Important**: Running pytest from inside `pipeline/financial_analytics` fails with `ModuleNotFoundError: No module named 'pipeline'`. Run it from the repository root with the explicit test path.

## Project status and limitations

1. **No automatic profile**: A fresh database has no profiles; one must be created through the API before the dashboard shows data.
2. **Windows-only launcher**: `start-kubiq.bat` needs `cmd.exe` and PowerShell. Manual commands work elsewhere in principle, but were not verified.
3. **Single local administrator**: One long-lived token, server-side sessions, no user accounts, no password reset, no OAuth sign-in for users.
4. **Synthetic-only evaluation**: All saved metrics come from synthetic data. `real_data` is null.
5. **scikit-learn version mismatch warning**: Artifacts pickled with 1.8.0, running 1.9.1. Prediction still runs.
6. **Optional Gmail**: Disabled by default. Needs Google Cloud OAuth client, Fernet key, and sender allowlist/labels. Not tested with real credentials.
7. **INR only for analytics**: Unsupported currencies return 422.
8. **Chat is rule-based**: Answers a fixed set of intents about the active profile, with no LLM and no free-form SQL.
9. **Preview Mode is demo-only**: Uses bundled synthetic data in the browser; sign-in, imports, deletion, and metrics are unavailable.
10. **No licence decision**: No `LICENSE` file exists; owner must choose one before public release.
11. **No deployment evidence**: No Docker, CI, or hosting configuration exists.
12. **No screenshots in repository**: Screenshots are available locally in `Screenshots/` but are not committed to Git.

> ⚠️ **The published evaluation dataset is synthetic**. Do not claim real Gmail or real-user financial data validation unless proven by the repository.

## Licence

No licence file exists in the repository. The owner must choose a licence before public release.

## Screenshots

![Dashboard](Screenshots/Dashboard.png)
![Transactions](Screenshots/Transactions.png)
![Categories](Screenshots/Categories.png)
![Recurring](Screenshots/Recurring.png)
![Anomalies](Screenshots/Anomalies.png)
![Insights](Screenshots/Insights.png)
![Forecast](Screenshots/Forecast.png)
![Model Evaluation](Screenshots/Model_Evaluation.png)
![Import Data](Screenshots/Import_Data.png)
![Settings](Screenshots/Settings.png)
![Kubi Chat](Screenshots/Kubi_Chat.png)

*Images show the local application interface. They do not expose personal information, real financial data, email addresses, or credentials.*

## Privacy and security

- The runtime database, its sidecars, and backups stay local and are not published.
- No API keys, OAuth credentials, tokens, or real user data are included in the repository.
- `.env.example` contains placeholders only. Copy to `.env` and fill only what you need.
- Imported or Gmail data is personal financial data and stays on the user's machine.
- Deleting a profile via the app removes its data cascades and signs the user out.
- The backup tool is a local safety step; never restore an old database file into a fresh clone.

---
*KubIQ — local-first personal finance dashboard. See Beyond Your Spending.*