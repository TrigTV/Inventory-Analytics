"""
reconcile_dax.py  —  Part 3 sanity check.

Recompute the Power BI DAX results in pandas and confirm they agree. The DAX
model is queried through the local engine of a running Power BI Desktop, so
open dashboard/Inventory.pbip and refresh it first (Windows only).

Run: python dashboard/reconcile_dax.py
"""
import json, pathlib, subprocess, sys, tempfile
import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import create_metrics as cm

QUERY_PS1 = r"""
param([string]$QueryFile)
Add-Type -Path "$env:ProgramFiles\Microsoft Power BI Desktop\bin\Microsoft.PowerBI.AdomdClient.dll" -ErrorAction SilentlyContinue
$ws = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\Power BI Desktop\AnalysisServicesWorkspaces" -Directory |
      Sort-Object LastWriteTime -Descending | Select-Object -First 1
$port = (Get-Content "$($ws.FullName)\Data\msmdsrv.port.txt" -Encoding Unicode).Trim()
$conn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection("Data Source=localhost:$port")
$conn.Open()
$cmd = $conn.CreateCommand(); $cmd.CommandText = Get-Content $QueryFile -Raw
$r = $cmd.ExecuteReader(); $rows = @()
while ($r.Read()) {
    $o = [ordered]@{}
    foreach ($i in 0..($r.FieldCount - 1)) { $o[$r.GetName($i)] = $r.GetValue($i) }
    $rows += [pscustomobject]$o
}
$conn.Close()
ConvertTo-Json @($rows) -Depth 3
"""


def dax(query: str) -> pd.DataFrame:
    with tempfile.TemporaryDirectory() as tmp:
        ps1, q = pathlib.Path(tmp, "query.ps1"), pathlib.Path(tmp, "query.dax")
        ps1.write_text(QUERY_PS1, encoding="utf-8")
        q.write_text(query, encoding="utf-8")
        out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1),
                              "-QueryFile", str(q)], capture_output=True, text=True)
    if not out.stdout.strip():
        sys.exit("DAX query failed. Is Inventory.pbip open and refreshed in Power BI Desktop?\n" + out.stderr[-2000:])
    return pd.DataFrame(json.loads(out.stdout)).rename(columns=lambda c: c.split("[")[-1].rstrip("]"))


df = cm.load_clean()
daily = df.groupby("date").inventory_value.sum()
rev = df.assign(r=df.units_sold * df.unit_price).groupby("sku_id").r.sum()
cv = cm.demand_cv(df)
abc = cm.abc_classify(rev)

lanes = df.groupby(["sku_id", "warehouse_id"]).agg(
    d=("units_sold", "mean"), dsd=("units_sold", "std"), L=("lead_time_days", "mean"),
    Lsd=("lead_time_days", "std"), rop=("reorder_point", "first"), cost=("unit_cost", "first")).reset_index()
ltd_sd = np.sqrt(lanes.L * lanes.dsd ** 2 + lanes.d ** 2 * lanes.Lsd ** 2)
rop95 = lanes.d * lanes.L + cm.Z[0.95] * ltd_sd
shift = lanes.rop - rop95
replay = df.merge(lanes.assign(shift=shift)[["sku_id", "warehouse_id", "shift"]])
replay_stock = (replay.on_hand_qty - replay["shift"]).clip(lower=0)
safety = pd.read_csv(ROOT / "data_processed" / "safety_stock.csv")

expected = {
    "Capital Held": daily.mean(),
    "Capital Above Reorder Point": pd.read_csv(ROOT / "data_processed" / "excess_stock.csv").excess_capital.sum(),
    "Inventory Turnover": df.cogs.sum() / daily.mean(),
    "Days of Inventory": df.date.nunique() * daily.mean() / df.cogs.sum(),
    "Fill Rate": np.minimum(df.units_sold, df.on_hand_qty).sum() / df.units_sold.sum(),
    "Stockout Days": (df.units_sold > df.on_hand_qty).sum(),
    "Reorder Trigger Rate": df.below_reorder.mean(),
    "Avg Demand CV": cv.mean(),
    "Current Reorder Point Lead Time Correlation": np.corrcoef(lanes.L, lanes.rop)[0, 1],
    "Modeled Reorder Point Lead Time Correlation": np.corrcoef(lanes.L, rop95)[0, 1],
    "Capital Released": (shift.clip(lower=0) * lanes.cost).sum(),
    "Capital Added": ((-shift).clip(lower=0) * lanes.cost).sum(),
    "Simulated Stockout Days": (replay.units_sold > replay.on_hand_qty - replay["shift"]).sum(),
    "Simulated Fill Rate": np.minimum(replay.units_sold, replay_stock).sum() / replay.units_sold.sum(),
    "A-Class 99% Premium": (safety.ss_value_99 - safety.ss_value_95).sum(),
    "Safety Stock Capital": (cm.Z[0.95] * ltd_sd * lanes.cost).sum(),
}
got = dax("EVALUATE ROW(" + ", ".join(f'"{m}", [{m}]' for m in expected) + ")").iloc[0]
if got.isna().any():
    sys.exit("The model has no data yet. Select Refresh in Power BI Desktop, then run this again.")

results = []
for name, want in expected.items():
    have = float(got[name])
    results.append((name, abs(have - want) <= max(1.0, abs(want) * 1e-6), f"dax={have:,.4f}  pandas={want:,.4f}"))

sku = dax("EVALUATE dim_sku").set_index("sku_id")
results += [
    ("ABC labels", (sku.ABC == abc.reindex(sku.index)).all(), sku.ABC.value_counts().sort_index().to_dict()),
    ("XYZ labels", (sku.XYZ == cm.xyz_classify_absolute(cv).reindex(sku.index)).all(), ""),
    ("Demand CV", np.allclose(sku["Demand CV"], cv.reindex(sku.index)), ""),
    ("Revenue", np.allclose(sku.Revenue, rev.reindex(sku.index)), ""),
]

for name, ok, detail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name:45s} {detail}")

clusters = pd.read_csv(ROOT / "data_processed" / "sku_clusters.csv").set_index("sku_id")
high = clusters.groupby("cluster").unit_cost.mean().idxmax()
agree = ((sku["Value Tier"] == "High value") == (clusters.cluster.reindex(sku.index) == high)).mean()
print(f"INFO  DAX value tier agrees with the Python k-means on {agree:.0%} of SKUs")

failed = sum(not ok for _, ok, _ in results)
print(f"\n{len(results) - failed}/{len(results)} checks passed")
sys.exit(1 if failed else 0)
