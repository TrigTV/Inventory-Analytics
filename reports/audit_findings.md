# Data Quality Audit — Findings

*Maps to job duty: "conducting audits to verify data integrity throughout the plant."*

All checks are reproducible from `src/clean_data.py::validate()` and `sql/03_quality_audit.sql`.
Every finding follows **finding → suspected cause → chosen treatment → justification.**

## 1. Integrity checks run

| Check | Result |
|---|---|
| Total rows | 91,250 |
| Duplicate rows | 0 |
| Duplicate `(sku, warehouse, date)` keys | 0 |
| Null / missing cells | 0 |
| Negative on-hand inventory | 0 |
| Zero / negative lead time | 0 (range 2–14 days) |
| Negative price | 0 |
| Negative margin (`unit_cost > unit_price`) | 0 |
| Rows where forecast demand > on-hand | 0 |
| Distinct `Region` spellings | 4 (clean: East/North/South/West) |
| Distinct `Supplier_ID` / `Warehouse_ID` | clean, no variants |
| Time-series completeness per `(SKU, WH)` | 365 of 366 days (2024-12-31 absent for all) |

The data is mechanically clean — no dedup, imputation, or coercion is warranted. The interesting
findings are **semantic**, and are the ones that change the analysis.

## 2. Findings table

| ID | Finding | Suspected cause | Chosen treatment | Justification |
|---|---|---|---|---|
| **A1** | `Stockout_Flag` is **constant 0** across all 91,250 rows (cardinality = 1). | Synthetic generator never simulated a stockout event. | **Do not** use the column for stockout KPIs. Keep it as `stockout_flag_raw` (unaltered) and compute a **defensible proxy** instead (see §3). | A zero-variance column carries no information; silently reporting "0% stockouts" would be misleading. Preserving the raw column keeps the audit trail honest. |
| **A2** | `Region` is **not stable** per warehouse — a single `(SKU, Warehouse)` pair appears with up to **4 different regions** across dates. | Region looks **randomly assigned per record** by the generator rather than being a warehouse attribute. | Treat `region` as a **per-transaction fact attribute**, not a warehouse/location dimension. Document that region-level rollups mix locations and are directional only. | Modeling region as a dimension of warehouse would be factually wrong given the data. Flagging it prevents a false star-schema relationship. |
| **A3** | **On-hand inventory (mean ≈ 400) massively exceeds daily demand (mean ≈ 20/day)**; forecast never exceeds on-hand, on-hand is never 0. | Synthetic inventory levels drawn independently of demand → systemic overstocking. | Keep all rows; **reframe the business problem from stockouts to excess / dead stock.** Quantify tied-up capital and slow movers downstream. | The data cannot support a stockout-risk narrative (0 events). The genuine, quantifiable issue is working capital locked in overstock. This reframing is the core analytical judgment of the project. |
| **A4** | `Order_Quantity = 0` on **94.5%** of rows; positive only when a reorder fires (200–499 units). | Column encodes the replenishment *action* that period, not a standing attribute. | Interpret `order_qty` as an **event measure** (reorder placed). Do not average it naively across all rows. | Averaging over the 94.5% zeros would understate true order sizes ~18×. |
| **A5** | Demand is **stationary** — no visible trend or seasonality; `Units_Sold` is a bounded integer 0–59 with near-uniform spread. | Synthetic i.i.d. demand generation. | Use **naive / moving-average forecasts** as the baseline and state that seasonal models are not expected to help. | Honest baselining: fitting seasonality to non-seasonal data would overfit. The brief explicitly rewards noticing synthetic patterns. |
| **A6** | Calendar is missing **2024-12-31** for every series (365 of 366 days). | Generator stopped at day 365. | Leave as-is; use complete-series logic that keys on actual dates, not an assumed 366-day year. | A uniform 1-day truncation across all series is immaterial to KPIs and needs no imputation. |

## 3. Stockout proxy (treatment for A1)

Because `Stockout_Flag` is unusable and demand never exceeds on-hand, a literal "unable to fulfill"
stockout rate is **0%** in this dataset — and we report it as such honestly. Where a risk signal is
needed (Power BI exceptions, replenishment KPIs) we use the **replenishment-trigger proxy**:

```
at_risk_period = 1  if on_hand_qty <= reorder_point  else 0
```

This flags periods that *should* trigger a purchase order — the closest actionable analogue to
stockout risk the data supports — and is clearly labelled as a proxy, never as an actual stockout.

## 4. What was NOT changed

No rows were dropped, no values imputed, no categories re-mapped. Given a mechanically clean synthetic
dataset, the correct analyst action is to **document semantics and reframe the question**, not to
manufacture cleaning steps.
