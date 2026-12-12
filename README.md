<<<<<<< HEAD
# GarmentFlow

**A production planning system for garment factories.** Plan orders on a visual drag-and-drop board, record daily production, watch line capacity, and export reports to Excel.

Built by a production planner with 7 years in the RMG industry, who knows how much planning time is lost to scattered Excel sheets and endless follow-ups.

![Python](https://img.shields.io/badge/Python-3.12-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-database-336791) ![PySide6](https://img.shields.io/badge/PySide6-desktop-41cd52)

<!--
Add screenshots here after you take them, for example:
![Planning Board](docs/screenshots/01-planning-board.png)
-->

## Features

- **Planning Board:** a Gantt view with lines as rows and dates as columns. Drag a block to another line or date, and the server checks capacity before saving. Day, week and month zoom, filters by buyer, style, PO, line and date.
- **KPI cards:** total orders, daily target, actual production, production gap and achievement %.
- **Capacity control:** the daily load of all orders on a line can never exceed the line's capacity. Overloaded days turn orange or red.
- **Daily production entry:** pick a date and PO. Gap, achievement % and remaining quantity are calculated live.
- **Production lines:** capacity, today's load, 14-day load, and which styles each line can run.
- **Reports:** daily, weekly, monthly, line-wise, style-wise, and planned vs actual. Every report exports to Excel.
- **Excel import and export:** validated import with a preview. Bad rows and duplicates are listed, and only valid rows are saved.
- **Admin panel:** users and roles, buyers, styles, holidays, system settings, database tools, and an audit trail.
- **Roles:** admin, planner and viewer, enforced on the server.
- Works offline. The frontend uses plain HTML, CSS and JavaScript with no external libraries.

## Tech stack

| Layer | Technology |
|---|---|
| Desktop window | PySide6 (Qt WebEngine) |
| Frontend | HTML, CSS, JavaScript |
| Backend | Python, FastAPI, uvicorn |
| Database | PostgreSQL (psycopg2) |
| Excel | pandas, openpyxl |
| Packaging | PyInstaller (Windows `.exe`) |

## How it works

```
app.py -> reads .env -> connects to PostgreSQL -> creates tables and demo data
   |-> starts FastAPI on 127.0.0.1 (free port)   backend/
   |-> opens the PySide6 window showing the app  desktop/
```

Routes stay thin, and all business rules (capacity checks, calculations, Excel, reports) live in `backend/services/`. The API listens on `127.0.0.1` only.
=======
# GARMENT FLOW

A production planning system for garment factories. See every order, every sewing line and every day's output on one visual schedule, so delays show up before they reach the shipping dock.

Pilot project, built while learning software development, with help from [Claude](https://claude.ai) by Anthropic. All data shown is demo data.

## Features

- Drag-and-drop Gantt planning board with Day / Week / Month zoom
- Capacity guard: daily load vs line capacity (green / orange / red)
- Live KPIs: target, actual, gap and achievement %
- Daily production entry with gap calculated instantly
- 6 reports (daily, weekly, monthly, line, style, planned vs actual)
- Excel import with row-by-row validation, and Excel export
- Roles: Admin, Planner, Viewer
- Runs offline as a Windows desktop app
- Automated tests with pytest

## Tech stack

Python, FastAPI, PostgreSQL, PySide6, HTML / CSS / JavaScript, pandas, openpyxl

## Run it

```bash
pip install -r requirements.txt
copy .env.example .env      # then enter your PostgreSQL password
python app.py
```

Demo login: `admin` / `Admin@12345` (change after first login)

## Demo Video

[![Watch the demo](docs/banner.jpg)](https://youtu.be/FqVqnhJpD1s)

[Watch the demo on YouTube](https://youtu.be/FqVqnhJpD1s)
>>>>>>> 4c3e3b4 (Add professional README with demo video)

## Quick start (Windows 11)

<<<<<<< HEAD
**You need:** Python 3.12 (64-bit, with "Add python.exe to PATH"), and a running PostgreSQL server with an empty database named `planning_db`.

```bash
git clone https://github.com/tamvir-create/garment-flow.git
cd garment-flow

python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
```

Open `.env` and put your PostgreSQL password in `DB_PASSWORD`:

```
DB_HOST=localhost
DB_PORT=5432
DB_NAME=planning_db
DB_USER=postgres
DB_PASSWORD=your_password_here
```

Check the connection, then start the app:

```bash
python app.py --check
python app.py
```

On first start the app creates its own tables (all prefixed `gf_`) and inserts demo data: buyers, styles, lines, users, holidays, 17 orders and about 80 daily records. It never drops your database or touches other tables.

### Demo logins

| Username | Password | Role |
|---|---|---|
| `admin` | `Admin@12345` | Administrator |
| `planner` | `Planner@12345` | Planner |
| `viewer` | `Viewer@12345` | Viewer (read-only) |

These are demo accounts only. Change the passwords after the first login (sidebar > Password).

## Business rules

- **Production gap** = planned quantity - actual quantity.
- **Achievement %** = actual / planned x 100 (0% when planned is 0).
- **Capacity:** the sum of daily targets on a line cannot exceed its daily capacity on any working day.
- **Status:** Completed (produced >= order quantity), Delayed (end date passed or plan ends after delivery date), Running (today is inside the plan dates), otherwise Planned.
- Completed orders cannot be moved, and inactive lines cannot receive orders.
- The weekly off day defaults to Friday and can be changed in Admin > System Settings.

## Excel import

Download the templates from the Excel page or from `templates/`.

- **Plans:** `Buyer, Style No, PO Number, Order Qty, Delivery Date, Production Line, Daily Target, Start Date, End Date` (optional `Notes`)
- **Daily production:** `Production Date, Style No, PO Number, Actual Qty` (optional `Production Line, Planned Qty, Remarks`)

Only `.xlsx` files, up to 10 MB and 5,000 rows.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Tests run on a temporary SQLite file by default, so they never touch your data. They cover calculations, authentication and roles, plan rules and capacity conflicts, drag-and-drop moves, reports, and Excel import and export. To run them against PostgreSQL in a throw-away schema, set `GF_TEST_DB=postgres` first.

## Build a Windows .exe

```bash
pip install -r requirements-dev.txt
pyinstaller garment_flow.spec --noconfirm
```

The result is `dist\GarmentFlow\GarmentFlow.exe`. Copy your `.env` next to it before running.

## Project structure

```
GarmentFlow/
├── app.py            launcher
├── backend/          FastAPI app: core, api, routes, services
├── database/         schema, migrations, seed data, init_db
├── desktop/          PySide6 window
├── frontend/         HTML, CSS, JavaScript
├── templates/        Excel import templates
├── tests/            automated tests
└── tools/            helper scripts
```

## Security

- Passwords are hashed with PBKDF2-HMAC-SHA256 (salted, 600,000 iterations). Five wrong passwords lock an account for 5 minutes.
- Sessions use an `HttpOnly`, `SameSite=Strict` cookie, and only the token's hash is stored.
- State-changing requests need a CSRF header, and every endpoint checks the user's role on the server.
- All SQL is parameterized, UI text is escaped, and a strict Content-Security-Policy is set.
- The real `.env` is excluded by `.gitignore`. Never commit it.

## Author

**Tamvirul Islam** | RMG production planner, learning AI chatbot development and automation

[GitHub](https://github.com/tamvir-create) | [LinkedIn](https://www.linkedin.com/in/tamvirul-islam-nahid/) | [Portfolio](https://tamvir-create.github.io)
=======
Developed by **Md. Tamvirul Islam** · Built with Claude
>>>>>>> 4c3e3b4 (Add professional README with demo video)
