# Inventory Analytics Pipeline — SQL → Python → Power BI

**DATA C104: Applied Supply Chain Analytics · Project 2**

End-to-end analytics pipeline over a manufacturing/warehouse inventory dataset: audit → normalized
database → segmentation & inventory policy → stakeholder dashboard. Built to mirror the day-to-day
work of a supply-chain Data Analyst (data integrity, replenishment/cycle-count support, KPI
monitoring, dashboards, and dollar-quantified recommendations).

## Business situation

Across **50 SKUs × 5 warehouses × 365 days (2024)** — 91,250 records — we analyze inventory, demand,
supplier lead times, and replenishment risk. The headline reality, established in the audit and carried
through every part:

> **This operation is chronically overstocked, not stockout-prone.** On-hand inventory (mean ≈ 400 units)
> dwarfs daily demand (mean ≈ 20 units); demand never exceeds on-hand, so *true stockouts ≈ 0*. The money
> problem is **~\$1.44M of inventory capital, of which ~\$523K sits permanently above the reorder point.**
> The cause is reorder points that ignore supplier lead time. Recalculating them from demand variability and lead
> time frees **~\$295K** without raising stockouts (replayed fill rate 99.99%), and the Power BI dashboard has a
> service-level what-if so planners can test other service levels.

The dataset is synthetic; where that shapes a result (flat ABC, uniform low variability, degenerate
stockout flag) we say so explicitly rather than papering over it.

## Key findings

| # | Finding | Figure |
|---|---|---|
| 1 | Total inventory capital held (point-in-time) | **~\$1.44M** |
| 2 | Persistent excess capital above reorder point | **~\$523K** |
| 3 | Cost to raise A-class service 95% → 99% | **+\$41K** safety-stock capital |
| 4 | True stockout rate (demand > on-hand) | **0%** (`Stockout_Flag` unusable — audit A1) |
| 5 | ABC split (no Pareto tail — synthetic) | A=37, B=9, C=4 |
| 6 | Demand variability | all SKUs class **X** (CV ≈ 0.36–0.45) |
| 7 | Root cause of overstock | reorder points ignore lead time (correlation **0.03**; a demand-based policy gives 0.99) |
| 8 | Net capital freed by resetting reorder points at 95% service | **~\$295K** (days of inventory 23.5 → 18.7; replayed fill rate 99.99%) |

## Repository structure

```
Inventory Analystics/
├── readme.md                     # this file
├── data_raw/                     # untouched Kaggle CSV
├── data_processed/               # cleaned data + Power BI exports
├── sql/                          # SQLite schema/load/audit/KPIs + runner
├── notebooks/                    # 01 EDA · 02 cleaning · 03 analysis
├── src/                          # clean_data.py, create_metrics.py (reusable)
├── reports/                      # data_dictionary.md, audit_findings.md, figures/
├── dashboard/                    # Inventory.pbip, DAX semantic model, guide, reconcile_dax.py
└── inventory.db                  # SQLite DB (generated)
```

## Reproduce from scratch

```bash
python -m pip install pandas numpy scikit-learn matplotlib sqlalchemy jupyter nbconvert

python src/clean_data.py          # data_raw -> data_processed/inventory_clean.csv (+ validation)
python sql/build_and_run.py       # build inventory.db, run all 8 KPI queries
python sql/reconcile_kpis.py      # Part 1.4: SQL vs pandas KPIs must PASS
python src/create_metrics.py      # write all data_processed/*.csv exports

python -m jupyter nbconvert --to notebook --execute --inplace notebooks/01_data_exploration.ipynb
python -m jupyter nbconvert --to notebook --execute --inplace notebooks/02_data_cleaning.ipynb
python -m jupyter nbconvert --to notebook --execute --inplace notebooks/03_analysis.ipynb
```

Open [the Power BI project](dashboard/Inventory.pbip) in Power BI Desktop and select **Refresh**, then run
`python dashboard/reconcile_dax.py` to check the DAX against pandas (20 checks). For the folder parameter and
the page-by-page story, see [`dashboard/POWER_BI_GUIDE.md`](dashboard/POWER_BI_GUIDE.md).

### Note on the database
The pipeline runs on a file-based **SQLite** database (`inventory.db`). The `sql/*.sql` files are the
canonical schema/load/audit/KPI deliverables; `sql/build_and_run.py` stages the cleaned CSV, registers
the `stdev_samp()` / `p90()` aggregates used by KPI 5, and executes those `.sql` files top-to-bottom.
CTEs and window functions are used throughout.

## Part mapping (grading)

| Part | Deliverable | Where |
|---|---|---|
| 0 — Audit & dictionary | data dictionary, audit findings, EDA/cleaning | `reports/data_dictionary.md`, `reports/audit_findings.md`, `notebooks/01`, `02`, `src/clean_data.py` |
| 1 — SQL database | schema, load, audit, ≥6 KPIs (≥3 window/CTE), SQL↔pandas | `sql/01..04_*.sql`, `sql/build_and_run.py`, `sql/reconcile_kpis.py` |
| 2 — Python | ABC/XYZ, safety stock (2 SLs), k-means+PCA, root cause | `notebooks/03_analysis.ipynb`, `src/create_metrics.py` |
| 3 — Power BI | star schema, DAX analytics, 3-page What → Why → How dashboard | [Inventory.pbip](dashboard/Inventory.pbip), [semantic model and DAX](dashboard/Inventory.SemanticModel/model.bim), `dashboard/reconcile_dax.py` |

## DAX model (required documentation for Part 3)

Power BI imports only `inventory_clean.csv`; the analytics are rebuilt in DAX in
[the semantic model](dashboard/Inventory.SemanticModel/model.bim):

- **Calculated tables:** a marked date table; `dim_sku` with revenue, monthly demand CV, ABC (cumulative
  revenue share), XYZ and a value tier from a two-group k-means on unit cost (agrees with the Python
  k-means on 49 of 50 SKUs); `position_policy` with demand and lead-time statistics per SKU–warehouse
  lane; a `service_level` what-if table.
- **Capital Held** = average of daily inventory value; **Capital Above Reorder Point** = Capital Held − value
  at the current reorder points (\$523,457).
- **Modeled Reorder Point** = `d̄·L + z·√(L·σd² + d̄²·σL²)` with z from the service-level slicer.
- **Capital Released / Added / Net** = the change in capital when each lane moves to its modeled reorder point.
- **Simulated Fill Rate** replays 2024 with every lane's stock shifted by its reorder-point change.
- **Story What / Why / How** write each page's opening sentence from the measures, so the text follows the filters.

Full measure list and page story: [`dashboard/POWER_BI_GUIDE.md`](dashboard/POWER_BI_GUIDE.md).
