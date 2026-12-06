# Data Analyser

A self-hosted web app for analysing data. You upload a spreadsheet or data file, and the app profiles it. It then selects the analyses that suit the data and fills a dark enterprise dashboard with the results. All KPIs, charts, anomalies, forecasts, models and assistant answers come from the uploaded file. Nothing is hard-coded.

* **Backend:** Python 3.11+, FastAPI, pandas, scikit-learn, statsmodels, LightGBM/XGBoost, Optuna, SciPy/HiGHS and SQLite.
* **Frontend:** React 18, TypeScript, Vite and ECharts.
* **Uploads:** `.xlsx .xls .xlsm .csv .tsv .ods .json`, up to **100 MB**. The limit is enforced in the browser and while the file streams to the server.

---

## 0. Quick look: double-click `Data-Analyser-Demo.html`

`Data-Analyser-Demo.html` is a self-contained **offline demo**. Open it in any browser; you don't need to install anything.

* Sign in with any email and password.
* It contains four sample datasets: electrical PDU, sales, HR and financial statements. The real engine analysed them beforehand, so every number you see came from the Python engine.
* You can explore every page, switch datasets and date ranges, use the pre-computed assistant questions, and see the forecasts and ML results.
* Uploading your own file, asking free-form questions, retraining models and exports all need the server. The demo tells you when you try one of these.

`frontend/index.html` is only the source template for the build. Opening it directly shows a blank page.

**Running the full app with your own files:** double-click `start-windows.bat` (Windows) or run `./start-mac-linux.sh` (macOS/Linux). The first run installs everything. After that the app opens at <http://localhost:8000>. You need Python 3.11+ and Node.js 18+.

To rebuild the demo: start the server, run `python tests/record_demo.py`, then run `npm run build:demo` in `frontend/`. The demo is written to `demo-build/index.html`.

## 1. Run locally (manual steps)

```bash
# backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# frontend (build once; FastAPI serves the built app)
cd ../frontend
npm ci
npm run build

# start
cd ../backend
DA_DEV_EXPOSE_RESET_LINK=true uvicorn app.main:app --port 8000
```

Open <http://localhost:8000>, create an account and upload a file. Sample files are in `samples/`. Run `python samples/generate_samples.py` to regenerate them.

**Frontend hot-reload during development:** run `npm run dev` in `frontend/`, which starts the app on :5173. Vite forwards `/api` requests to :8000.

`DA_DEV_EXPOSE_RESET_LINK=true` shows the password-reset link on screen. This is only for local development without SMTP. Never enable it in production.

## 2. Deploy

```bash
docker build -t data-analyser .
docker run -d -p 8000:8000 -v analyser-data:/data \
  -e DA_JWT_SECRET="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')" \
  -e DA_COOKIE_SECURE=true -e DA_APP_URL=https://analyser.example.com \
  -e DA_SMTP_HOST=... -e DA_SMTP_USER=... -e DA_SMTP_PASSWORD=... -e DA_SMTP_FROM=... \
  data-analyser
```

Put it behind an HTTPS reverse proxy (nginx, Caddy, or a cloud load balancer), and set the proxy's request body limit to at least 101 MB, for example `client_max_body_size 101m;`. Run **one worker process**: analysis jobs and caches live in-process. To scale out, run more containers with sticky sessions, or move jobs to a queue.

All settings are listed in `.env.example`. The main ones are:

| Variable | Purpose |
|---|---|
| `DA_JWT_SECRET` | Signing key for session tokens. **Set this in production.** If it is unset, the app generates one and stores it in the data directory. |
| `DA_COOKIE_SECURE` | Set to `true` behind HTTPS. |
| `DA_DATA_DIR` | Location of the SQLite database and uploaded files. Mount a volume here. |
| `DA_DATASET_TTL_DAYS` / `DA_MAX_DATASETS` | Retention: datasets are deleted after this many days, and each user can keep at most this many. |
| `DA_SMTP_*`, `DA_APP_URL` | Password-reset email. Without SMTP, the reset link is written to the server log. |
| `ANTHROPIC_API_KEY` | Optional. Lets the assistant phrase its answers in natural language. See §5. |
| `DA_ALLOWED_ORIGINS` | Only needed if the frontend is hosted on a different origin. |

## 3. Authentication and security

Authentication is self-hosted. I chose this over Supabase or Auth0 so the app runs with no third-party account and keeps user records in the same deployment as the data. You can replace it later with an OIDC provider by changing `app/auth.py`.

* **Passwords:**
  * Hashed with Argon2id.
  * Must have 8+ characters including upper case, lower case, a digit and a symbol, checked on both client and server.
  * Login always takes the same time whether or not the email exists, so it doesn't reveal which accounts exist.
* **Sessions:**
  * Signed JWTs in an `HttpOnly`, `SameSite=Strict` cookie, with `Secure` set when configured.
  * "Remember me" extends the session lifetime.
  * Each user has a `token_version`, so "Sign out of all devices", a password change and a password reset all revoke existing sessions.
* **Password reset:**
  * Uses a random single-use token that expires after 30 minutes. Only its SHA-256 hash is stored.
  * The response is identical whether or not the email exists.
* **Other protections:**
  * Rate limiting on login, signup and forgot-password.
  * A custom header on every state-changing request guards against CSRF.
  * CSP, `X-Frame-Options`, `nosniff` and referrer-policy headers are set.
