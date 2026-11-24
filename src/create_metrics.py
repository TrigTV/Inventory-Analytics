"""
create_metrics.py
=================
Reusable inventory-analytics functions for Part 2 (segmentation & policy).
Pure, documented, unit-testable helpers — no I/O side effects except the
optional `build_processed_exports()` at the bottom.

Conventions
  - "period" for XYZ = calendar month (12 points/SKU) unless stated otherwise.
  - demand grain for safety stock = daily, per (sku_id, warehouse_id).
  - z-factors: 95% service -> 1.65, 99% -> 2.33.
"""
from __future__ import annotations
import pathlib
import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data_processed" / "inventory_clean.csv"
PROC = ROOT / "data_processed"

Z = {0.95: 1.65, 0.99: 2.33}   # service level -> z (normal quantile)


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
def load_clean(path: pathlib.Path = CLEAN) -> pd.DataFrame:
    """Load the cleaned dataset with parsed dates."""
    return pd.read_csv(path, parse_dates=["date"])


def sku_capital(df: pd.DataFrame) -> pd.Series:
    """Average inventory value per SKU on a typical day, summed across warehouses."""
    return (df.assign(v=df.on_hand_qty * df.unit_cost)
              .groupby(["sku_id", "date"]).v.sum()
              .groupby("sku_id").mean())


# ---------------------------------------------------------------------------
# ABC / XYZ segmentation
# ---------------------------------------------------------------------------
def abc_classify(revenue: pd.Series,
                 a_cut: float = 0.80, b_cut: float = 0.95) -> pd.Series:
    """Classify SKUs A/B/C by cumulative revenue share.

    A = SKUs making up the first `a_cut` (80%) of cumulative revenue,
    B = up to `b_cut` (95%), C = the remainder. Returns a Series of labels
    indexed like `revenue`.
    """
    r = revenue.sort_values(ascending=False)
    cum = r.cumsum() / r.sum()
    cls = pd.Series(np.where(cum <= a_cut, "A", np.where(cum <= b_cut, "B", "C")),
                    index=r.index, name="abc")
    return cls.reindex(revenue.index)


def periodic_demand(df: pd.DataFrame, freq: str = "M") -> pd.DataFrame:
    """Return demand per (sku_id, period) at the given pandas freq ('M','W')."""
    p = df.assign(period=df["date"].dt.to_period(freq))
    return (p.groupby(["sku_id", "period"])["units_sold"].sum()
             .reset_index(name="demand"))


def demand_cv(df: pd.DataFrame, freq: str = "M") -> pd.Series:
    """Coefficient of variation (sigma/mu) of periodic demand per SKU."""
    pdm = periodic_demand(df, freq)
    return pdm.groupby("sku_id")["demand"].agg(lambda x: x.std(ddof=1) / x.mean())


def xyz_classify_absolute(cv: pd.Series,
                          x_cut: float = 0.5, y_cut: float = 1.0) -> pd.Series:
    """Standard XYZ: X <= 0.5, Y <= 1.0, Z > 1.0 (defended textbook cutoffs)."""
    return pd.Series(np.where(cv <= x_cut, "X", np.where(cv <= y_cut, "Y", "Z")),
                     index=cv.index, name="xyz")


def xyz_classify_relative(cv: pd.Series) -> pd.Series:
    """Relative XYZ via terciles of CV. Use ONLY when absolute CV shows no spread
    (this synthetic dataset) so the 3x3 matrix has content for the policy demo.
    Clearly a dataset-relative split, not an absolute variability statement.
    """
    return pd.qcut(cv, 3, labels=["X", "Y", "Z"]).astype(str)


# ---------------------------------------------------------------------------
# Safety stock & reorder point
# ---------------------------------------------------------------------------
def safety_stock(z: float, lead_mean: float, demand_sd: float,
                 demand_mean: float, lead_sd: float | None = None) -> float:
    """Safety stock.

    Full formula (lead-time variability known):
        SS = z * sqrt(L * sigma_d^2 + d_bar^2 * sigma_L^2)
    Simplified (lead_sd None):
        SS = z * sigma_d * sqrt(L)
    """
    if lead_sd is None:
        return z * demand_sd * np.sqrt(lead_mean)
    return z * np.sqrt(lead_mean * demand_sd**2 + demand_mean**2 * lead_sd**2)


def reorder_point(demand_mean: float, lead_mean: float, ss: float) -> float:
    """ROP = mean demand over lead time + safety stock."""
    return demand_mean * lead_mean + ss


