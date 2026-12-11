"""Two numbers the workshop manager asked for, from the operational data:

  growth   - rows per table over time against the 2,000-row limit of the spreadsheet backend
             (the app could only read the first 2,000 rows of a table): when does it break?
  capacity - weekly labour demand (minutes actually worked) against what one mechanic can give,
             so the plan says how many mechanics are needed each week

Run: python src/analytics/capacity.py <clean data folder>   -> prints the figures, draws images/capacity_growth.png
"""
import collections
import datetime as dt
import math
import pathlib
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "legacy"))
from make_legacy_export import read  # noqa: E402

ROW_LIMIT = 2000
HOURS_PER_MECHANIC = 37.5 * 0.85  # weekly contract hours x share that is bookable labour
TABLES = {"repairs": "start_ts", "stock_movements": "movement_date", "invoices": "invoice_date", "appointments": "entry_ts"}

folder = sys.argv[1]
rows = {t: sorted(r[c][:10] for r in read(folder, t)) for t, c in TABLES.items()}
first = min(v[0] for v in rows.values())
last = max(v[-1] for v in rows.values())
weeks = [dt.date.fromisoformat(first) + dt.timedelta(weeks=i) for i in range((dt.date.fromisoformat(last) - dt.date.fromisoformat(first)).days // 7 + 1)]
weeks.append(dt.date.fromisoformat(last))
cum = {t: [sum(d <= w.isoformat() for d in v) for w in weeks] for t, v in rows.items()}
for t, v in cum.items():
    crossing = next((w for w, n in zip(weeks, v) if n > ROW_LIMIT), None)
    print(f"{t:16} {v[-1]:6,} rows, limit crossed: {crossing or '-'}")

demand = collections.Counter()
for r in read(folder, "repairs"):
    if r["actual_minutes"]:
        demand[dt.date.fromisoformat(r["start_ts"][:10]) - dt.timedelta(days=dt.date.fromisoformat(r["start_ts"][:10]).weekday())] += int(r["actual_minutes"]) / 60
mondays = sorted(demand)[:-1]  # the last week is incomplete
hours = [demand[m] for m in mondays]
need = [math.ceil(h / HOURS_PER_MECHANIC) for h in hours]
print(f"labour hours/week: median {sorted(hours)[len(hours) // 2]:.0f}, peak {max(hours):.0f}; mechanics needed: {min(need)}-{max(need)}")

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 3.8))
for t, v in cum.items():
    ax1.plot(weeks, v, lw=2, label=t)
ax1.axhline(ROW_LIMIT, color="#E4572E", ls="--", lw=1.2)
ax1.text(weeks[0], ROW_LIMIT * 1.03, "2,000 rows: what the app could read from the spreadsheet", color="#E4572E", fontsize=8)
ax1.set_ylabel("rows (cumulative)")
ax1.set_title("Growth against the spreadsheet backend's limit", loc="left")
ax1.legend(frameon=False, fontsize=8)
ax2.bar(mondays, hours, width=5, color="#1F3A5F")
for m, h, n in zip(mondays, hours, need):
    ax2.text(m, h + 1, str(n), ha="center", fontsize=8)
ax2.set_ylabel("labour hours per week")
ax2.set_title("Labour demand (label = mechanics needed)", loc="left")
for ax in (ax1, ax2):
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(axis="x", labelrotation=30, labelsize=8)
fig.tight_layout()
fig.savefig(pathlib.Path(__file__).resolve().parents[2] / "images" / "capacity_growth.png", dpi=120)
print("written images/capacity_growth.png")