* **Uploads:**
  * Extension allow-list.
  * The file's content is checked against its type, so a PDF renamed to `.csv` is rejected.
  * The size is enforced while the file streams in.
  * Files are stored under a random name in a folder for each user, and every dataset request checks ownership.

## 4. Analysis engine (backend/app/engine)

| Stage | What it does |
|---|---|
| `profile.py` | Detects header rows. Infers column types: numeric (including currency, %, `(neg)` and thousands separators), datetime, boolean, identifier, categorical and text. Detects units and whether a measure is additive. Produces data-quality checks and a quality score. |
| `analyze.py` | Ranks measures and categories, then builds the 5 KPI cards, trend panel, distribution, key metrics, comparison, multi-metric panel and summary. Additive measures are summed; intensive measures such as %, temperature or price are averaged. Each KPI's delta compares against the previous period, or the first half of the data when no range is selected. |
| `timeseries.py` | Infers frequency and aggregates by period. Tests for trend (Mann-Kendall with Theil-Sen slope) and seasonality (ACF). Forecasting compares naive, seasonal naive, drift, moving average, SES, Holt (damped), Holt-Winters, ARIMA, SARIMA and LightGBM-lag models using **rolling-origin validation**. The model with the lowest out-of-sample MASE is selected. Prediction intervals at 80% and 95% are calibrated from walk-forward errors, and their measured coverage is reported. If the data is too short or irregular, no forecast is produced. |
| `anomaly.py` | Robust z-score (median/MAD) combined with Tukey's 3×IQR fence. Rolling-median residuals for values over time. A multivariate consensus where Isolation Forest, LOF and PCA reconstruction error must agree at least 2 of 3. Thresholds for domain limits such as %>100. Duplicates and missing-value alerts. Every item includes the expected value, the deviation and a plain-English explanation. |
| `multivariate.py` | Pearson, Spearman and Kendall correlations with p-values, PCA, mutual information, and K-means with k chosen by silhouette score. |
| `ml.py` | Suggests a target column and detects whether the task is regression or classification. Guards against leakage by dropping identifiers, free text and near-copies of the target (\|r\|>0.995). Uses a chronological split for time-ordered data. Compares 6–9 models by cross-validation on the development split and reports metrics on a held-out test set next to a naive baseline. Also produces a conformal prediction interval, an overfitting check, permutation importance and partial dependence. Optuna tuning is optional. |
| `optimize.py` | LP/MILP via SciPy's HiGHS. The result states "optimal" only when the solver proves it. Where the data supports it, a resource-allocation problem is derived automatically, with its assumptions stated. |

## 5. AI Data Assistant and privacy

The assistant answers from engine outputs. A deterministic intent engine handles summaries, rankings, statistics with filters, trends, forecasts, correlations, anomalies, KPI explanations and recommendations. It runs only computed results, so it cannot invent numbers.

If `ANTHROPIC_API_KEY` is set **and** the user turns on consent in Settings, a language model rephrases the answers. It receives only aggregated context and tool results: column names, statistics and computed answers, never the raw file. Consent is off by default.

Uploaded files are processed on **this server**, not in the browser. The upload dialog and the Settings page both say so.

## 6. Tests

```bash
cd backend && DA_SIGNUP_LIMIT_PER_HOUR=1000 uvicorn app.main:app --port 8000 &
python tests/api_test.py                     # 63 end-to-end checks
node tests/ui_shot.js electrical_pdu.csv out.png   # Playwright screenshot of the dashboard
```

`api_test.py` covers the following, using the sample files:

* **Uploads:** the 100 MB limit, invalid and disguised files, multi-sheet Excel with title rows, $-formatted CSV with dd/mm dates, numeric-only, categorical-only and single-column files.
* **Analysis:** date ranges, forecasting, ML, optimisation and every export.
* **Auth:** signup, login, logout, password reset, session revocation, CSRF, and isolation between users.

## 7. Project layout

```
backend/app/        FastAPI app: main.py (routes), auth.py, service.py (storage/jobs), parsing.py, reports.py, assistant.py
backend/app/engine/ profile, analyze, timeseries, anomaly, multivariate, ml, optimize, format
frontend/src/       React app: pages/ (Dashboard, Analytics, Trends, Group Analysis, Alerts, Reports, Forecasting, Settings, Auth)
samples/            generator + sample datasets
tests/              API and UI tests
```

## 8. Private company desktop app

The `desktop/` folder wraps the app in an Electron window. The engine runs on **127.0.0.1 only**, so nothing is exposed to the network. All uploaded files, results and accounts are stored in the **user's own OS profile folder** (Windows `%APPDATA%\Data Analyser\data`, macOS `~/Library/Application Support/Data Analyser/data`). Nothing is uploaded to a server, and nothing is written to the repository.

* **Restrict to your company:** set `DA_ALLOWED_EMAIL_DOMAINS=yourcompany.com` (comma-separated for several) so only those email addresses can create an account, or `DA_SIGNUP_ENABLED=false` to close registration.
* **Build installers:** push to a **private** GitHub repository, then run *Actions → Build desktop installers*. It produces a Windows `.exe`, a macOS `.dmg` and a Linux `.AppImage`. Share them only inside the company. Signing and notarisation are not set up.
* **Git safety:** `.gitignore` excludes data files (`csv, xlsx, ...`), databases, `var/`, `.env` and build output.