def safety_stock_table(df: pd.DataFrame, skus: list[str],
                       service_levels=(0.95, 0.99)) -> pd.DataFrame:
    """Per (sku, warehouse) safety stock & ROP at each service level, for `skus`.

    Demand stats are daily; lead-time stats come from the same (sku, wh) rows
    (lead time varies per record, giving sigma_L for the full formula).
    """
    sub = df[df["sku_id"].isin(skus)]
    rows = []
    for (sku, wh), g in sub.groupby(["sku_id", "warehouse_id"]):
        d_bar, d_sd = g["units_sold"].mean(), g["units_sold"].std(ddof=1)
        L, L_sd = g["lead_time_days"].mean(), g["lead_time_days"].std(ddof=1)
        cost = g["unit_cost"].iloc[0]
        rec = {"sku_id": sku, "warehouse_id": wh, "unit_cost": cost,
               "demand_mean": d_bar, "demand_sd": d_sd,
               "lead_mean": L, "lead_sd": L_sd}
        for sl in service_levels:
            ss = safety_stock(Z[sl], L, d_sd, d_bar, L_sd)
            rec[f"ss_{int(sl*100)}"] = ss
            rec[f"rop_{int(sl*100)}"] = reorder_point(d_bar, L, ss)
            rec[f"ss_value_{int(sl*100)}"] = ss * cost
        rows.append(rec)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Forecast baseline
# ---------------------------------------------------------------------------
def naive_mae(series: pd.Series) -> float:
    """MAE of a naive (last-period) forecast: |y_t - y_{t-1}| averaged."""
    return series.diff().abs().mean()


def moving_avg_mae(series: pd.Series, window: int = 4) -> float:
    """MAE of a trailing moving-average forecast."""
    fc = series.shift(1).rolling(window).mean()
    err = (series - fc).abs()
    return err.mean()


# ---------------------------------------------------------------------------
# Feature matrix for clustering (Part 2.4)
# ---------------------------------------------------------------------------
def sku_feature_matrix(df: pd.DataFrame) -> pd.DataFrame:
    """One row per SKU with features for k-means/PCA."""
    rev = df.assign(rev=df.units_sold * df.unit_price).groupby("sku_id").rev.sum()
    cogs = df.assign(c=df.units_sold * df.unit_cost).groupby("sku_id").c.sum()
    feat = pd.DataFrame({
        "mean_daily_demand": df.groupby("sku_id").units_sold.mean(),
        "demand_cv_month": demand_cv(df, "M"),
        "mean_lead_time": df.groupby("sku_id").lead_time_days.mean(),
        "lead_time_sd": df.groupby("sku_id").lead_time_days.std(ddof=1),
        "unit_cost": df.groupby("sku_id").unit_cost.mean(),
        "margin_pct": 1 - cogs / rev,
        "avg_inv_value": sku_capital(df),
        "annual_revenue": rev,
    })
    return feat


# ---------------------------------------------------------------------------
# Processed exports for Power BI (Part 2 deliverable / Part 3 input)
# ---------------------------------------------------------------------------
def build_processed_exports() -> dict[str, pathlib.Path]:
    """Write the summary CSVs Power BI consumes. Returns {name: path}."""
    df = load_clean()
    out = {}

    # sku_summary: one row per SKU with ABC/XYZ + core KPIs
    rev = df.assign(rev=df.units_sold * df.unit_price).groupby("sku_id").rev.sum()
    cogs = df.assign(c=df.units_sold * df.unit_cost).groupby("sku_id").c.sum()
    cvm = demand_cv(df, "M")
    sku = pd.DataFrame({
        "annual_revenue": rev.round(2),
        "annual_cogs": cogs.round(2),
        "avg_inv_value": sku_capital(df).round(2),
        "mean_daily_demand": df.groupby("sku_id").units_sold.mean().round(2),
        "demand_cv_month": cvm.round(3),
    })
    sku["inv_turns"] = (sku.annual_cogs / sku.avg_inv_value).round(2)
    sku["days_of_inventory"] = (df.date.nunique() * sku.avg_inv_value / sku.annual_cogs).round(1)
    sku["abc"] = abc_classify(rev)
    sku["xyz_absolute"] = xyz_classify_absolute(cvm)
    sku["xyz_relative"] = xyz_classify_relative(cvm)
    sku = sku.reset_index()
    out["sku_summary"] = PROC / "sku_summary.csv"
    sku.to_csv(out["sku_summary"], index=False)

    # warehouse_summary. NOTE: capital_held is POINT-IN-TIME (avg over days of the
    # daily total inventory value), NOT the sum over 365 snapshots which would
    # double-count days and inflate the figure ~365x.
    daily_cap = (df.groupby(["warehouse_id", "date"]).inventory_value.sum()
                   .groupby("warehouse_id").mean())
    wh = df.groupby("warehouse_id").agg(
        rows=("units_sold", "size"),
        total_demand=("units_sold", "sum"),
        avg_on_hand=("on_hand_qty", "mean"),
        avg_inv_value=("inventory_value", "mean"),
        below_reorder_pct=("below_reorder", "mean"),
    ).round(2)
    wh["capital_held"] = daily_cap.round(0)
    wh = wh.reset_index()
    out["warehouse_summary"] = PROC / "warehouse_summary.csv"
    wh.to_csv(out["warehouse_summary"], index=False)

    # supplier_summary: lead-time reliability
    sup = df.groupby("supplier_id").agg(
        shipments=("lead_time_days", "size"),
        lead_mean=("lead_time_days", "mean"),
        lead_sd=("lead_time_days", "std"),
        lead_max=("lead_time_days", "max"),
        skus_served=("sku_id", "nunique"),
    ).round(2)
    sup["lead_p90"] = df.groupby("supplier_id").lead_time_days.quantile(0.9).round(1)
    sup = sup.reset_index()
    out["supplier_summary"] = PROC / "supplier_summary.csv"
    sup.to_csv(out["supplier_summary"], index=False)

    return out


