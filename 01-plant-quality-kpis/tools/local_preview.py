"""Local preview of the gold layer and KPIs with pandas (no Databricks needed).

Re-implements gold_vehicle_quality / gold_defects and the metric-view measures, prints the
headline numbers and draws the charts in images/. Used to check the business rules and the
answers expected from the Genie sample questions before deploying.

Run: python src/generator/generate_data.py --out ./landing && python tools/local_preview.py ./landing
"""
import pathlib
import sys

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

LANDING = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "landing")
IMAGES = pathlib.Path(__file__).resolve().parents[1] / "images"
read = lambda t: pd.concat(pd.read_csv(f) for f in sorted((LANDING / t).glob("*.csv")))

vehicles = read("vehicles").assign(is_pilot_build=lambda d: d.is_pilot_build == "Y")
passes = read("checkpoint_passes").assign(pass_ts=lambda d: pd.to_datetime(d.pass_ts))
repairs = read("repairs").assign(repair_minutes=lambda d: (pd.to_datetime(d.end_ts) - pd.to_datetime(d.start_ts)).dt.total_seconds() // 60)

# gold_defects
defects = (read("defects").merge(read("defect_catalog"), on="defect_code", how="left")
           .merge(vehicles[["vin", "model", "shift", "is_pilot_build"]], on="vin")
           .merge(repairs[["defect_id", "repair_minutes"]], on="defect_id", how="left"))
defects["detection_date"] = pd.to_datetime(defects.detected_ts).dt.normalize()
defects["is_inline"] = defects.detected_at.isin(["END_OF_LINE", "FINAL_INSPECTION"])

# gold_vehicle_quality
fi = passes[passes.checkpoint == "FINAL_INSPECTION"].groupby("vin").pass_ts.min().rename("final_inspection_ts")
aud = passes[passes.checkpoint == "CUSTOMER_AUDIT"].vin.unique()
per_vin = defects.groupby("vin").agg(
    total_defects=("defect_id", "size"), inline_defects=("is_inline", "sum"),
    critical_defects=("severity", lambda s: ((s == "Critical") & defects.loc[s.index, "is_inline"]).sum()),
    audit_defects=("detected_at", lambda s: (s == "CUSTOMER_AUDIT").sum()),
    repaired_defects=("status", lambda s: (s == "Repaired").sum()))
vq = vehicles.set_index("vin").join(fi).join(per_vin).fillna({c: 0 for c in per_vin.columns}).reset_index()
vq["is_inspected"] = vq.final_inspection_ts.notna()
vq["is_audited"] = vq.vin.isin(aud)
vq["inspection_date"] = vq.final_inspection_ts.dt.normalize()
prod = vq[vq.is_inspected & ~vq.is_pilot_build]


def kpis(g):
    return pd.Series({"vehicles": len(g), "dpu": g.inline_defects.sum() / len(g),
                      "fpy": (g.inline_defects == 0).mean(), "critical_per_100": 100 * g.critical_defects.sum() / len(g)})


print("Rows:", {t: len(x) for t, x in [("vehicles", vehicles), ("passes", passes), ("defects", defects), ("repairs", repairs)]})
print("Overall:", kpis(prod).round(3).to_dict())
print("Repair rate:", round(vq.repaired_defects.sum() / vq.total_defects.sum(), 3),
      "| audit DPU:", round(vq[vq.is_audited].audit_defects.sum() / vq.is_audited.sum(), 2),
      "| avg repair min:", round(repairs.repair_minutes.mean(), 1))
monthly = prod.groupby(prod.inspection_date.dt.to_period("M")).apply(kpis, include_groups=False)
print(monthly.round(3))
print(prod.groupby("shift").apply(kpis, include_groups=False).round(3))
mc = vq[vq.is_inspected & (vq.model == "Model C")]
print("Model C pilot vs regular:\n", mc.groupby("is_pilot_build").apply(kpis, include_groups=False).round(3))

IMAGES.mkdir(exist_ok=True)
plt.rcParams.update({"figure.dpi": 120, "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})
BLUE, ORANGE, GREY = "#2b6cb0", "#dd6b20", "#a0aec0"

# 1. monthly DPU and FPY
fig, ax = plt.subplots(figsize=(8, 3.6))
x = monthly.index.astype(str)
ax.bar(x, monthly.dpu, color=BLUE, label="Defects per unit")
ax.set_ylabel("Defects per unit")
ax2 = ax.twinx()
ax2.plot(x, 100 * monthly.fpy, color=ORANGE, marker="o", label="First-pass yield %")
ax2.set_ylabel("First-pass yield %")
ax2.spines["top"].set_visible(False)
ax.set_title("Plant A - monthly in-line quality (synthetic data, pilot builds excluded)", loc="left")
fig.legend(loc="upper right", bbox_to_anchor=(0.9, 0.88), frameon=False)
fig.tight_layout(); fig.savefig(IMAGES / "kpi_monthly.png"); plt.close(fig)

# 2. Model C launch curve vs other models
wk = lambda g: g.groupby(g.inspection_date.dt.to_period("W").dt.start_time).apply(lambda s: s.inline_defects.mean(), include_groups=False)
fig, ax = plt.subplots(figsize=(8, 3.6))
ax.plot(wk(prod[prod.model == "Model C"]), color=ORANGE, marker=".", label="Model C (launched 2025-03-03)")
ax.plot(wk(prod[prod.model != "Model C"]), color=GREY, label="Models A, B, D")
ax.set_ylabel("Defects per unit"); ax.legend(frameon=False)
ax.set_title("New-model launch: weekly defects per unit", loc="left")
fig.tight_layout(); fig.savefig(IMAGES / "model_launch.png"); plt.close(fig)

# 3. Pareto of in-line defect types
inl = defects[defects.is_inline & ~defects.is_pilot_build]
par = inl.groupby(["zone", "defect_type"]).size().sort_values(ascending=False).head(12)
fig, ax = plt.subplots(figsize=(8, 4))
labels = [f"{z} - {t}" for z, t in par.index]
ax.barh(labels[::-1], par.values[::-1], color=BLUE)
cum = 100 * par.cumsum() / len(inl)
for i, (v, c) in enumerate(zip(par.values[::-1], cum.values[::-1])):
    ax.text(v, i, f"  {c:.0f}% cum.", va="center", fontsize=8, color=GREY)
ax.set_xlabel("In-line defects"); ax.set_title("Top 12 defect types (Pareto)", loc="left")
fig.tight_layout(); fig.savefig(IMAGES / "defect_pareto.png"); plt.close(fig)

# 4. daily paint defects (incident detection)
paint = inl[inl.zone == "Paint"].groupby("detection_date").size()
fig, ax = plt.subplots(figsize=(8, 3.2))
ax.plot(paint.index, paint.values, color=BLUE, lw=1)
top = paint[paint > paint.mean() * 1.8]
ax.scatter(top.index, top.values, color=ORANGE, zorder=3, label="> 1.8 x average")
ax.set_ylabel("Paint defects / day"); ax.legend(frameon=False)
ax.set_title("Daily paint defects - the spike Genie finds in question 6", loc="left")
fig.tight_layout(); fig.savefig(IMAGES / "paint_spike.png"); plt.close(fig)
print("Spike days:", [d.date().isoformat() for d in top.index])
print("charts written to", IMAGES)
