"""Regenerate the sample Excel templates in templates/ (run from the project root:  python -m tools.make_templates)."""
from pathlib import Path

from backend.services import excel_service

OUT = Path(__file__).resolve().parents[1] / "templates"
SAMPLE = {"buyer": "H&M", "style": "HM-TS-2041", "line": "L-01"}

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    (OUT / "production_plan_template.xlsx").write_bytes(excel_service.template("plans", SAMPLE))
    (OUT / "daily_production_template.xlsx").write_bytes(excel_service.template("daily", SAMPLE))
    print("Templates written to", OUT)
