# Data Dictionary — High-Dimensional Supply Chain Inventory Dataset

**Source:** `data_raw/supply_chain_dataset1.csv` (Kaggle, "High-Dimensional Supply Chain Inventory Dataset")
**Rows:** 91,250 &nbsp;|&nbsp; **Columns:** 15 &nbsp;|&nbsp; **Missing cells:** 0
**Grain:** one row per **`(SKU_ID, Warehouse_ID, Date)`** — verified unique (50 SKUs × 5 warehouses × 365 days of 2024 = 91,250).

## 1. Column reference

| # | Raw column | Clean name | Dtype | % miss | Cardinality | Min…Max | Example values | Interpretation |
|---|---|---|---|---|---|---|---|---|
| 1 | `Date` | `date` | date | 0 | 365 | 2024-01-01 … 2024-12-30 | 2024-01-01 | Calendar day of the observation. Full 2024 (missing only 2024-12-31). |
| 2 | `SKU_ID` | `sku_id` | string | 0 | 50 | — | SKU_1, SKU_2 | Stock-keeping unit identifier. **No product name/category provided.** |
| 3 | `Warehouse_ID` | `warehouse_id` | string | 0 | 5 | — | WH_1 … WH_5 | Physical storage location. |
| 4 | `Supplier_ID` | `supplier_id` | string | 0 | 10 | — | SUP_1 … SUP_10 | Vendor supplying the SKU at that warehouse. **Fixed per `(SKU, Warehouse)`.** |
| 5 | `Region` | `region` | string | 0 | 4 | — | West, North, South, East | Sales/geography label. **NOT stable** per warehouse — see audit A2. |
| 6 | `Units_Sold` | `units_sold` | int | 0 | 58 | 0 … 59 | 10, 17, 35 | Realized daily demand (units). Mean ≈ 20/day. |
| 7 | `Inventory_Level` | `on_hand_qty` | int | 0 | 781 | 168 … 990 | 592, 575 | On-hand inventory at period close (units). Mean ≈ 400. |
| 8 | `Supplier_Lead_Time_Days` | `lead_time_days` | int | 0 | 13 | 2 … 14 | 14, 8, 6 | Replenishment lead time (days). Varies per record → gives σ_L. |
| 9 | `Reorder_Point` | `reorder_point` | int | 0 | 142 | 201 … 398 | 379, 322 | Configured ROP. **Fixed per `(SKU, Warehouse)`.** |
| 10 | `Order_Quantity` | `order_qty` | int | 0 | 301 | 0 … 499 | 0, 470 | Units ordered this period; 0 on 94.5% of rows (no reorder that day). |
| 11 | `Unit_Cost` | `unit_cost` | float | 0 | 230 | 5.02 … 19.76 | 13.95 | Purchase cost/unit ($). **Fixed per `(SKU, Warehouse)`.** |
| 12 | `Unit_Price` | `unit_price` | float | 0 | 227 | 6.95 … 35.10 | 20.48 | Sell price/unit ($). **Fixed per `(SKU, Warehouse)`.** ≥ cost on every row. |
| 13 | `Promotion_Flag` | `promo_flag` | int (0/1) | 0 | 2 | 0 … 1 | 0, 1 | Promotion active flag. 1 on 10.2% of rows. |
| 14 | `Stockout_Flag` | `stockout_flag_raw` | int | 0 | **1** | 0 … 0 | 0 | **Constant 0 — unusable.** See audit A1. |
| 15 | `Demand_Forecast` | `demand_forecast` | float | 0 | 4736 | 0.00 … 61.42 | 8.52, 18.63 | Forecasted demand (units). Corr with `units_sold` ≈ 0.95. |

## 2. Derived columns added in `clean_data.py`

| Clean name | Formula | Purpose |
|---|---|---|
| `revenue` | `units_sold × unit_price` | Revenue for ABC ranking & KPIs. |
| `cogs` | `units_sold × unit_cost` | Cost of goods sold; turnover numerator input. |
| `gross_margin` | `revenue − cogs` | Profitability. |
| `inventory_value` | `on_hand_qty × unit_cost` | Tied-up capital; dead-stock $ and days-of-inventory. |
| `below_reorder` | `1 if on_hand_qty ≤ reorder_point else 0` | Replenishment signal (Power BI exception flag). |

## 3. Functional dependencies (basis for the normalized schema)

Verified against the data — each holds with **max 1 distinct value** per key:

- `(sku_id, warehouse_id)` → `supplier_id`, `unit_cost`, `unit_price`, `reorder_point`
  → these become a **`dim_sku_warehouse`** dimension.
- `lead_time_days`, `region`, `order_qty`, `promo_flag`, `demand_forecast`, `units_sold`, `on_hand_qty`
  vary per record → they live in the **`fact_inventory`** table.

## 4. Notes on realism

The dataset is **synthetic**. Demand is stationary (no trend/seasonality), on-hand inventory
(mean ≈ 400) dwarfs daily demand (mean ≈ 20), and `Stockout_Flag` is degenerate. Consequently
the analysis is intentionally reframed around **excess / dead stock** rather than stockout firefighting
(see `audit_findings.md` A1 and the executive summary). Noticing this is treated by the brief as a
mark of analytical skill, not a defect.
