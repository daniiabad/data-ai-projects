"""Synthetic end-of-line quality data for the Acme Motors assembly plant (Plant A).

Writes one folder per table with one CSV per production day:
    <out>/<table>/<YYYY-MM-DD>.csv      (defect_catalog -> <out>/defect_catalog/snapshot.csv)

Every day is generated from its own seed (seed + date), so a day always has the
same content no matter which range is requested. Existing day files are never
rewritten, which keeps Auto Loader ingestion incremental.

Usage (local backfill):  python generate_data.py --out ./landing
Usage (daily job):       python generate_data.py --out /Volumes/<catalog>/<schema>/landing --next-day
    --next-day lands the production day after the latest one already in <out>
    (a simulated clock: each run adds one new working day).

Standard library only.
"""
import argparse
import csv
import datetime as dt
import math
import os
import random
import string

MODELS = {  # model -> (share of production, base defects per unit at end of line)
    "Model A": (0.40, 1.5),
    "Model B": (0.30, 1.3),
    "Model C": (0.20, 1.7),  # launched 2025-03-03 with a ramp-up
    "Model D": (0.10, 1.4),
}
MODEL_C_LAUNCH = dt.date(2025, 3, 3)
PAINT_INCIDENT = (dt.date(2025, 4, 14), dt.date(2025, 4, 18))  # oven temperature drift
BODY_STYLES = ["Hatchback", "Sedan", "SUV"]
COLORS = ["White", "Black", "Silver", "Blue", "Red", "Grey"]
SHIFTS = {"Morning": 1.00, "Afternoon": 1.05, "Night": 1.18}
# Defects cluster on a minority of "problem" vehicles (most cars leave the line clean).
PROBLEM_SHARE = 0.33
CHECKPOINTS = [  # (code, mean defects if problem vehicle, mean if clean) - order of the route
    ("END_OF_LINE", 2.00, 0.00),
    ("FINAL_INSPECTION", 1.20, 0.08),
    ("ROAD_TEST", 0.45, 0.20),
    ("CUSTOMER_AUDIT", 0.90, 0.40),  # only a 6% sample of vehicles is audited
]
AUDIT_SAMPLE = 0.06
ORIGINS = ["Line", "Supplier", "Logistics", "Design"]
REPAIR_BAYS = [f"BAY-{i}" for i in range(1, 6)]
CATALOG = [  # (zone, defect type, severity weights Minor/Major/Critical, mean repair minutes)
    ("Paint", "Scratch", (80, 18, 2), 18), ("Paint", "Dirt inclusion", (85, 14, 1), 15),
    ("Paint", "Orange peel", (75, 23, 2), 25), ("Paint", "Run / sag", (70, 27, 3), 30),
    ("Body", "Dent", (70, 27, 3), 35), ("Body", "Panel gap", (60, 35, 5), 28),
    ("Body", "Sealer missing", (55, 38, 7), 22), ("Trim", "Loose clip", (85, 14, 1), 8),
    ("Trim", "Missing part", (50, 40, 10), 12), ("Trim", "Misaligned trim", (75, 23, 2), 14),
    ("Electrical", "Connector not seated", (45, 45, 10), 20), ("Electrical", "Warning light on", (30, 55, 15), 40),
    ("Electrical", "Software version", (40, 50, 10), 25), ("Chassis", "Torque out of spec", (20, 55, 25), 30),
    ("Chassis", "Wheel alignment", (50, 45, 5), 35), ("Powertrain", "Fluid leak", (15, 55, 30), 60),
    ("Powertrain", "Abnormal noise", (35, 55, 10), 45), ("Interior", "Squeak / rattle", (70, 28, 2), 30),
    ("Interior", "Seat stain", (85, 14, 1), 10), ("Glass", "Windshield chip", (40, 50, 10), 50),
]
ZONE_WEIGHT = {"Paint": 26, "Body": 18, "Trim": 16, "Electrical": 14, "Chassis": 8, "Powertrain": 5, "Interior": 9, "Glass": 4}


