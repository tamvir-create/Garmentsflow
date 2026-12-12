# GARMENT FLOW – Production Planning System

A Windows 11 desktop application for planning garment production: a visual **Planning Board** (Gantt with drag-and-drop), daily production entry, line capacity monitoring, reports, Excel import/export and an Admin Panel.

| Layer | Technology |
|---|---|
| Desktop window | **PySide6 + Qt WebEngine** (`desktop/window.py`) |
| Frontend | **HTML, CSS, JavaScript** (`frontend/`, no external libraries, works offline) |
| Backend | **Python + FastAPI**, served by uvicorn in a background thread |
| Database | **PostgreSQL** (your local server, database `planning_db`) |
| Excel | **pandas + openpyxl** |
| Launcher | `app.py` (project root) |

No Docker is needed. Everything starts from one file: `app.py`.

---

## 1. How it works (architecture)

```
 app.py ──► reads .env ──► connects to PostgreSQL ──► creates tables / demo data
   │
   ├──► starts FastAPI (uvicorn) on 127.0.0.1:<free port>   (backend/)
   │         /api/*  → backend/api/dispatcher.py → backend/routes/* → backend/services/* → PostgreSQL
   │         /ui/*   → frontend/ (HTML, CSS, JS)
   │
   └──► opens the PySide6 window (Qt WebEngine) showing http://127.0.0.1:<port>/
        on exit: stops the backend and closes database connections
```

* **routes** (`backend/routes/`) – thin handlers: read the request, call a service.
* **services** (`backend/services/`) – all business rules (capacity checks, calculations, Excel, reports).
* **database** (`database/`) – schema, versioned migrations, seed data, `init_db` command.
* The API listens on `127.0.0.1` only, so it is not reachable from the network.

---

## 2. Software you need (Windows 11)

1. **Python 3.12 (64-bit)** – <https://www.python.org/downloads/windows/>. Tick **"Add python.exe to PATH"** in the installer.
2. **PostgreSQL** (you already have it) – the service must be running, with the database `planning_db`.
3. **PyCharm** (Community or Professional).
4. Internet access once, to download the Python packages.

---

## 3. Project folder structure

```
GarmentFlow/
├── app.py                  ← START HERE (launcher)
├── requirements.txt        ← packages to run the app
├── requirements-dev.txt    ← extra packages for tests and the .exe build
├── .env.example            ← copy to ".env" and enter your password
├── .gitignore
├── garment_flow.spec       ← PyInstaller recipe for the .exe
├── backend/
│   ├── main.py             ← FastAPI app (serves /api, /ui, /static)
│   ├── bootstrap.py        ← start-up / shutdown sequence
│   ├── server.py           ← runs uvicorn in a background thread
│   ├── core/               ← config (.env), database layer, security, dates, errors
│   ├── api/                ← route registry + dispatcher (auth, CSRF, roles, errors)
│   ├── routes/             ← API endpoints (auth, planning, production, reports, excel, admin)
│   └── services/           ← business logic (plans, board, production, reports, excel, users…)
├── database/
│   ├── schema.py           ← table definitions (all tables start with gf_)
│   ├── migrations.py       ← versioned, additive migrations
│   ├── seed.py, init_db.py ← demo data + command-line initialiser
│   └── seed_data/          ← demo data as JSON files
├── desktop/window.py       ← PySide6 window, Excel download dialog
├── frontend/               ← index.html, css/app.css, js/ (pages/, charts, api, ui)
├── static/                 ← logo, favicon, app icon
├── templates/              ← sample Excel import templates (.xlsx)
├── tests/                  ← automated tests
└── tools/make_templates.py ← regenerates the Excel templates
```

---

## 4. Open the project in PyCharm and set up Python

