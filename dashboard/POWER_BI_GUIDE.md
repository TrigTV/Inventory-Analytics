# Inventory report in Power BI Desktop

Open [Inventory.pbip](Inventory.pbip) and select **Refresh**. The model reads one file, `data_processed/inventory_clean.csv`. Everything else is calculated in DAX. On another machine, use **Transform data → Edit parameters → DataFolder** to point at this repository's `data_processed` folder, then apply and refresh. Keep the report and semantic-model folders beside the project file.

Older Desktop releases may ask for **File → Options and settings → Options → Preview features → Store reports using enhanced metadata format**. Enable it and restart Desktop.

## The story

Each page answers one question and opens with a sentence written by a DAX measure, so the numbers in the text follow the filters.

1. **What is happening.** On an average day the business holds $1.44M of stock, about 24 days of sales. The fill rate is 100%, and demand never exceeded stock on hand. $523K (36%) sits above the reorder point all year. The area chart shows that band never draining, and the warehouse bars show that every site carries it.
2. **Why it happens.** The usual causes are ruled out: demand is steady (all 50 SKUs are class X, CV 0.37), the forecast is 0.1% off in total, and each lane's lead time never varies. The cause that remains is the reorder points themselves. They sit near 300 units whether the lead time is 2 days or 14 (correlation 0.03). A policy built from demand and lead time tracks lead time almost perfectly (0.99). The Pareto chart shows that 37 of 50 SKUs are class A, so the fix has to be a rule, not a short list of items.
3. **What to do.** Pick a service target. Each lane's reorder point is recomputed as lead-time demand plus a safety stock. At 95% this lowers 203 lanes and raises 47 long-lead lanes, which nets **$294,985** of freed capital and cuts days of inventory from 23.5 to 18.7. Replaying 2024 at the new reorder points keeps the fill rate at 99.99% (18 stockout days out of 91,250). The action list ranks lanes by capital freed. The 21 A-class, high-value SKUs carry $150,511 of the release, so they are the pilot.

## Model

| Table | Built by | Grain |
|---|---|---|
| `fact_inventory` | Power Query (typed CSV import) | SKU × warehouse × day |
| `dim_date` | DAX `CALENDAR` (marked as date table) | day |
| `dim_sku` | DAX: revenue, monthly demand CV, ABC rank, XYZ class, value tier | SKU |
| `dim_warehouse`, `dim_supplier` | DAX `DISTINCT` | key |
| `position_policy` | DAX `SUMMARIZE`: demand and lead-time statistics, current reorder point | SKU × warehouse lane |
| `service_level` | DAX `DATATABLE`, disconnected slicer | 90% to 99.5% with z |

Relationships run one way from the dimensions to `fact_inventory` and `position_policy`.

- **ABC** ranks SKUs by revenue: A up to 80% of cumulative revenue, B up to 95%, C after that.
- **XYZ** classes the coefficient of variation of monthly demand: X at most 0.5, Y at most 1.0.
- **Value tier** is a two-group k-means on unit cost written in DAX. It tries every cut and keeps the one with the least within-group squared error. It agrees with the Python k-means in `notebooks/03_analysis.ipynb` on 49 of 50 SKUs.
- **Safety stock** is `z × √(L·σd² + d̄²·σL²)`. Reorder point = `d̄·L` + safety stock.

## Measures

The measures sit in `fact_inventory` in three folders that match the pages.

- **1 What:** Capital Held (the average daily inventory value, not a sum over days), Reorder Point Capital, Capital Above Reorder Point, Inventory Turnover, Days of Inventory, Fill Rate, Stockout Days, Reorder Trigger Rate, Story What.
- **2 Why:** Avg Demand CV, Predictable SKU Share, Forecast Bias, Forecast Error, Lead Time Variation, Current and Modeled Reorder Point, the two lead-time correlations, Cumulative Revenue Share, Story Why.
- **3 How:** Selected Service Level, Capital Released, Capital Added, Net Capital Change, Lanes To Lower and Raise, Simulated Lost Units, Simulated Stockout Days and Fill Rate, Projected Days of Inventory, A-Class 99% Premium, Story How.

## Reconciliation with Python

`python dashboard/reconcile_dax.py` runs while the project is open in Desktop. It queries the model's local engine and compares 20 DAX results with the same numbers computed in pandas: capital held, $523,456.79 of excess, the $41,036.27 A-class premium, ABC and XYZ labels, demand CV, the replay results and more. All 20 pass.
