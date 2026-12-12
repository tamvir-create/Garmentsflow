"""Database schema (DDL).

Every table uses the prefix ``gf_`` so GARMENT FLOW never touches other tables
that already exist in your ``planning_db`` database. All statements use
``CREATE ... IF NOT EXISTS`` - running them twice is harmless, and nothing here
ever drops or alters existing data.

Tokens replaced per database:  {PK}  auto-increment primary key
                               {BOOL} boolean column type
"""
from __future__ import annotations

TABLES: list[tuple[str, str]] = [
    ("gf_users", """
CREATE TABLE IF NOT EXISTS gf_users (
    id {PK},
    username VARCHAR(50) NOT NULL UNIQUE,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(150),
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL CHECK (role IN ('admin', 'planner', 'viewer')),
    is_active {BOOL} NOT NULL,
    must_change_password {BOOL} NOT NULL,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TIMESTAMP,
    last_login TIMESTAMP,
    created_at TIMESTAMP NOT NULL
)"""),
    ("gf_sessions", """
CREATE TABLE IF NOT EXISTS gf_sessions (
    id {PK},
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES gf_users(id) ON DELETE CASCADE,
    created_at TIMESTAMP NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    last_seen TIMESTAMP NOT NULL
)"""),
    ("gf_buyers", """
CREATE TABLE IF NOT EXISTS gf_buyers (
    id {PK},
    name VARCHAR(120) NOT NULL UNIQUE,
    country VARCHAR(80),
    contact_email VARCHAR(150),
    is_active {BOOL} NOT NULL
)"""),
    ("gf_styles", """
CREATE TABLE IF NOT EXISTS gf_styles (
    id {PK},
    style_no VARCHAR(60) NOT NULL UNIQUE,
    description VARCHAR(200),
    buyer_id INTEGER NOT NULL REFERENCES gf_buyers(id),
    is_active {BOOL} NOT NULL
)"""),
    ("gf_production_lines", """
CREATE TABLE IF NOT EXISTS gf_production_lines (
    id {PK},
    code VARCHAR(20) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL,
    daily_capacity INTEGER NOT NULL CHECK (daily_capacity > 0),
    is_active {BOOL} NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0
)"""),
    ("gf_line_styles", """
CREATE TABLE IF NOT EXISTS gf_line_styles (
    line_id INTEGER NOT NULL REFERENCES gf_production_lines(id) ON DELETE CASCADE,
    style_id INTEGER NOT NULL REFERENCES gf_styles(id) ON DELETE CASCADE,
    PRIMARY KEY (line_id, style_id)
)"""),
    ("gf_holidays", """
CREATE TABLE IF NOT EXISTS gf_holidays (
    id {PK},
    holiday_date DATE NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL
)"""),
    ("gf_production_plans", """
CREATE TABLE IF NOT EXISTS gf_production_plans (
    id {PK},
    buyer_id INTEGER NOT NULL REFERENCES gf_buyers(id),
    style_id INTEGER NOT NULL REFERENCES gf_styles(id),
    po_number VARCHAR(60) NOT NULL,
    order_qty INTEGER NOT NULL CHECK (order_qty > 0),
    delivery_date DATE NOT NULL,
    line_id INTEGER NOT NULL REFERENCES gf_production_lines(id),
    daily_target INTEGER NOT NULL CHECK (daily_target > 0),
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    notes VARCHAR(300),
    created_by INTEGER REFERENCES gf_users(id) ON DELETE SET NULL,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    CONSTRAINT gf_plans_po_style_uq UNIQUE (po_number, style_id),
    CONSTRAINT gf_plans_dates_ck CHECK (end_date >= start_date)
)"""),
    ("gf_daily_production", """
CREATE TABLE IF NOT EXISTS gf_daily_production (
    id {PK},
    production_date DATE NOT NULL,
    plan_id INTEGER NOT NULL REFERENCES gf_production_plans(id) ON DELETE CASCADE,
    line_id INTEGER NOT NULL REFERENCES gf_production_lines(id),
    planned_qty INTEGER NOT NULL CHECK (planned_qty >= 0),
    actual_qty INTEGER NOT NULL CHECK (actual_qty >= 0),
    remarks VARCHAR(300),
    created_by INTEGER REFERENCES gf_users(id) ON DELETE SET NULL,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    CONSTRAINT gf_daily_date_plan_uq UNIQUE (production_date, plan_id)
)"""),
    ("gf_settings", """
CREATE TABLE IF NOT EXISTS gf_settings (
    key VARCHAR(60) PRIMARY KEY,
    value VARCHAR(300) NOT NULL
)"""),
    ("gf_audit_log", """
CREATE TABLE IF NOT EXISTS gf_audit_log (
    id {PK},
    user_id INTEGER,
    username VARCHAR(50),
    action VARCHAR(40) NOT NULL,
    entity VARCHAR(40),
    entity_id INTEGER,
    detail VARCHAR(400),
    created_at TIMESTAMP NOT NULL
)"""),
]

INDEXES: list[str] = [
    "CREATE INDEX IF NOT EXISTS gf_ix_plans_line_dates ON gf_production_plans (line_id, start_date, end_date)",
    "CREATE INDEX IF NOT EXISTS gf_ix_plans_style ON gf_production_plans (style_id)",
    "CREATE INDEX IF NOT EXISTS gf_ix_daily_date ON gf_daily_production (production_date)",
    "CREATE INDEX IF NOT EXISTS gf_ix_daily_line ON gf_daily_production (line_id, production_date)",
    "CREATE INDEX IF NOT EXISTS gf_ix_sessions_user ON gf_sessions (user_id)",
    "CREATE INDEX IF NOT EXISTS gf_ix_audit_created ON gf_audit_log (created_at)",
]

TABLE_NAMES = [name for name, _ in TABLES] + ["gf_schema_migrations"]

MIGRATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS gf_schema_migrations (
    version INTEGER PRIMARY KEY,
    description VARCHAR(200) NOT NULL,
    applied_at TIMESTAMP NOT NULL
)"""


def render(sql: str, dialect: str) -> str:
    """Fill in the database-specific tokens."""
    pk = "SERIAL PRIMARY KEY" if dialect == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    boolean = "BOOLEAN" if dialect == "postgres" else "INTEGER"
    return sql.replace("{PK}", pk).replace("{BOOL}", boolean)
