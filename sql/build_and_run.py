"""
build_and_run.py  —  Build the inventory database and run the Part 1 pipeline.

Executes the canonical SQL files in order against SQLite:
    01_schema.sql -> 02_load.sql -> 03_quality_audit.sql -> 04_kpi_queries.sql

The only work done in Python is the plumbing SQL can't do from a file: staging the
cleaned CSV into stg_inventory, and registering the stdev_samp() / p90() aggregates
used by KPI 5. All schema, load logic, audit, and KPI logic live in the .sql files.

Produces: inventory.db  (also consumed by Part 2 via SQLAlchemy).
Run:      python sql/build_and_run.py
"""
from __future__ import annotations
import pathlib, sqlite3, statistics
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "sql"
DB = ROOT / "inventory.db"
CLEAN = ROOT / "data_processed" / "inventory_clean.csv"


class Stdev:  # sample standard deviation aggregate
    def __init__(self): self.xs = []
    def step(self, v):
        if v is not None: self.xs.append(v)
    def finalize(self):
        return statistics.stdev(self.xs) if len(self.xs) > 1 else 0.0


class P90:  # linear-interpolated 90th percentile
    def __init__(self): self.xs = []
    def step(self, v):
        if v is not None: self.xs.append(v)
    def finalize(self):
        if not self.xs: return None
        s = sorted(self.xs); k = 0.9 * (len(s) - 1)
        lo, hi = int(k // 1), min(int(k // 1) + 1, len(s) - 1)
        return s[lo] + (s[hi] - s[lo]) * (k - lo)


def parse_statements(sql_text: str):
    """Split a script into (label, statement). Inline comments are stripped
    line-by-line first (so a ';' inside a comment can't break a statement); each
    statement is labelled with the most recent preceding full-line comment."""
    out = []
    cur, label, last_comment, new_block = [], None, None, True
    for raw in sql_text.splitlines():
        stripped = raw.strip()
        if stripped == "":
            new_block = True
            continue
        if stripped.startswith("--"):
            text = stripped.lstrip("- ").strip()
            if new_block and text:              # first real comment line of a block
                last_comment = text
                new_block = False
            continue
        code = raw.split("--", 1)[0].rstrip()  # drop any trailing inline comment
        if not code.strip():
            continue
        if not cur:
            label = last_comment
        cur.append(code)
        if code.rstrip().endswith(";"):
            stmt = "\n".join(cur).strip().rstrip(";").strip()
            if stmt:
                out.append((label or stmt[:50], stmt))
            cur = []
    if cur:  # trailing statement without a final semicolon
        stmt = "\n".join(cur).strip()
        if stmt:
            out.append((label or stmt[:50], stmt))
    return out


def run_sql_file(con: sqlite3.Connection, name: str, preview: int | None = None):
    """Execute every statement in a .sql file; print any that return rows."""
    print("#" * 78)
    print(f"# {name}")
    print("#" * 78)
    for label, stmt in parse_statements((SQL_DIR / name).read_text()):
        cur = con.execute(stmt)
        if cur.description:  # a SELECT that returns rows
            df = pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description])
            shown = df.head(preview) if preview else df
            print(f"\n-- {label}   ({len(df)} rows)")
            print(shown.to_string(index=False))
    con.commit()
    print()


def build():
    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB)
    con.create_aggregate("stdev_samp", 1, Stdev)
    con.create_aggregate("p90", 1, P90)

    # Stage the cleaned CSV (all-TEXT) so 02_load.sql can read from it.
    stg = pd.read_csv(CLEAN, dtype=str)
    stg.to_sql("stg_inventory", con, if_exists="replace", index=False)

    run_sql_file(con, "01_schema.sql")
    run_sql_file(con, "02_load.sql")
    run_sql_file(con, "03_quality_audit.sql")
    run_sql_file(con, "04_kpi_queries.sql", preview=8)

    con.execute("DROP TABLE IF EXISTS stg_inventory")
    con.commit()
    n = con.execute("SELECT COUNT(*) FROM fact_inventory").fetchone()[0]
    print(f"Done. inventory.db built with {n:,} fact rows.")
    con.close()


if __name__ == "__main__":
    build()