def poisson(rng, lam):
    """Knuth's algorithm; fine for the small means used here."""
    k, p, limit = 0, 1.0, math.exp(-lam)
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def vin(rng):
    return "SYN" + "".join(rng.choices(string.ascii_uppercase + string.digits, k=14))  # never a real VIN


def write(out, table, key, rows, cols):
    folder = os.path.join(out, table)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{key}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def catalog_rows():
    return [{"defect_code": f"D{i:03d}", "zone": z, "defect_type": t, "mean_repair_minutes": m}
            for i, (z, t, _, m) in enumerate(CATALOG, 1)]


def model_defect_factor(model, day):
    if model != "Model C":
        return 1.0
    weeks = (day - MODEL_C_LAUNCH).days / 7
    return 1.0 + 0.9 * math.exp(-weeks / 4)  # launch effect fades over ~2 months


def generate_day(day, seed=42, vehicles_per_day=260):
    """Return the four fact tables for one production day (Mon-Fri only)."""
    rng = random.Random(f"{seed}-{day.isoformat()}")
    ts = lambda d, minutes: dt.datetime(d.year, d.month, d.day) + dt.timedelta(minutes=minutes)
    models = [m for m in MODELS if m != "Model C" or day >= MODEL_C_LAUNCH]
    weights = [MODELS[m][0] for m in models]
    codes = list(range(len(CATALOG)))
    code_w = [ZONE_WEIGHT[z] for z, *_ in CATALOG]
    vehicles, passes, defects, repairs = [], [], [], []
    n = int(vehicles_per_day * rng.uniform(0.85, 1.1))
    for k in range(n):
        shift = list(SHIFTS)[k * 3 // n]
        model = rng.choices(models, weights)[0]
        pilot = model == "Model C" and day < MODEL_C_LAUNCH + dt.timedelta(days=21) and rng.random() < 0.3
        v = vin(rng)
        built = ts(day, 360 + k * (1440 - 360) // n)  # 06:00 onwards, evenly through 3 shifts
        vehicles.append({"vin": v, "model": model, "body_style": rng.choice(BODY_STYLES), "color": rng.choice(COLORS),
                         "is_pilot_build": "Y" if pilot else "N", "shift": shift, "build_ts": built.isoformat()})
        factor = MODELS[model][1] / 1.5 * model_defect_factor(model, day) * SHIFTS[shift] * (1.8 if pilot else 1.0)
        clock = built
        problem = rng.random() < min(0.95, PROBLEM_SHARE * factor)
        for cp, mean_problem, mean_clean in CHECKPOINTS:
            if cp == "CUSTOMER_AUDIT" and rng.random() > AUDIT_SAMPLE:
                break
            clock += dt.timedelta(minutes=rng.randint(20, 240))
            pass_id = f"P{len(passes) + 1:06d}-{day:%y%m%d}"
            passes.append({"pass_id": pass_id, "vin": v, "checkpoint": cp, "pass_ts": clock.isoformat()})
            paint_boost = 2.5 if PAINT_INCIDENT[0] <= day <= PAINT_INCIDENT[1] else 1.0
            for _ in range(poisson(rng, mean_problem * min(factor, 1.6) if problem else mean_clean)):
                c = rng.choices(codes, code_w)[0]
                zone, dtype, sev_w, rep_min = CATALOG[c]
                if zone != "Paint" and paint_boost > 1 and rng.random() < 0.5:
                    continue  # during the incident the extra volume is mostly paint
                sev = rng.choices(["Minor", "Major", "Critical"], sev_w)[0]
                lag = rng.randint(1, 15)
                # ~1 in 15 defects is logged by the station in the same second as the pass
                # (traceability checks): the edge case behind a `<` vs `<=` KPI bug.
                det = clock + dt.timedelta(minutes=lag if lag > 1 else 0)
                did = f"F{len(defects) + 1:06d}-{day:%y%m%d}"
                status = rng.choices(["Repaired", "Accepted", "Open"], [88, 7, 5])[0]
                defects.append({"defect_id": did, "vin": v, "defect_code": f"D{c + 1:03d}", "detected_at": cp,
                                "detected_ts": det.isoformat(), "severity": sev,
                                "origin": rng.choices(ORIGINS, [62, 23, 9, 6])[0], "status": status})
                if status == "Repaired":
                    start = det + dt.timedelta(minutes=rng.randint(5, 180))
                    minutes = max(3, int(rng.gauss(rep_min, rep_min * 0.35)))
                    repairs.append({"repair_id": f"R{len(repairs) + 1:06d}-{day:%y%m%d}", "defect_id": did,
                                    "repair_bay": rng.choice(REPAIR_BAYS), "start_ts": start.isoformat(),
                                    "end_ts": (start + dt.timedelta(minutes=minutes)).isoformat(),
                                    "outcome": rng.choices(["Fixed", "Part replaced"], [80, 20])[0]})
            # paint incident: extra paint defects at end of line
            if cp == "END_OF_LINE" and paint_boost > 1:
                for _ in range(poisson(rng, 0.9)):
                    c = rng.choice([i for i, row in enumerate(CATALOG) if row[0] == "Paint"])
                    did = f"F{len(defects) + 1:06d}-{day:%y%m%d}"
                    defects.append({"defect_id": did, "vin": v, "defect_code": f"D{c + 1:03d}", "detected_at": cp,
                                    "detected_ts": (clock + dt.timedelta(minutes=5)).isoformat(), "severity": "Minor",
                                    "origin": "Line", "status": "Repaired"})
                    start = clock + dt.timedelta(minutes=30)
                    repairs.append({"repair_id": f"R{len(repairs) + 1:06d}-{day:%y%m%d}", "defect_id": did,
                                    "repair_bay": rng.choice(REPAIR_BAYS), "start_ts": start.isoformat(),
                                    "end_ts": (start + dt.timedelta(minutes=CATALOG[c][3])).isoformat(), "outcome": "Fixed"})
    return {"vehicles": vehicles, "checkpoint_passes": passes, "defects": defects, "repairs": repairs}


COLUMNS = {
    "vehicles": ["vin", "model", "body_style", "color", "is_pilot_build", "shift", "build_ts"],
    "checkpoint_passes": ["pass_id", "vin", "checkpoint", "pass_ts"],
    "defects": ["defect_id", "vin", "defect_code", "detected_at", "detected_ts", "severity", "origin", "status"],
    "repairs": ["repair_id", "defect_id", "repair_bay", "start_ts", "end_ts", "outcome"],
}


def generate(out, start="2025-01-01", end="2025-06-30", seed=42):
    """Write every missing working day in [start, end]. Returns the number of days written."""
    write(out, "defect_catalog", "snapshot", catalog_rows(), ["defect_code", "zone", "defect_type", "mean_repair_minutes"])
    day, last, written = dt.date.fromisoformat(start), dt.date.fromisoformat(end), 0
    while day <= last:
        key = day.isoformat()
        if day.weekday() < 5 and not os.path.exists(os.path.join(out, "vehicles", f"{key}.csv")):
            for table, rows in generate_day(day, seed).items():
                write(out, table, key, rows, COLUMNS[table])
            written += 1
        day += dt.timedelta(days=1)
    return written


def next_day(out, default="2025-06-30"):
    folder = os.path.join(out, "vehicles")
    days = sorted(f[:10] for f in os.listdir(folder)) if os.path.isdir(folder) else []
    d = dt.date.fromisoformat(days[-1] if days else default) + dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d.isoformat()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default="2025-01-01")
    ap.add_argument("--end", default="2025-06-30")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--next-day", action="store_true", help="land only the day after the latest one in --out")
    a = ap.parse_args()
    if a.next_day and os.path.isdir(os.path.join(a.out, "vehicles")):
        d = next_day(a.out)
        n = generate(a.out, d, d, a.seed)
    else:  # first run: full backfill
        n = generate(a.out, a.start, a.end, a.seed)
    print(f"{n} production day(s) written to {a.out}")
