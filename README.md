<a id="top"></a>

<div align="center">
 
<img src="kubiq-banner.png" alt="KubIQ: See Beyond Your Spending" width="100%">
 
<br/>
 
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="frontend/kubiq-dark_transparent.png">
  <img src="frontend/kubiq-light_transparent.png" alt="KubIQ logo" width="120">
</picture>
 
```text
██╗  ██╗██╗   ██╗██████╗ ██╗ ██████╗ 
██║ ██╔╝██║   ██║██╔══██╗██║██╔═══██╗
█████╔╝ ██║   ██║██████╔╝██║██║   ██║
██╔═██╗ ██║   ██║██╔══██╗██║██║▄▄ ██║
██║  ██╗╚██████╔╝██████╔╝██║╚██████╔╝
╚═╝  ╚═╝ ╚═════╝ ╚═════╝ ╚═╝ ╚══▀▀═╝ 
```
### *See Beyond Your Spending*

**Your transaction alerts, turned into a money story you can actually read.**

`Local-first` · `FastAPI` · `React + Vite` · `SQLite` · `INR`

[📸 Screenshots](#-screenshots) · [✨ Features](#-features) · [🚀 Quick start](#-quick-start) · [🔑 First sign-in](#-first-sign-in-and-profiles) · [📊 Evaluation](#-evaluation) · [🚧 Limitations](#-status-and-limitations)

</div>

---

## 🧭 What is KubIQ?

KubIQ is a local-first personal finance dashboard. It processes synthetic or imported transaction alert emails with a grouped classifier and field extractor, stores transactions in a SQLite database, and shows spending summaries, categories, recurring payments, anomalies, insights, and forecasts. A rule-based chat answers questions about the active profile. The app runs as a FastAPI backend with a React/Vite frontend and a Windows launcher.

> 💡 **The name:** KubIQ = **Kuber** + **IQ**, intelligence about your spending.
>
> 🎓 A Data Science and AI college project, designed for local, single-user use.

It is built for Indian bank and UPI-style alert emails, and for a developer or analyst reviewing one financial profile locally.

```text
              Alert Email    -->    Classify    -->     Extract     -->     Store     -->     Understand
```

**Extract:** amount, date, merchant · **Store:** SQLite · **Understand:** dashboards, chat

- 🏠 **Runs on your machine.** The database stays local.
- 🧾 **Evidence attached.** Insights list the transaction IDs behind them.
- 🕵️ **Spots the odd ones.** Bill increases, new-merchant spikes, double charges.
- 🔮 **Looks ahead.** Forecasts from 1 to 24 months (default 3).
- 💬 **Ask Kubi.** Grounded, rule-based answers about your own profile. No LLM.

---

## 📸 Screenshots

<div align="center">
<img src="Screenshots/Dashboard.png" alt="Dashboard" width="100%">
<br/><sub><b>Dashboard</b></sub>
</div>

### 🧾 Track

<table>
<tr>
<td width="50%" align="center"><img src="Screenshots/Transactions.png" alt="Transactions" width="100%"><br/><sub><b>Transactions</b></sub></td>
<td width="50%" align="center"><img src="Screenshots/Categories.png" alt="Categories" width="100%"><br/><sub><b>Categories</b></sub></td>
</tr>
</table>

### 🧠 Analyse

<table>
<tr>
<td width="50%" align="center"><img src="Screenshots/Recurring.png" alt="Recurring" width="100%"><br/><sub><b>Recurring</b></sub></td>
<td width="50%" align="center"><img src="Screenshots/Anomalies.png" alt="Anomalies" width="100%"><br/><sub><b>Anomalies</b></sub></td>
</tr>
<tr>
<td width="50%" align="center"><img src="Screenshots/Insights.png" alt="Insights" width="100%"><br/><sub><b>Insights</b></sub></td>
<td width="50%" align="center"><img src="Screenshots/Forecast.png" alt="Forecast" width="100%"><br/><sub><b>Forecast</b></sub></td>
</tr>
</table>

### 🛠️ Ask and manage

<table>
<tr>
<td width="50%" align="center"><img src="Screenshots/Kubi_Chat.png" alt="Kubi Chat" width="100%"><br/><sub><b>Kubi Chat</b></sub></td>
<td width="50%" align="center"><img src="Screenshots/Import_Data.png" alt="Import Data" width="100%"><br/><sub><b>Import Data</b></sub></td>
</tr>
<tr>
<td width="50%" align="center"><img src="Screenshots/Model_Evaluation.png" alt="Model Evaluation" width="100%"><br/><sub><b>Model Evaluation</b></sub></td>
<td width="50%" align="center"><img src="Screenshots/Settings.png" alt="Settings" width="100%"><br/><sub><b>Settings</b></sub></td>
</tr>
</table>

---

## ✨ Features

### 🖥️ Dashboard and transactions

| | What you get |
|---|---|
| 📅 **Dashboard** | Month summary, expense chart, recent transactions |
| 🧾 **Transactions** | Filter by date or category, edit category or type, export CSV |
| 🗂️ **Categories** | Spending viewed by category |
| 👥 **Profiles** | Profile selection when more than one exists |

### 🧠 Analytics

| | What you get |
|---|---|
| 🔁 **Recurring** | Recurring payment detection |
| 🚨 **Anomalies** | Modified z-score (MAD), bill increase, new-merchant spike, double charge |
| 💡 **Insights** | Insights with evidence transaction IDs |
| 🔮 **Forecast** | Horizon of 1 to 24 months, default 3 |
| 🧪 **Model Evaluation** | Saved metrics, viewable in the app |

### 📥 Imports and data control

- Load sample transactions or sample emails.
- Review ingestion runs and retry failed emails.
- Delete all data for a profile.
- Back up, verify, and restore the SQLite database from the command line.

### 💬 Chat

Ask Kubi a supported question and the answer is computed from the active profile's data. It covers a fixed set of intents, with no LLM and no dynamic SQL.

### 🌗 Themes

The interface supports light and dark themes through shared CSS variables, including the Chat page and its preview card. Your choice is saved per browser.

### 📧 Gmail import (optional, disabled by default)

Read-only Gmail import needs a Google Cloud OAuth client, a Fernet encryption key, and a sender allowlist or labels. It has not been tested with real credentials.

---

## 🏗️ Architecture

```mermaid
flowchart TD
    L(["🚀 <b>start-kubiq.bat</b>"])
    F["🖥️ <b>Frontend</b><br/>React + Vite :5173"]
    B["⚙️ <b>Backend</b><br/>FastAPI + Uvicorn :8000"]
    P["🧠 <b>Pipelines</b><br/>Email + Analytics"]
    D[("🗄️ <b>SQLite</b>")]

    L --> F
    L --> B
    F -- Bearer session token --> B
    B --> P
    B --> D

    classDef bw fill:#fff,stroke:#000,stroke-width:1.5px,color:#000
    class L,F,B,P,D bw
```

The backend runs database migrations at start-up. The pipelines are imported inside the backend process, not run as separate servers.

**Stack:** Python · FastAPI · Pydantic · SQLite · scikit-learn · pandas · statsmodels · React 18 · React Router · Vite 6 · Tailwind CSS 3 · Recharts

---

## 🗃️ Repository layout

```text
KubIQ/
├── .env.example               # template; copy to .env, fill only what you need
├── .gitignore                 # excludes local-only dirs and files
├── requirements.txt           # authoritative dependency set
├── pytest.ini                 # root test suite: testpaths = tests
├── start-kubiq.bat            # Windows launcher (ports 5173 and 8000)
├── backend/
│   ├── app/                   # FastAPI app, auth, sessions, services, backup
│   ├── migrations/            # 0001–0005 SQL migrations
│   ├── requirements.txt       # component snapshot
│   └── tests/                 # 9 backend test modules
├── frontend/
│   ├── src/                   # pages, components, state, api, auth, styles
│   ├── public/kubi/           # mascot videos served by the app
│   ├── test/                  # node:test suites
│   ├── index.html
│   ├── package.json, package-lock.json
│   ├── vite.config.js, tailwind.config.js, postcss.config.js
│   ├── kubiq-dark_transparent.png     # logo / favicon assets
│   ├── kubiq-favicon_dark.png
│   ├── kubiq-favicon_light.png
│   ├── kubiq-light_transparent.png
│   ├── SETUP_NOTES.txt
│   ├── dist/                  # build output (gitignored, regeneratable)
│   └── node_modules/          # npm dependencies (gitignored)
├── pipeline/
│   ├── shared/contracts.py    # shared data contracts
│   ├── email_processing/
│   │   ├── models/            # e1_v2.pkl, e1.pkl, e1_v2_candidate_complementnb.pkl
│   │   └── src/               # generator, redaction, extraction, classifier, evaluation
│   ├── financial_analytics/
│   │   ├── models/categorise.joblib   # merchant categoriser
│   │   ├── scripts/, src/, tests/
│   │   ├── results/           # pipeline-local metrics
│   │   └── requirements.txt
│   └── notebooks/             # N01–N04, N11 exploration notebooks
├── data/
│   ├── databases/             # runtime SQLite (gitignored; local only)
│   ├── email_processing/
│   │   ├── synthetic/         # stage5_v010_50_final/ = canonical ~50 MB dataset
│   │   │                      # generator 0.10.0, seed 42; referenced by all splits
│   │   ├── default/           # smaller synthetic set (not used by active pipeline)
│   │   └── evaluation_fixtures/       # historical fixtures (gitignored, ~640 MB)
│   ├── financial_analytics/stress_tests/   # cirrus_ledger_v1, v2
│   ├── labels/                # splits_family.csv, splits_merchant.csv, splits_user.csv
│   ├── splits/                # e1_split_v2.csv, e3_split_v1.csv, user_split_v1.csv
│   │                          # + JSON sidecars (source hash, seed, ratios, SHA-256)
│   └── import_samples/        # sample payload + builder/validator scripts
├── results/
│   ├── metrics.json           # authoritative E1_v2 and E2_v2 metrics
│   └── e2_metrics.json
├── tests/                     # 14 root pipeline test modules
├── assets/                    # README banner
└── Screenshots/               # app screenshots
```

---

## 🚀 Quick start

### 1. Prerequisites

| Tool | Verified with | Documented minimum |
|---|---|---|
| 🪟 Windows | 10 / 11 | Windows only for the launcher |
| 🐍 Python | 3.14.7 | Not established |
| 🟩 Node.js | 24.21.0 | 20 |
| 📦 npm | 12.2.3 | 10 |

### 2. Install

From the repository root:

```bat
py -3 -m venv .venv
".venv\Scripts\python.exe" -m pip install -r requirements.txt
cd frontend
npm install
cd ..
```

### 3. Launch

```bat
start-kubiq.bat
```

Use `start-kubiq.bat --no-browser` to skip opening the browser.

The launcher checks the project and pipelines, starts the frontend on port **5173**, generates a random admin token, starts the backend on port **8000** in a separate window, waits for the health check, and prints the token for the sign-in screen.

**Token safety:** the frontend starts first, so the Vite process never receives the admin token. The token is 32 random bytes, is never written to disk, and has no fixed fallback. The launcher also sets `VITE_KUBIQ_DEMO_MODE=false` and points the frontend at `http://127.0.0.1:8000`.

To stop, close the two service windows or press `Ctrl+C` in each. Each new run issues a new token.

> [!NOTE]
> If port 8000 is busy, the launcher refuses to start. If port 5173 is busy, it reuses that dev server and warns you if it is in Preview Mode.

<details>
<summary><b>🔧 Manual start (without the launcher)</b></summary>

<br/>

Backend, from the repository root:

```bat
set KUBIQ_ADMIN_TOKEN=<your-token>
".venv\Scripts\python.exe" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Frontend, in a second terminal:

```bat
cd frontend
npm run dev
```

</details>

---

## 🔑 First sign-in and profiles

> [!IMPORTANT]
> **A fresh database has no profiles, and the UI cannot create one.** Sign-in fails until you create a profile once through the API. This is a current setup limitation.

**Do this once, while the backend is running:**

1. Open `http://127.0.0.1:8000/docs`.
2. Run `POST /api/v1/auth/login` with the admin token the launcher printed.
3. Copy the returned session token (it starts with `fws_`).
4. Create a profile:

```bat
curl -X POST http://127.0.0.1:8000/api/v1/profiles ^
  -H "Authorization: Bearer <fws session token>" ^
  -H "Content-Type: application/json" ^
  -d "{\"name\":\"KubIQ Demo\",\"source_type\":\"synthetic\"}"
```

5. Go back to `http://127.0.0.1:5173` and sign in with the admin token.

The name is only a label. Allowed source types are `synthetic`, `sample`, `mbox`, and `gmail`.

### 🔐 How sign-in works

- The admin token is exchanged for a time-limited server session (default 720 minutes).
- Only the SHA-256 hash of the session token is stored.
- The browser keeps the session in `sessionStorage`. Sign-out revokes it on the server.
- On reload, the session is validated with `GET /api/v1/auth/session` and the profile list is loaded again.
- Outside production, the admin token also works directly as a bearer token by default. This is a local convenience, not a secure multi-user mechanism.

<details>
<summary><b>🩺 Common errors</b></summary>

<br/>

| Symptom | Cause |
|---|---|
| `Invalid credentials` (401) | Wrong or outdated token |
| `This token does not have access to a KubIQ profile` | No profile yet, see the steps above |
| Returned to sign-in | Session expired or revoked |
| Launcher will not start | Port 8000 is already in use |
| Sign-in unavailable | The dev server is in Preview Mode |

</details>

---

## ⚙️ Configuration

The default local run needs no `.env`, because the launcher supplies the admin token. To customise:

```bat
copy .env.example .env
```

Real environment variables set in the operating system override values from `.env`. Frontend variables are read only from `frontend/.env`.

> [!CAUTION]
> Never commit real tokens, keys, or OAuth secrets.

<details>
<summary><b>📋 All configuration variables</b></summary>

<br/>

**Backend (root `.env`)**

| Group | Variables |
|---|---|
| Access | `KUBIQ_ADMIN_TOKEN`, `KUBIQ_PROFILE_TOKENS` (JSON object of token to profile ID), `KUBIQ_ALLOW_STATIC_BEARER`, `KUBIQ_SESSION_TTL_MINUTES` |
| Runtime | `KUBIQ_ENV` (`development`, `test`, `production`), `KUBIQ_DB_PATH`, `KUBIQ_METRICS_PATH` |
| Network | `KUBIQ_CORS_ORIGINS`, `KUBIQ_TRUSTED_PROXIES` |
| Rate limits | `KUBIQ_RATE_LIMIT_ENABLED`, `KUBIQ_RATE_LIMIT_REQUESTS`, `KUBIQ_AUTH_RATE_LIMIT_REQUESTS`, `KUBIQ_RATE_LIMIT_WINDOW_SECONDS` |
| Gmail | `KUBIQ_GMAIL_ENABLED`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `KUBIQ_TOKEN_ENCRYPTION_KEY`, `KUBIQ_GMAIL_SENDER_ALLOWLIST`, `KUBIQ_GMAIL_LABELS`, `KUBIQ_GMAIL_FROM_DATE`, `KUBIQ_GMAIL_MAX_MESSAGES` |

**Frontend (`frontend/.env`)**

| Variable | Purpose |
|---|---|
| `VITE_KUBIQ_API_URL` | Backend address, default `http://127.0.0.1:8000` |
| `VITE_KUBIQ_DEMO_MODE` | `true` turns on Preview Mode |
| `VITE_KUBIQ_ALLOWED_HOSTS` | Allowed hosts for the dev server |

Default database: `data/databases/kubiq.sqlite3`. Default metrics file: `results/metrics.json`. In production, API docs are disabled and CORS origins must be set explicitly.

</details>

### 👀 Preview Mode

Set `VITE_KUBIQ_DEMO_MODE=true` to review the UI with synthetic data held in the browser. Sign-in, imports, profile deletion, and evaluation metrics are not available in this mode.

---

## 🛡️ Data and privacy

- 🔒 The runtime database, its sidecar files, and backups stay local and are excluded from Git. Migrations create an empty database on first start.
- 🚫 No personal transaction or email records are included in the repository.
- ⚠️ Imported and Gmail data is personal financial data. It stays on your machine, so protect it.
- 🗑️ Deleting a profile's data removes its emails, runs, transactions, analytics rows, and sessions, and signs you out.
- 🔑 No API keys, OAuth credentials, or tokens are included. `.env.example` has placeholders only.
- 🧪 The bundled sample payload is synthetic, and it refers to a profile ID that will not exist in a fresh database.

**Back up before you experiment:**

```bat
".venv\Scripts\python.exe" -m backend.app.backup --help
```

The tool offers `create`, `verify`, and `restore`. Do not restore an old database file into a fresh clone.

---

## 📊 Evaluation

> [!WARNING]
> All figures below come from **synthetic data** with grouped splits. No real financial data was used. They are **not** real-world accuracy.

**Email classifier (E1_v2), synthetic test sets**

| Test set | Emails | Macro F1 |
|---|---:|---:|
| Standard | 13,612 | 0.9991 |
| Heavy noise | 2,106 | 0.9941 |

**Field extraction (E2_v2), synthetic standard test set**

| Field | Precision | Recall | Support |
|---|---:|---:|---:|
| Amount | 1.0000 | 0.9832 | 12,412 |
| Date | 1.0000 | 0.9832 | 12,412 |

The active classifier was selected on synthetic validation data only, with a threshold of 0.4. The dataset is version 0.10.0 (seed 42, 50 synthetic users, 40 sender families). The standard test set covers 6 test families. The dataset lives in `data/email_processing/synthetic/stage5_v010_50_final/`.

`results/metrics.json` is the source of these figures. It also holds legacy and empty entries, which are not published as results.

> [!NOTE]
> Loading the classifier raises a scikit-learn `InconsistentVersionWarning`: it was pickled with 1.8.0 and runs on 1.9.1. Predictions still run. This is not yet resolved.

---

## 🔌 API overview

Base path: `/api/v1` · Health: `GET /health` · Docs: `/docs`, `/redoc`, `/openapi.json` (disabled in production)

| Group | Routes |
|---|---|
| 🔐 Auth | `/auth/login`, `/auth/session`, `/auth/logout`, optional `/auth/gmail/*` |
| 👤 Profiles | `GET` and `POST /profiles` (create is admin only), `DELETE /profiles/{id}/data` |
| 🧾 Transactions | `GET /transactions` (filters `from`, `to`, `category`), `PATCH /transactions/{id}`, `GET /export/transactions.csv` |
| 📅 Summary | `GET /summary?month=YYYY-MM` |
| 🧠 Analytics | `/analytics`, `/recurring`, `/anomalies`, `/forecast`, `/insights`, `/independent-insights` |
| 📥 Import | `/import/sample`, `/import/gmail` (gated), `/import/mbox` (not implemented, returns 501), `/ingestion-runs`, `/ingestion-runs/{id}`, `POST /ingestion-runs/{id}/retry` |
| 💬 Chat | `POST /chat/query` |
| 📊 Evaluation | `GET /metrics` |

Protected routes expect `Authorization: Bearer <token>`, and profile-scoped routes also need a `profile_id`. `/health`, `/metrics`, the login route, and the Gmail OAuth callback do not require a session. Errors use the shape `{"error": {"code", "message"}}`. See `/docs` for details.

---

## ✅ Testing

Results recorded on 13 December 2026. Run from the repository root.

| Suite | Command | Result |
|---|---|---|
| Root pipeline | `.venv\Scripts\python.exe -m pytest -q` | 189 passed |
| Backend | `.venv\Scripts\python.exe -m pytest backend/tests -q` | 107 passed, 4,342 warnings |
| Financial analytics | `.venv\Scripts\python.exe -m pytest pipeline/financial_analytics/tests -q` | 88 passed |
| Frontend tests | `cd frontend && npm test` | 74 of 74 passed |
| Frontend build | `cd frontend && npx vite build` | Success |

> [!TIP]
> Run the analytics tests from the root. Running pytest inside `pipeline/financial_analytics` fails with `ModuleNotFoundError`.

---

## 🚧 Status and limitations

KubIQ is a local project. It is **not deployed** and not presented as production-ready.

- 👤 No automatic profile creation, and no profile screen in the UI.
- 🪟 The launcher is Windows only. Manual commands on other systems are unverified.
- 🔑 Single local administrator: no registration, user accounts, or password reset.
- 🧪 Evaluation is synthetic only.
- 💱 Analytics support INR only. Other currencies return 422.
- 💬 Chat is rule-based and answers a fixed set of questions.
- 📧 Gmail import is off by default and untested with real credentials.
- 📦 No Docker, CI, or hosting configuration.


---

[⬆️ Back to top](#top)

</div>