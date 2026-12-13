# GarmentFlow

![GarmentFlow banner](doc/banner/GarmentFlow_Banner@2x.png)

**A production planning system for garment factories.** Plan orders on a visual drag-and-drop board, record daily production, watch line capacity, and export reports to Excel.

Built by a production planner with 7 years in the RMG industry, who knows how much planning time is lost to scattered Excel sheets and endless follow-ups.

![Python](https://img.shields.io/badge/Python-3.12-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-database-336791) ![PySide6](https://img.shields.io/badge/PySide6-desktop-41cd52)

## Demo video

[![Watch the GarmentFlow demo](https://img.youtube.com/vi/FqVqnhJpD1s/maxresdefault.jpg)](https://www.youtube.com/watch?v=FqVqnhJpD1s)

[Watch the demo on YouTube](https://www.youtube.com/watch?v=FqVqnhJpD1s)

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


## Author

**Tamvirul Islam** | RMG production planner, learning AI chatbot development and automation

[GitHub](https://github.com/tamvir-create) | [LinkedIn](https://www.linkedin.com/in/tamvirul-islam-nahid/) | [Portfolio](https://tamvir-create.github.io)
