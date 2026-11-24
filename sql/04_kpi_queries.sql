-- ============================================================================
-- 04_kpi_queries.sql  —  Inventory & supply-chain KPIs
-- Engine: SQLite 3
-- ----------------------------------------------------------------------------
-- 8 documented KPIs. Window functions / CTEs used in #4, #5, #6, #8.
-- stdev_samp() and p90() are user-defined aggregates registered by the runner.
-- "Category" is not present in the source, so category-level cuts are done by
-- warehouse (the coarsest grouping the data supports); noted where relevant.
-- Reference period: full year 2024 (365 days).
-- ============================================================================

-- KPI 1 — Inventory turnover & days of inventory, by SKU ----------------------
--   turnover = annual COGS / average inventory value ($);  days = 365 / turnover
--   Inventory value is summed across warehouses per day, then averaged over days.
WITH sku_day AS (
    SELECT sku_id, obs_date, SUM(on_hand_qty * unit_cost) AS day_value
    FROM fact_inventory
    GROUP BY sku_id, obs_date
),
sku_year AS (
    SELECT f.sku_id,
           SUM(f.units_sold * f.unit_cost) AS annual_cogs,
           (SELECT AVG(d.day_value) FROM sku_day d WHERE d.sku_id = f.sku_id) AS avg_inv_value
    FROM fact_inventory f
    GROUP BY f.sku_id
)
SELECT sku_id,
       ROUND(annual_cogs, 0)                            AS annual_cogs,
       ROUND(avg_inv_value, 0)                          AS avg_inv_value,
       ROUND(annual_cogs / avg_inv_value, 2)            AS inv_turns,
       ROUND(365 * avg_inv_value / annual_cogs, 1)      AS days_of_inventory
FROM sku_year
ORDER BY inv_turns DESC;

-- KPI 2 — Stockout proxy rate (audit A1: real stockouts = 0; proxy = periods
--         at/below reorder point) per SKU. Reported honestly as a proxy.
SELECT sku_id,
       COUNT(*)                                          AS periods,
       SUM(on_hand_qty <= reorder_point)                 AS at_risk_periods,
       ROUND(100.0 * AVG(on_hand_qty <= reorder_point), 2) AS at_risk_pct,
       SUM(demand_forecast > on_hand_qty)                AS true_stockouts
FROM fact_inventory
GROUP BY sku_id
ORDER BY at_risk_pct DESC;

-- KPI 3 — Fill-rate proxy: fraction of demand satisfiable from on-hand.
--         MIN(demand, on_hand) / demand.  (~100% here => overstocked.)
SELECT sku_id,
       SUM(units_sold)                                   AS total_demand,
       SUM(MIN(units_sold, on_hand_qty))                 AS fillable,
       ROUND(100.0 * SUM(MIN(units_sold, on_hand_qty)) / SUM(units_sold), 2) AS fill_rate_pct
FROM fact_inventory
GROUP BY sku_id
ORDER BY fill_rate_pct ASC;

-- KPI 4 — Rolling 4-week average demand per SKU  [WINDOW FUNCTION] ------------
WITH weekly AS (
    SELECT sku_id,
           strftime('%Y-%W', obs_date) AS week,
           SUM(units_sold)             AS week_demand
    FROM fact_inventory
    GROUP BY sku_id, strftime('%Y-%W', obs_date)
)
SELECT sku_id, week, week_demand,
       ROUND(AVG(week_demand) OVER (
                 PARTITION BY sku_id ORDER BY week
                 ROWS BETWEEN 3 PRECEDING AND CURRENT ROW), 1) AS rolling_4wk_avg
FROM weekly
ORDER BY sku_id, week;

-- KPI 5 — Lead-time statistics per supplier: mean, stddev, p90  [UDF aggregates]
SELECT supplier_id,
       COUNT(*)                          AS shipments,
       ROUND(AVG(lead_time_days), 2)     AS lead_mean,
       ROUND(stdev_samp(lead_time_days), 2) AS lead_sd,
       ROUND(p90(lead_time_days), 1)     AS lead_p90,
       MAX(lead_time_days)               AS lead_max
FROM fact_inventory
GROUP BY supplier_id
ORDER BY lead_mean DESC;

-- KPI 6 — Top-20 SKUs by revenue with running cumulative %  [WINDOW / ABC input]
WITH sku_rev AS (
    SELECT sku_id, SUM(units_sold * unit_price) AS revenue
    FROM fact_inventory
    GROUP BY sku_id
)
SELECT sku_id, ROUND(revenue, 0) AS revenue,
       RANK() OVER (ORDER BY revenue DESC)                          AS revenue_rank,
       ROUND(100.0 * revenue / SUM(revenue) OVER (), 2)             AS pct_of_total,
       ROUND(100.0 * SUM(revenue) OVER (ORDER BY revenue DESC)
                   / SUM(revenue) OVER (), 2)                        AS cum_pct
FROM sku_rev
ORDER BY revenue DESC
LIMIT 20;

-- KPI 7 — Dead / slow-moving stock: on-hand but little/no demand in the last 30
--         days of the series, with tied-up dollar value.  [CTE]
WITH bounds AS (SELECT MAX(obs_date) AS max_d FROM fact_inventory),
recent AS (
    SELECT f.sku_id, f.warehouse_id,
           SUM(f.units_sold)                AS demand_30d,
           AVG(f.on_hand_qty * f.unit_cost) AS avg_inv_value_30d
    FROM fact_inventory f, bounds b
    WHERE f.obs_date > date(b.max_d, '-30 days')
    GROUP BY f.sku_id, f.warehouse_id
)
SELECT sku_id, warehouse_id, demand_30d,
       ROUND(avg_inv_value_30d, 0) AS tied_up_dollars
FROM recent
WHERE demand_30d <= 5
ORDER BY tied_up_dollars DESC;

-- KPI 8 — Period-over-period (month) demand change, flag swings > +/-50%  [WINDOW LAG]
WITH monthly AS (
    SELECT sku_id,
           strftime('%Y-%m', obs_date) AS month,
           SUM(units_sold)             AS demand
    FROM fact_inventory
    GROUP BY sku_id, strftime('%Y-%m', obs_date)
)
SELECT sku_id, month, demand,
       LAG(demand) OVER (PARTITION BY sku_id ORDER BY month) AS prev_demand,
       ROUND(100.0 * (demand - LAG(demand) OVER (PARTITION BY sku_id ORDER BY month))
                   / LAG(demand) OVER (PARTITION BY sku_id ORDER BY month), 1) AS pct_change,
       CASE WHEN ABS(demand - LAG(demand) OVER (PARTITION BY sku_id ORDER BY month))
                 > 0.5 * LAG(demand) OVER (PARTITION BY sku_id ORDER BY month)
            THEN 1 ELSE 0 END AS swing_flag
FROM monthly
ORDER BY sku_id, month;