def build_analysis_exports() -> dict[str, pathlib.Path]:
    """Write the deeper analysis tables Power BI uses (matrix, safety stock,
    excess capital, clusters, monthly demand)."""
    from sklearn.preprocessing import StandardScaler
    from sklearn.cluster import KMeans
    df = load_clean()
    out = {}

    # ABC/XYZ matrix (counts + inventory value share) using RELATIVE xyz so the
    # 3x3 has content (absolute xyz is all-X for this synthetic data).
    rev = df.assign(rev=df.units_sold * df.unit_price).groupby("sku_id").rev.sum()
    cvm = demand_cv(df, "M")
    inv_val = sku_capital(df)
    seg = pd.DataFrame({"abc": abc_classify(rev),
                        "xyz": xyz_classify_relative(cvm),
                        "inv_value": inv_val})
    mat = seg.groupby(["abc", "xyz"]).agg(
        n_skus=("inv_value", "size"), inv_value=("inv_value", "sum")).reset_index()
    mat["inv_value_pct"] = (100 * mat.inv_value / mat.inv_value.sum()).round(1)
    out["abc_xyz_matrix"] = PROC / "abc_xyz_matrix.csv"
    mat.to_csv(out["abc_xyz_matrix"], index=False)

    # Safety stock & ROP for A-class SKUs at 95% and 99%.
    a_skus = abc_classify(rev)[abc_classify(rev) == "A"].index.tolist()
    ss = safety_stock_table(df, a_skus).round(2)
    out["safety_stock"] = PROC / "safety_stock.csv"
    ss.to_csv(out["safety_stock"], index=False)

    # Excess capital: persistent overstock above the reorder point, per (sku, wh).
    # target = reorder_point (demand-over-lead-time + buffer). Excess = avg on-hand
    # above target; excess_capital = excess_units * unit_cost.
    swh = df.groupby(["sku_id", "warehouse_id"]).agg(
        avg_on_hand=("on_hand_qty", "mean"),
        reorder_point=("reorder_point", "first"),
        unit_cost=("unit_cost", "first")).reset_index()
    swh["excess_units"] = (swh.avg_on_hand - swh.reorder_point).clip(lower=0)
    swh["excess_capital"] = (swh.excess_units * swh.unit_cost).round(2)
    swh = swh.sort_values("excess_capital", ascending=False)
    out["excess_stock"] = PROC / "excess_stock.csv"
    swh.round(2).to_csv(out["excess_stock"], index=False)

    # K-means clusters over standardized SKU features (k chosen by silhouette).
    from sklearn.metrics import silhouette_score
    feat = sku_feature_matrix(df).fillna(0)
    X = StandardScaler().fit_transform(feat)
    best_k, best_s = 3, -1
    for k in range(2, 7):
        lab = KMeans(n_clusters=k, n_init=10, random_state=42).fit_predict(X)
        s = silhouette_score(X, lab)
        if s > best_s:
            best_k, best_s = k, s
    labels = KMeans(n_clusters=best_k, n_init=10, random_state=42).fit_predict(X)
    feat_out = feat.copy()
    feat_out["cluster"] = labels
    out["sku_clusters"] = PROC / "sku_clusters.csv"
    feat_out.round(3).reset_index().to_csv(out["sku_clusters"], index=False)

    # Monthly demand per SKU (time-series visuals).
    md = periodic_demand(df, "M")
    md["period"] = md["period"].astype(str)
    out["monthly_demand"] = PROC / "monthly_demand.csv"
    md.to_csv(out["monthly_demand"], index=False)

    return out


if __name__ == "__main__":
    for name, p in {**build_processed_exports(), **build_analysis_exports()}.items():
        print(f"wrote {p.relative_to(ROOT)}")
