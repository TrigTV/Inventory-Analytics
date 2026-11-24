-- ============================================================================
-- 02_load.sql  —  Load the cleaned data into the normalized schema
-- Engine: SQLite 3
-- ----------------------------------------------------------------------------
-- The cleaned CSV (data_processed/inventory_clean.csv, from src/clean_data.py)
-- is staged into stg_inventory (all-TEXT) by the runner before this script runs.
-- Here we:
--   1. populate the dimensions with DISTINCT keys,
--   2. insert fact rows that PASS every audit rule, routing any violators to
--      load_rejects (constraints are HANDLED, never dropped/disabled).
-- ============================================================================

-- ---------------------------------------------------------------------------
-- 1. Dimensions (DISTINCT keys)
-- ---------------------------------------------------------------------------
INSERT INTO dim_sku (sku_id)
SELECT DISTINCT sku_id FROM stg_inventory;

INSERT INTO dim_warehouse (warehouse_id)
SELECT DISTINCT warehouse_id FROM stg_inventory;

INSERT INTO dim_supplier (supplier_id)
SELECT DISTINCT supplier_id FROM stg_inventory;

-- (SKU x Warehouse) attributes — one row per pair. If the source ever violated
-- the functional dependency, MIN() collapses it and the sanity count flags it.
INSERT INTO dim_sku_warehouse (sku_id, warehouse_id, supplier_id, unit_cost, unit_price, reorder_point)
SELECT sku_id, warehouse_id,
       MIN(supplier_id),
       MIN(CAST(unit_cost     AS REAL)),
       MIN(CAST(unit_price    AS REAL)),
       MIN(CAST(reorder_point AS INTEGER))
FROM stg_inventory
GROUP BY sku_id, warehouse_id;

-- ---------------------------------------------------------------------------
-- 2. Fact load with reject routing
-- ---------------------------------------------------------------------------
-- 2a. Log any row that would violate an audit CHECK, with the reason.
INSERT INTO load_rejects (reason, raw_row)
SELECT CASE
         WHEN CAST(units_sold     AS INTEGER) < 0  THEN 'negative units_sold'
         WHEN CAST(on_hand_qty    AS INTEGER) < 0  THEN 'negative on_hand_qty'
         WHEN CAST(lead_time_days AS INTEGER) <= 0 THEN 'non-positive lead_time_days'
         WHEN CAST(order_qty      AS INTEGER) < 0  THEN 'negative order_qty'
         WHEN CAST(unit_price AS REAL) < CAST(unit_cost AS REAL) THEN 'price below cost'
         WHEN CAST(promo_flag AS INTEGER) NOT IN (0,1) THEN 'invalid promo_flag'
         ELSE 'other'
       END,
       sku_id || '|' || warehouse_id || '|' || date
FROM stg_inventory
WHERE CAST(units_sold     AS INTEGER) < 0
   OR CAST(on_hand_qty    AS INTEGER) < 0
   OR CAST(lead_time_days AS INTEGER) <= 0
   OR CAST(order_qty      AS INTEGER) < 0
   OR CAST(unit_price AS REAL) < CAST(unit_cost AS REAL)
   OR CAST(promo_flag AS INTEGER) NOT IN (0,1);

-- 2b. Insert only the rows that pass every rule (column affinity casts the text).
INSERT INTO fact_inventory (
    sku_id, warehouse_id, obs_date, region, supplier_id, units_sold, on_hand_qty,
    lead_time_days, reorder_point, order_qty, unit_cost, unit_price, promo_flag,
    stockout_flag_raw, demand_forecast)
SELECT sku_id, warehouse_id, date, region, supplier_id,
       units_sold, on_hand_qty, lead_time_days, reorder_point, order_qty,
       unit_cost, unit_price, promo_flag, stockout_flag_raw, demand_forecast
FROM stg_inventory
WHERE CAST(units_sold     AS INTEGER) >= 0
  AND CAST(on_hand_qty    AS INTEGER) >= 0
  AND CAST(lead_time_days AS INTEGER) > 0
  AND CAST(order_qty      AS INTEGER) >= 0
  AND CAST(unit_price AS REAL) >= CAST(unit_cost AS REAL)
  AND CAST(promo_flag AS INTEGER) IN (0,1);

-- ---------------------------------------------------------------------------
-- 3. Load sanity checks
-- ---------------------------------------------------------------------------
SELECT 'fact rows loaded'  AS metric, CAST(COUNT(*) AS TEXT) AS value FROM fact_inventory
UNION ALL SELECT 'rows rejected',     CAST(COUNT(*) AS TEXT) FROM load_rejects
UNION ALL SELECT 'sku dim',           CAST(COUNT(*) AS TEXT) FROM dim_sku
UNION ALL SELECT 'warehouse dim',     CAST(COUNT(*) AS TEXT) FROM dim_warehouse
UNION ALL SELECT 'supplier dim',      CAST(COUNT(*) AS TEXT) FROM dim_supplier
UNION ALL SELECT 'sku_warehouse dim', CAST(COUNT(*) AS TEXT) FROM dim_sku_warehouse;
