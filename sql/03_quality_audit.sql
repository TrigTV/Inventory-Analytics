-- ============================================================================
-- 03_quality_audit.sql  —  Data-integrity audit, in SQL
-- Engine: SQLite 3
-- Mirrors reports/audit_findings.md. Each block returns a labelled result so the
-- audit can be re-run against the live database at any time.
-- ============================================================================

-- A0. Row count & grain uniqueness (expect duplicates = 0) -------------------
SELECT 'rows' AS check_name, CAST(COUNT(*) AS TEXT) AS value FROM fact_inventory
UNION ALL
SELECT 'duplicate grain keys',
       CAST(COUNT(*) - COUNT(DISTINCT sku_id || '|' || warehouse_id || '|' || obs_date) AS TEXT)
FROM fact_inventory;

-- A0b. Impossible values (all expected 0 thanks to CHECK constraints) --------
SELECT 'neg on_hand'       AS check_name, CAST(COUNT(*) AS TEXT) AS value FROM fact_inventory WHERE on_hand_qty < 0
UNION ALL SELECT 'non-pos lead time', CAST(COUNT(*) AS TEXT) FROM fact_inventory WHERE lead_time_days <= 0
UNION ALL SELECT 'neg units_sold',    CAST(COUNT(*) AS TEXT) FROM fact_inventory WHERE units_sold < 0
UNION ALL SELECT 'price < cost',      CAST(COUNT(*) AS TEXT) FROM fact_inventory WHERE unit_price < unit_cost;

-- A1. Stockout_Flag is degenerate (distinct values, expect 1) ----------------
SELECT 'A1 stockout_flag distinct values' AS check_name,
       CAST(COUNT(DISTINCT stockout_flag_raw) AS TEXT) AS value,
       CAST(MIN(stockout_flag_raw) AS TEXT) AS min_val,
       CAST(MAX(stockout_flag_raw) AS TEXT) AS max_val
FROM fact_inventory;

-- A2. Region not stable per warehouse (max distinct regions per SKU/WH pair) --
SELECT 'A2 max regions per (sku,wh) pair' AS check_name,
       CAST(MAX(region_ct) AS TEXT) AS value
FROM (
    SELECT sku_id, warehouse_id, COUNT(DISTINCT region) AS region_ct
    FROM fact_inventory
    GROUP BY sku_id, warehouse_id
);   -- value > 1 => region is a per-record attribute, not a location dimension

-- A3. Systemic overstocking (mean on-hand vs demand; rows where demand > on-hand)
SELECT 'A3 mean on-hand'           AS check_name, CAST(ROUND(AVG(on_hand_qty),1) AS TEXT) AS value FROM fact_inventory
UNION ALL SELECT 'A3 mean daily demand',   CAST(ROUND(AVG(units_sold),1) AS TEXT) FROM fact_inventory
UNION ALL SELECT 'A3 rows demand>on-hand', CAST(SUM(CASE WHEN demand_forecast > on_hand_qty THEN 1 ELSE 0 END) AS TEXT) FROM fact_inventory;

-- A4. order_qty is an event measure (share of zero-order rows) ----------------
SELECT 'A4 pct rows with order_qty=0' AS check_name,
       CAST(ROUND(100.0 * SUM(CASE WHEN order_qty = 0 THEN 1 ELSE 0 END) / COUNT(*), 1) AS TEXT) AS value
FROM fact_inventory;

-- A6. Time-series completeness per (SKU, WH): distinct days --------------------
SELECT 'A6 min days per series' AS check_name, CAST(MIN(days) AS TEXT) AS value FROM (
    SELECT sku_id, warehouse_id, COUNT(DISTINCT obs_date) AS days
    FROM fact_inventory GROUP BY sku_id, warehouse_id)
UNION ALL
SELECT 'A6 max days per series', CAST(MAX(days) AS TEXT) FROM (
    SELECT sku_id, warehouse_id, COUNT(DISTINCT obs_date) AS days
    FROM fact_inventory GROUP BY sku_id, warehouse_id);

-- Categorical cleanliness: list region / supplier values (expect no variants) -
SELECT 'regions'   AS field, group_concat(DISTINCT region)      AS values_seen FROM fact_inventory
UNION ALL
SELECT 'suppliers', group_concat(DISTINCT supplier_id)          FROM fact_inventory;