1. Unzip `GarmentFlow.zip` somewhere simple, e.g. `C:\Projects\GarmentFlow`.
2. PyCharm → **File → Open…** → select the `GarmentFlow` folder → **Trust Project**.
3. PyCharm usually offers to create a virtual environment – accept. Otherwise:
   **File → Settings → Project: GarmentFlow → Python Interpreter → Add Interpreter → Add Local Interpreter → Virtualenv Environment → New**, base interpreter = Python 3.12, location = `GarmentFlow\.venv` → **OK**.
4. Open the **Terminal** tab at the bottom of PyCharm. The prompt should start with `(.venv)`.
   If not, run `.venv\Scripts\activate`. (If PowerShell says "running scripts is disabled", run once:
   `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then try again.)
5. Install the packages:
   ```
   pip install -r requirements.txt
   ```
   This downloads PySide6 (large, a few minutes). For tests and `.exe` building also run `pip install -r requirements-dev.txt`.

---

## 5. Configure the database connection (`.env`)

Your database `planning_db` already exists. The program never drops it and only creates its own tables, all prefixed `gf_`.

1. In the PyCharm terminal: `copy .env.example .env`
2. Open `.env` and replace `put_your_postgres_password_here` with your PostgreSQL password:
   ```
   DB_HOST=localhost
   DB_PORT=5432
   DB_NAME=planning_db
   DB_USER=postgres
   DB_PASSWORD=your real password
   ```
3. Never share or commit `.env` (it is listed in `.gitignore`). The password is **not** in any Python file.

Test the connection and prepare the tables without opening the window:
```
python app.py --check
```
You should see `OK - database connected, tables ready, backend answering at http://127.0.0.1:...`.

---

## 6. Create the tables and insert demo data

This happens **automatically** every time the app starts:

* Missing tables are created by versioned migrations (`gf_schema_migrations` records what ran). Existing tables and data are never touched.
* Demo data (buyers, styles, lines, users, holidays, 17 orders and about 80 daily records) is inserted **only the very first time**. Dates are relative to today, so the board always looks current.

You can also run it by hand:
```
python -m database.init_db             # tables + demo data (first time)
python -m database.init_db --no-seed   # tables only (no demo data)
python -m database.init_db --force-seed  # adds any demo rows that are missing
```
Admin Panel → Database Management shows tables, row counts, applied migrations and an audit trail.

---

## 7. Run the application

In PyCharm: open `app.py` → right-click in the editor → **Run 'app'** (or press the green ▶).
The window "GARMENT FLOW" opens. Press **F5** or **Ctrl+R** to reload the page.

### Default logins (demo data)

| Username | Password | Role |
|---|---|---|
| `admin` | `Admin@12345` | Administrator (everything, incl. Admin Panel) |
| `planner` | `Planner@12345` | Planner (edit plans, production, lines, Excel import) |
| `viewer` | `Viewer@12345` | Viewer (read-only) |

> **Change these passwords after the first login** (sidebar → *Password*). A yellow banner reminds you until you do. Passwords are stored only as salted PBKDF2-SHA256 hashes.

---

## 8. How to use each module

**Planning Board** (home page)
* **KPI cards** – Total Orders, Daily Production Target, Actual Production, Production Gap, Achievement %. All numbers come from the database for the date window currently shown on the board.
* **Filters** – Buyer, Style, PO number, Line, Date range → *Apply Filter*; *Reset Filter* clears them.
* **Gantt** – lines are rows, dates are columns. Each block shows PO, style and quantity. The strip at the bottom of each line shows the daily load vs capacity (green = fine, orange = 90–100 %, red = over). The left column shows capacity per day and average load. **Day / Week / Month** change the zoom and range; ‹ Today › move through time. Grey hatched columns are weekly off days and holidays.
* **Colours** – Blue = Planned, Green = Running, Lime = Completed, Red = Delayed, Grey = Holiday.
* **Drag and drop** – drag a block to another line or date (admins and planners). The server checks capacity and saves to PostgreSQL; if the move is not allowed you get a message that explains why and nothing changes. **Double-click an empty cell** to create an order there. Click a block for details, edit, delete, or *Enter production*.
* **Bottom sections** – Production Overview, Achievement chart (planned vs actual, last 14 days), Remaining Quantity, Upcoming Alerts, Quick Actions.

**Production Plans** – list, filter, create, edit, delete orders; export to Excel.
**Daily Production** – pick date and PO; planned quantity is pre-filled with the daily target. *Gap*, *Achievement %* and *Order remaining* are calculated live. The table below can be filtered, edited and exported.
**Production Lines** – cards with capacity, today's load and 14-day load. *Orders & styles*: see open orders, assign an order from another line (capacity-checked) and tick the styles a line can run. Edit or add lines.
**Reports** – Daily, Weekly (Mon–Sun), Monthly, Line-wise, Style-wise, Planned vs Actual; each with totals and *Export to Excel*.
**Excel Import / Export** – see section 9.
**Admin Panel** (admin only) – dashboard (users, lines, buyers, active styles), user management (create, edit, disable, reset password, roles), production lines, buyers, styles, database management (backup to Excel, load demo data), Excel tools, system settings (company name, weekly off days, alert window, session length, holidays).

### Business rules

* **Production Gap = Planned Qty − Actual Qty** (negative = ahead of plan).
* **Achievement % = Actual ÷ Planned × 100** (0 % when planned is 0 – no division errors).
* **Capacity** – the sum of daily targets of all orders on a line may not exceed the line's daily capacity on any working day. A daily target higher than the line capacity is rejected. A line's capacity cannot be lowered below load already planned.
* **Status** – *Completed*: produced ≥ order quantity. *Delayed*: not completed and the planned end date has passed **or** the plan ends after its delivery date. *Running*: today is inside the plan dates. Otherwise *Planned*.
* A schedule cannot be moved so that already-recorded production falls outside it; completed orders cannot be moved; inactive lines cannot receive orders.
* Weekly off day defaults to **Friday** – change it under Admin → System Settings.

### Roles

| | Admin | Planner | Viewer |
|---|:-:|:-:|:-:|
| View board, plans, reports, export | ✔ | ✔ | ✔ |
| Edit plans, drag-and-drop, daily entry, Excel import, edit lines | ✔ | ✔ | – |
| Users, buyers, styles, settings, database tools | ✔ | – | – |

---

## 9. Excel import and export

**Templates** – `templates/production_plan_template.xlsx` and `templates/daily_production_template.xlsx` (also downloadable on the *Excel Import / Export* page, pre-filled with an example row and an instruction sheet).

**Import** (admin/planner)
1. *Excel Import / Export* → choose *Production plans* or *Daily production records*.
2. Choose the `.xlsx` file → **Validate & preview**. Nothing is saved yet.
3. Every row is checked: missing values, unknown buyer/style/line, style–buyer mismatch, bad numbers or dates, capacity conflicts, and duplicates (inside the file or already in the database).
4. The preview lists each problem row with clear messages. Click **Import N valid rows** to save only the valid ones. Errors and duplicates are never inserted; fix them in Excel and import again.

Required columns – plans: `Buyer, Style No, PO Number, Order Qty, Delivery Date, Production Line, Daily Target, Start Date, End Date` (optional `Notes`). Daily: `Production Date, Style No, PO Number, Actual Qty` (optional `Production Line, Planned Qty, Remarks`). Dates can be `YYYY-MM-DD` or `DD/MM/YYYY`. Only `.xlsx` files (max 10 MB, 5,000 rows).

**Export** – production plans, daily records (date range) and all six reports as formatted workbooks (navy header, frozen header row, filters, totals). A "Save as" dialog opens in the desktop window.

---

## 10. Automated tests

```
python -m pytest                 # or:  python -m unittest discover -s tests -t .
```
In PyCharm: right-click the `tests` folder → **Run 'Python tests in tests'**.

* By default the tests use a temporary **SQLite** file, so they run anywhere and never touch your data.
* To run the same tests against **PostgreSQL** (in a throw-away schema `gf_test_xxxx` that is deleted afterwards – your existing tables are never touched): `set GF_TEST_DB=postgres` (cmd) or `$env:GF_TEST_DB="postgres"` (PowerShell), then run the tests. Your `.env` password is used.
* `tests/test_fastapi_app.py` tests the real FastAPI application (static files, cookies, CSRF header, uploads) and needs `requirements-dev.txt`.

What is covered: calculations, password hashing, database initialisation and idempotent seeding, authentication (login, lock-out, sessions, password change, roles, CSRF), plan CRUD and validation, capacity conflicts, drag-and-drop moves, KPI figures vs database, master-data CRUD, daily production, reports, Excel templates / import / export.

---

## 11. Troubleshooting

| Message / symptom | What to do |
|---|---|
| **"Cannot connect to the database … password … wrong"** | Fix `DB_USER` / `DB_PASSWORD` in `.env`. Check by logging in with pgAdmin. |
| **"PostgreSQL is not reachable at localhost:5432"** | Start the service: Win+R → `services.msc` → *postgresql-x64-…* → Start. Check `DB_PORT`. |
| **"database planning_db does not exist"** | Create it in pgAdmin or fix `DB_NAME`. The app never creates databases. |
| `ModuleNotFoundError: No module named 'PySide6'` (or fastapi…) | The packages are not installed in the interpreter PyCharm uses. Settings → Python Interpreter must show `.venv`; run `pip install -r requirements.txt` in the PyCharm terminal. |
| `ImportError: DLL load failed` when starting PySide6 | Install the *Microsoft Visual C++ Redistributable 2015-2022 (x64)* and use 64-bit Python. |
| Window opens but is blank/white | Press F5. Run `python app.py --check`; read `logs\garment_flow.log`. |
| "Password authentication failed" shown in a garbled/UnicodeDecodeError form | Same cause: wrong password in `.env`. |
| "Account is locked" | 5 wrong passwords lock an account for 5 minutes. An admin can reset the password. |
| "Capacity exceeded" when moving/creating an order | Working as designed – pick another line/dates, or raise the line capacity in Production Lines. |
| Excel import says "Missing column(s)" | Start from the downloaded template and keep the header row unchanged. |
| Port problems | The app picks a free port itself. You can force one with `APP_PORT=8123` in `.env`. |
| Anything else | Open `logs\garment_flow.log` – every error with details is written there. |

---

## 12. Build a Windows `.exe` (PyInstaller)

1. In the PyCharm terminal (venv active): `pip install -r requirements-dev.txt`
2. Build:
   ```
   pyinstaller garment_flow.spec --noconfirm
   ```
   (To see error messages in a console window while testing: `set GF_CONSOLE=1` before building.)
3. The result is the folder `dist\GarmentFlow\` containing `GarmentFlow.exe`.
4. **Copy your `.env` file into `dist\GarmentFlow\`** (next to the .exe). Logs are written to `dist\GarmentFlow\logs\`.
5. Double-click `GarmentFlow.exe`. PostgreSQL must be running on the machine (or reachable via `DB_HOST`).
6. To give it to someone else: zip the whole `dist\GarmentFlow` folder.

---

## 13. Security notes

* Passwords: PBKDF2-HMAC-SHA256, random salt, 600 000 iterations. 5 failed logins lock the account for 5 minutes.
* Sessions: random token in an `HttpOnly`, `SameSite=Strict` cookie; only the token's hash is stored; sessions expire (default 8 h, sliding) and end at logout or password reset.
* State-changing requests need a custom header (CSRF protection); every endpoint checks the user's role on the server, not just in the UI.
* All SQL uses parameters (no string-built queries from user input). All text is HTML-escaped in the UI. A strict Content-Security-Policy blocks foreign scripts.
* The API listens on `127.0.0.1` only. Excel exports/backups never include password hashes.
