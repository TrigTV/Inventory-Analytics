-- ============================================================================
-- 01_schema.sql  —  Normalized schema for the inventory analytics database
-- Engine: SQLite 3
-- ----------------------------------------------------------------------------
-- Design notes
--   Grain of the source is (SKU, Warehouse, Date), verified unique.
--   Functional dependencies discovered in Part 0:
--     (sku_id, warehouse_id) -> supplier_id, unit_cost, unit_price, reorder_point
--   => those stable attributes are lifted into a dim_sku_warehouse dimension,
--      instead of repeating them on 91k fact rows (2NF/3NF).
--   region and lead_time_days VARY per record (audit A2) -> they stay on the fact.
--   CHECK constraints below encode the Part 0 audit rules so bad data cannot load.
-- Run order: 01_schema -> 02_load -> 03_quality_audit -> 04_kpi_queries.
-- ============================================================================

PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS fact_inventory;
DROP TABLE IF EXISTS load_rejects;
DROP TABLE IF EXISTS dim_sku_warehouse;
DROP TABLE IF EXISTS dim_sku;
DROP TABLE IF EXISTS dim_warehouse;
DROP TABLE IF EXISTS dim_supplier;

-- ---------------------------------------------------------------------------
-- Dimensions
-- ---------------------------------------------------------------------------
CREATE TABLE dim_sku (
    sku_id   TEXT PRIMARY KEY              -- e.g. 'SKU_1'. No product name/category in source.
);

CREATE TABLE dim_warehouse (
    warehouse_id TEXT PRIMARY KEY          -- e.g. 'WH_1'. Region is NOT an attribute here (audit A2).
);

CREATE TABLE dim_supplier (
    supplier_id TEXT PRIMARY KEY           -- e.g. 'SUP_1'. Lead time varies per shipment -> lives on fact.
);

-- The (SKU x Warehouse) sourcing/pricing dimension: one row per stocked pair.
CREATE TABLE dim_sku_warehouse (
    sku_id        TEXT NOT NULL REFERENCES dim_sku(sku_id),
    warehouse_id  TEXT NOT NULL REFERENCES dim_warehouse(warehouse_id),
    supplier_id   TEXT NOT NULL REFERENCES dim_supplier(supplier_id),
    unit_cost     REAL    NOT NULL,
    unit_price    REAL    NOT NULL,
    reorder_point INTEGER NOT NULL,
    PRIMARY KEY (sku_id, warehouse_id),
    CHECK (unit_cost > 0),             -- no free/negative cost
    CHECK (unit_price >= unit_cost),   -- price must cover cost (audit: 0 violations)
    CHECK (reorder_point >= 0)
);

-- ---------------------------------------------------------------------------
-- Fact: one row per (SKU, Warehouse, Date)
-- ---------------------------------------------------------------------------
CREATE TABLE fact_inventory (
    sku_id            TEXT    NOT NULL,
    warehouse_id      TEXT    NOT NULL,
    obs_date          TEXT    NOT NULL,          -- ISO 'YYYY-MM-DD'
    region            TEXT    NOT NULL,          -- per-record attribute (audit A2), not a dimension
    supplier_id       TEXT    NOT NULL REFERENCES dim_supplier(supplier_id),
    units_sold        INTEGER NOT NULL,          -- realized demand
    on_hand_qty       INTEGER NOT NULL,          -- inventory at period close
    lead_time_days    INTEGER NOT NULL,          -- varies per shipment -> gives sigma_L
    reorder_point     INTEGER NOT NULL,
    order_qty         INTEGER NOT NULL,          -- units ordered this period (0 on ~94.5% of rows)
    unit_cost         REAL    NOT NULL,
    unit_price        REAL    NOT NULL,
    promo_flag        INTEGER NOT NULL,
    stockout_flag_raw INTEGER NOT NULL,          -- constant 0 in source (audit A1); kept for lineage
    demand_forecast   REAL    NOT NULL,
    PRIMARY KEY (sku_id, warehouse_id, obs_date),
    FOREIGN KEY (sku_id, warehouse_id)
        REFERENCES dim_sku_warehouse(sku_id, warehouse_id),
    -- CHECK constraints = the Part 0 audit rules, enforced at write time:
    CHECK (units_sold      >= 0),
    CHECK (on_hand_qty     >= 0),   -- audit: no negative inventory
    CHECK (lead_time_days  >  0),   -- audit: lead time must be positive
    CHECK (order_qty       >= 0),
    CHECK (promo_flag      IN (0,1)),
    CHECK (demand_forecast >= 0)
);

CREATE INDEX ix_fact_sku  ON fact_inventory(sku_id);
CREATE INDEX ix_fact_date ON fact_inventory(obs_date);
CREATE INDEX ix_fact_wh   ON fact_inventory(warehouse_id);

-- Rejected-row log for the load step (constraints handled, never disabled).
CREATE TABLE load_rejects (
    reject_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    reason     TEXT NOT NULL,
    raw_row    TEXT,
    logged_at  TEXT DEFAULT CURRENT_TIMESTAMP
);
