"""
reconcile_kpis.py  —  Part 1.4 sanity check.

Reproduce two SQL KPIs in pandas and confirm they match the database to within
rounding. If SAP and your extract disagree, that's a Tuesday — so we prove they don't.

  KPI1  inventory turnover & days-of-inventory, per SKU
  KPI6  revenue, rank, and cumulative % per SKU (ABC input)

Run: python sql/reconcile_kpis.py
"""
import pathlib, sqlite3
import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
con = sqlite3.connect(ROOT / "inventory.db")
raw = pd.read_csv(ROOT / "data_processed" / "inventory_clean.csv")

# ---- KPI1: turnover & days of inventory ------------------------------------
sql1 = pd.read_sql_query("""
  WITH sku_day AS (SELECT sku_id, obs_date, SUM(on_hand_qty*unit_cost) day_value
                   FROM fact_inventory GROUP BY sku_id, obs_date),
       sku_year AS (SELECT f.sku_id, SUM(f.units_sold*f.unit_cost) annual_cogs,
                           (SELECT AVG(d.day_value) FROM sku_day d WHERE d.sku_id = f.sku_id) avg_inv_value
                    FROM fact_inventory f GROUP BY f.sku_id)
  SELECT sku_id, ROUND(annual_cogs/avg_inv_value,2) inv_turns,
         ROUND(365*avg_inv_value/annual_cogs,1) days_of_inventory
  FROM sku_year ORDER BY sku_id;""", con)

valued = raw.assign(cogs=raw.units_sold * raw.unit_cost, inv_val=raw.on_hand_qty * raw.unit_cost)
pd1 = pd.DataFrame({
    "annual_cogs": valued.groupby("sku_id").cogs.sum(),
    "avg_inv_value": valued.groupby(["sku_id", "date"]).inv_val.sum().groupby("sku_id").mean(),
}).reset_index()
pd1["inv_turns"] = (pd1.annual_cogs / pd1.avg_inv_value).round(2)
pd1["days_of_inventory"] = (365 * pd1.avg_inv_value / pd1.annual_cogs).round(1)
pd1 = pd1[["sku_id", "inv_turns", "days_of_inventory"]].sort_values("sku_id").reset_index(drop=True)

turns_ok = np.allclose(sql1.inv_turns, pd1.inv_turns, atol=0.01)
days_ok = np.allclose(sql1.days_of_inventory, pd1.days_of_inventory, atol=0.1)

# ---- KPI6: revenue, rank, cumulative % -------------------------------------
sql6 = pd.read_sql_query("""
  WITH sku_rev AS (SELECT sku_id, SUM(units_sold*unit_price) revenue
                   FROM fact_inventory GROUP BY sku_id)
  SELECT sku_id, ROUND(revenue,2) revenue,
         RANK() OVER (ORDER BY revenue DESC) revenue_rank,
         ROUND(100.0*SUM(revenue) OVER (ORDER BY revenue DESC)/SUM(revenue) OVER (),2) cum_pct
  FROM sku_rev ORDER BY revenue DESC;""", con)

rev = (raw.assign(revenue=raw.units_sold * raw.unit_price)
          .groupby("sku_id").revenue.sum().reset_index()
          .sort_values("revenue", ascending=False).reset_index(drop=True))
rev["revenue_rank"] = rev.revenue.rank(ascending=False, method="min").astype(int)
rev["cum_pct"] = (100 * rev.revenue.cumsum() / rev.revenue.sum()).round(2)
rev["revenue"] = rev.revenue.round(2)

merged = sql6.merge(rev, on="sku_id", suffixes=("_sql", "_pd"))
rev_ok = np.allclose(merged.revenue_sql, merged.revenue_pd, atol=0.01)
rank_ok = (merged.revenue_rank_sql == merged.revenue_rank_pd).all()
cum_ok = np.allclose(merged.cum_pct_sql, merged.cum_pct_pd, atol=0.05)

print("Part 1.4 - SQL vs pandas reconciliation")
print("-" * 48)
print(f"KPI1 inv_turns match ......... {'PASS' if turns_ok else 'FAIL'}")
print(f"KPI1 days_of_inventory match . {'PASS' if days_ok else 'FAIL'}")
print(f"KPI6 revenue match ........... {'PASS' if rev_ok else 'FAIL'}")
print(f"KPI6 rank match .............. {'PASS' if rank_ok else 'FAIL'}")
print(f"KPI6 cumulative %% match ...... {'PASS' if cum_ok else 'FAIL'}")
assert all([turns_ok, days_ok, rev_ok, rank_ok, cum_ok]), "reconciliation mismatch!"
print("\nAll KPIs reconcile to within rounding. SQL and pandas agree.")
con.close()
