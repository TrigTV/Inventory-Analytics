"""
clean_data.py
=============
Load the raw Kaggle supply-chain CSV, apply *documented* cleaning, and return a
tidy analyst-ready DataFrame. Every transformation here is intentional and is
mirrored in reports/audit_findings.md (finding -> cause -> treatment -> reason).

Design rule: we do NOT silently mutate data. The raw grain is preserved, no rows
are dropped (the audit found nothing that warrants dropping), and the two known
synthetic quirks (constant Stockout_Flag, per-row Region) are flagged, not hidden.

Run as a script to regenerate data_processed/inventory_clean.csv:
    python src/clean_data.py
"""
from __future__ import annotations

import pathlib
import pandas as pd

# ---------------------------------------------------------------------------
# Paths (repo-relative, so a fresh clone reproduces everything)
# ---------------------------------------------------------------------------
ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW_CSV = ROOT / "data_raw" / "supply_chain_dataset1.csv"
CLEAN_CSV = ROOT / "data_processed" / "inventory_clean.csv"

# Raw column name -> analyst-style snake_case name.
COLUMN_MAP = {
    "Date": "date",
    "SKU_ID": "sku_id",
    "Warehouse_ID": "warehouse_id",
    "Supplier_ID": "supplier_id",
    "Region": "region",
    "Units_Sold": "units_sold",
    "Inventory_Level": "on_hand_qty",      # on-hand inventory at period close
    "Supplier_Lead_Time_Days": "lead_time_days",
    "Reorder_Point": "reorder_point",
    "Order_Quantity": "order_qty",
    "Unit_Cost": "unit_cost",
    "Unit_Price": "unit_price",
    "Promotion_Flag": "promo_flag",
    "Stockout_Flag": "stockout_flag_raw",  # constant 0 in source -> kept but unused
    "Demand_Forecast": "demand_forecast",
}

# The grain of one fact record.
KEY_COLS = ["sku_id", "warehouse_id", "date"]


def load_raw(path: pathlib.Path = RAW_CSV) -> pd.DataFrame:
    """Read the untouched raw CSV exactly as delivered."""
    return pd.read_csv(path)


def clean(df_raw: pd.DataFrame) -> pd.DataFrame:
    """Apply the documented cleaning steps and add derived business columns."""
    df = df_raw.rename(columns=COLUMN_MAP).copy()

    # 1. Types: date -> datetime, ids -> string, flags -> small int.
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
    for c in ["sku_id", "warehouse_id", "supplier_id", "region"]:
        df[c] = df[c].astype("string")

    # 2. Derived business measures (used across SQL/Python/Power BI).
    df["revenue"] = df["units_sold"] * df["unit_price"]
    df["cogs"] = df["units_sold"] * df["unit_cost"]
    df["gross_margin"] = df["revenue"] - df["cogs"]
    df["inventory_value"] = df["on_hand_qty"] * df["unit_cost"]
    # Replenishment signal: is on-hand at/below the reorder point this period?
    df["below_reorder"] = (df["on_hand_qty"] <= df["reorder_point"]).astype("int8")

    # 3. Deterministic ordering (stable exports, reproducible window functions).
    df = df.sort_values(KEY_COLS).reset_index(drop=True)
    return df


def validate(df: pd.DataFrame) -> dict:
    """Return a dict of integrity checks. Raises on structural violations."""
    report = {
        "n_rows": len(df),
        "n_skus": df["sku_id"].nunique(),
        "n_warehouses": df["warehouse_id"].nunique(),
        "n_suppliers": df["supplier_id"].nunique(),
        "n_regions": df["region"].nunique(),
        "date_min": df["date"].min().date().isoformat(),
        "date_max": df["date"].max().date().isoformat(),
        "dup_grain_keys": int(df.duplicated(KEY_COLS).sum()),
        "null_cells": int(df.isna().sum().sum()),
        "neg_on_hand": int((df["on_hand_qty"] < 0).sum()),
        "nonpos_lead_time": int((df["lead_time_days"] <= 0).sum()),
        "neg_price": int((df["unit_price"] < 0).sum()),
        "neg_margin_rows": int((df["unit_cost"] > df["unit_price"]).sum()),
        "stockout_flag_raw_distinct": int(df["stockout_flag_raw"].nunique()),
        "rows_demand_gt_onhand": int((df["demand_forecast"] > df["on_hand_qty"]).sum()),
    }
    # Structural invariants that MUST hold for the schema/analysis to be valid.
    assert report["dup_grain_keys"] == 0, "duplicate (sku,warehouse,date) keys"
    assert report["null_cells"] == 0, "unexpected null cells"
    assert report["neg_on_hand"] == 0, "negative on-hand inventory"
    assert report["nonpos_lead_time"] == 0, "non-positive lead time"
    return report


def main() -> None:
    df_raw = load_raw()
    df = clean(df_raw)
    rep = validate(df)
    CLEAN_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(CLEAN_CSV, index=False)
    print(f"Wrote {CLEAN_CSV.relative_to(ROOT)}  ({rep['n_rows']:,} rows)")
    for k, v in rep.items():
        print(f"  {k:<28} {v}")


if __name__ == "__main__":
    main()
