# Databricks notebook source
"""Synthetic data generator for the Acme Motors service center (Plant A).

Writes one folder per table with monthly CSV partitions, mimicking an incremental
export of the operational workshop system:  <out>/<table>/<YYYY-MM>.csv

Pure standard library, fixed seed -> byte-identical output on every run.

Usage (local):       python generate_data.py --out ./landing
Usage (Databricks):  python generate_data.py --out /Volumes/<catalog>/<schema>/landing
"""
import argparse
import csv
import datetime as dt
import os
import random
import string
from collections import defaultdict

STATUSES = ["Not arrived", "Pending repair", "Pending invoicing", "Invoiced", "Cancelled"]
ARRIVAL = ["Scheduled", "Walk-in", "Tow truck", "Transporter"]
CUSTOMER_TYPES = ["FLEET", "RENTAL", "INSTITUTIONAL", "PRIVATE"]
BRANDS = ["Acme", "Acme Sport", "Acme Utility"]
# fictitious model line-up: (model, brand, segment, powertrain weights Petrol/Diesel/Hybrid/Electric, launch year)
MODELS = [
    ("Vela", "Acme", "City car", [55, 5, 30, 10], 2019),
    ("Terra", "Acme", "Compact SUV", [35, 20, 35, 10], 2020),
    ("Nova", "Acme", "Family hatchback", [40, 25, 30, 5], 2018),
    ("Orion", "Acme Sport", "Coupe", [70, 0, 25, 5], 2021),
    ("Lumo", "Acme", "Electric crossover", [0, 0, 0, 100], 2022),
    ("Atlas", "Acme Utility", "Van", [15, 70, 10, 5], 2017),
    ("Ridge", "Acme Utility", "Pick-up", [30, 60, 10, 0], 2019),
]
POWERTRAINS = ["Petrol", "Diesel", "Hybrid", "Electric"]
REGIONS = ["North", "South", "East", "West", "Central"]
CATEGORIES = [("Safety recall", "High"), ("Emissions", "Medium"), ("Software update", "Medium"), ("Quality improvement", "Low")]
OP_TYPES = ["Inspection", "Software update", "Part replacement", "Adjustment"]
MECHANICS = [f"MECH-{i:02d}" for i in range(1, 15)]
UNITS = ["ea", "dL", "cl"]


def rid(rng, n=8):
    return "".join(rng.choices(string.ascii_lowercase + string.digits, k=n))


def vin(rng):
    # 17 chars, synthetic prefix "SYN" so it can never collide with a real VIN
    return "SYN" + "".join(rng.choices(string.ascii_uppercase + string.digits, k=14))


def write(out, table, rows, date_col):
    """Write rows grouped by month of date_col (dims go to a single 'snapshot' file)."""
    if not rows:
        return
    parts = defaultdict(list)
    for r in rows:
        key = r[date_col][:7] if date_col else "snapshot"
        parts[key].append(r)
    folder = os.path.join(out, table)
    os.makedirs(folder, exist_ok=True)
    cols = list(rows[0].keys())
    for key, part in sorted(parts.items()):
        with open(os.path.join(folder, f"{key}.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(part)


def generate(out, seed=42, start="2024-01-01", end="2025-12-31", daily_appointments=70):
    rng = random.Random(seed)
    d0, d1 = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    ts = lambda d, h=8, m=0: dt.datetime(d.year, d.month, d.day, h, m).isoformat()

    # ---------- dimensions ----------
    customers = []
    for i in range(1, 61):
        ctype = rng.choices(CUSTOMER_TYPES, weights=[45, 30, 10, 15])[0]
        name = f"Private customer {i:03d}" if ctype == "PRIVATE" else f"Acme Partner {i:03d} {rng.choice(['Fleet', 'Rentals', 'Logistics', 'Services'])}"
        customers.append({"customer_id": f"C{i:04d}", "customer_name": name, "customer_type": ctype, "active": "Y" if rng.random() > 0.05 else "N"})

    parts = []
    for i in range(1, 401):
        parts.append({
            "part_id": f"PT-{i:05d}", "part_ref": f"P{rng.randint(10_000_000, 99_999_999)}",
            "description": f"{rng.choice(['Bracket', 'Seal', 'Sensor', 'Harness', 'Clip', 'Module', 'Hose', 'Label', 'Filter', 'Bolt kit'])} {i:03d}",
            "stock_on_hand": 0, "min_stock": rng.choice([0, 2, 5, 10, 20]), "bin_location": f"{rng.choice('ABCDEF')}{rng.randint(1, 30)}",
            "unit_price": round(rng.uniform(0.5, 350), 2), "unit": rng.choices(UNITS, weights=[90, 7, 3])[0], "active": "Y",
        })
    stock = {p["part_id"]: rng.randint(5, 60) for p in parts}

    campaigns, operations, campaign_parts, campaign_model = [], [], [], {}
    for i in range(1, 81):
        code = "".join(rng.choices(string.ascii_uppercase + string.digits, k=3))
        model = rng.choice(MODELS)
        category, severity = rng.choices(CATEGORIES, weights=[25, 20, 35, 20])[0]
        if category == "Safety recall" and rng.random() < 0.3:
            severity = "Critical"
        campaigns.append(code)
        campaign_model[code] = model
        for j in range(1, rng.randint(1, 4) + 1):
            op_id = f"OP-{i:03d}-{j}"
            op_type = "Software update" if category == "Software update" else rng.choice(OP_TYPES)
            operations.append({"operation_id": op_id, "campaign_code": code,
                               "campaign_description": f"{model[0]} {category.lower()} {code} - {op_type.lower()}",
                               "brand": model[1], "vehicle_model": model[0], "campaign_category": category, "severity": severity,
                               "labour_code": f"L{rng.randint(1000, 9999)}", "operation_type": op_type,
                               "est_minutes": rng.choice([12, 18, 24, 30, 42, 60, 90])})
            for k, p in enumerate(rng.sample(parts, rng.choice([0, 1, 1, 2, 3])), 1):
                campaign_parts.append({"line_id": f"{op_id}-{k}", "operation_id": op_id, "part_ref": p["part_ref"],
                                       "quantity": rng.choice([1, 1, 1, 2, 4]), "unit": p["unit"]})
    ops_by_campaign = defaultdict(list)
    for o in operations:
        ops_by_campaign[o["campaign_code"]].append(o)
    parts_by_op = defaultdict(list)
    for cp in campaign_parts:
        parts_by_op[cp["operation_id"]].append(cp)
    part_by_ref = {p["part_ref"]: p for p in parts}
    skill = {m: rng.uniform(0.86, 1.14) for m in MECHANICS}  # some mechanics beat the standard time, others do not
    hot = rng.sample(campaigns, 12)  # a few high-volume campaigns, the rest long-tail

    # ---------- facts ----------
    appts, repairs, invoices, movements, warranty, sales, pos, receipts, home, wforms = ([] for _ in range(10))
    or_seq, inv_seq, consumed = defaultdict(int), defaultdict(int), defaultdict(int)
    day, n_mov = d0, 0

    def ensure_stock(p, qty, when):
        """Rush order from the distributor when a repair or sale needs more than is on hand."""
        nonlocal n_mov
        short = qty - stock[p["part_id"]]
        if short <= 0:
            return
        q = short + 2 * max(p["min_stock"], 3)
        line = f"PO-RUSH-{when:%Y%m%d}-{p['part_id']}-{rid(rng, 4)}"
        pos.append({"po_line_id": line, "po_number": f"PO-RUSH-{when:%Y%m%d}", "supplier": "Distributor", "part_id": p["part_id"],
                    "part_ref": p["part_ref"], "qty_ordered": q, "unit_cost": round(p["unit_price"] * 0.8, 2), "order_date": when.isoformat(),
                    "qty_received": q, "line_status": "COMPLETE"})
        receipts.append({"receipt_id": f"RC-{rid(rng, 10)}", "po_line_id": line, "part_ref": p["part_ref"], "qty_received": q,
                         "receipt_date": when.isoformat()})
        n_mov += 1
        movements.append({"movement_id": f"MV-{n_mov:07d}", "movement_date": when.isoformat(), "part_id": p["part_id"],
                          "part_ref": p["part_ref"], "movement_type": "IN", "quantity": q, "repair_id": ""})
        stock[p["part_id"]] += q
    while day <= d1:
        if day.weekday() < 5:
            season = 1.15 if day.month in (3, 4, 5, 10) else 0.9 if day.month == 8 else 1.0
            for _ in range(max(0, int(rng.gauss(daily_appointments * season, 8)))):
                cust = rng.choice(customers)
                first = rng.choice(hot) if rng.random() < 0.6 else rng.choice(campaigns)
                model = campaign_model[first]
                same_model = [c for c in campaigns if campaign_model[c] is model and c != first]
                camps = [first] + rng.sample(same_model, min(len(same_model), rng.choice([0, 0, 0, 1, 2])))
                powertrain = rng.choices(POWERTRAINS, weights=model[3])[0]
                model_year = rng.randint(model[4], min(day.year, model[4] + 6))
                age = (d1 - day).days
                if rng.random() < 0.04:
                    status = "Cancelled"
                elif rng.random() < 0.06 and age > 2:
                    status = "Not arrived" if age < 30 else "Cancelled"
                elif age < 2:
                    status = "Not arrived"
                elif age < 6:
                    status = rng.choice(["Pending repair", "Pending invoicing"])
                elif age < 15:
                    status = rng.choices(["Pending invoicing", "Invoiced"], weights=[3, 7])[0]
                else:
                    status = "Invoiced"
                aid = f"APT-{day:%Y%m%d}-{rid(rng)}"
                v = vin(rng)
                hour = rng.choice([8, 8, 9, 9, 10, 11, 12, 15, 16])
                entry = ts(day, hour, rng.choice([0, 15, 30, 45]))
                ro_number, closed = "", ""
                if status in ("Pending repair", "Pending invoicing", "Invoiced"):
                    or_seq[day.year] += 1
                    ro_number = f"RO-{day.year}-{or_seq[day.year]:05d}"
                if status in ("Pending invoicing", "Invoiced"):
                    closed = ts(day + dt.timedelta(days=rng.choices([0, 1, 2, 3, 5, 8], weights=[30, 30, 15, 10, 10, 5])[0]), 17)
                appts.append({"appointment_id": aid, "vin": v, "customer_id": cust["customer_id"], "entry_ts": entry, "closed_ts": closed,
                              "campaign_codes": ",".join(camps), "status": status,
                              "odometer_km": max(300, int(rng.gauss(18_000 * max(1, day.year - model_year + 1), 9_000))),
                              "repair_order_no": ro_number, "arrival_type": rng.choices(ARRIVAL, weights=[70, 15, 8, 7])[0],
                              "vehicle_model": model[0], "brand": model[1], "segment": model[2], "powertrain": powertrain,
                              "model_year": model_year, "dealer_region": rng.choices(REGIONS, weights=[22, 25, 15, 18, 20])[0],
                              "csat_score": (min(5, max(1, round(rng.gauss(4.3 if len(camps) == 1 else 3.9, 0.7)))) if status == "Invoiced" and rng.random() < 0.45 else "")})
                if status in ("Not arrived", "Cancelled"):
                    continue
                for code in camps:
                    for op in ops_by_campaign[code]:
                        done = status != "Pending repair" or rng.random() < 0.4
                        start_ts = dt.datetime.fromisoformat(entry) + dt.timedelta(minutes=rng.randint(10, 240))
                        mech = rng.choice(MECHANICS)
                        real = max(5, int(op["est_minutes"] * rng.lognormvariate(0, 0.22) / skill[mech]))
                        not_applicable = rng.random() < 0.03
                        rep_id = f"REP-{rid(rng, 10)}"
                        repairs.append({"repair_id": rep_id, "appointment_id": aid, "vin": v, "operation_id": op["operation_id"],
                                        "labour_code": op["labour_code"], "campaign_code": code, "start_ts": start_ts.isoformat(),
                                        "end_ts": (start_ts + dt.timedelta(minutes=real)).isoformat() if done else "",
                                        "actual_minutes": real if done else "", "mechanic": mech,
                                        "not_applicable": "Y" if not_applicable else "N"})
                        if done and not not_applicable:
                            for cp in parts_by_op[op["operation_id"]]:
                                p = part_by_ref[cp["part_ref"]]
                                ensure_stock(p, cp["quantity"], day)
                                stock[p["part_id"]] -= cp["quantity"]
                                consumed[p["part_id"]] += cp["quantity"]
                                n_mov += 1
                                movements.append({"movement_id": f"MV-{n_mov:07d}", "movement_date": day.isoformat(), "part_id": p["part_id"],
                                                  "part_ref": p["part_ref"], "movement_type": "OUT", "quantity": cp["quantity"], "repair_id": rep_id})
                    if status == "Invoiced":
                        inv_seq[day.year] += 1
                        ops = ops_by_campaign[code]
                        invoices.append({"invoice_id": f"INV-{rid(rng, 10)}", "invoice_no": f"INV-{day.year}-{inv_seq[day.year]:06d}",
                                         "invoice_date": min(d1, dt.date.fromisoformat(closed[:10]) + dt.timedelta(days=rng.choices([0, 1, 2, 3, 5, 8], weights=[25, 30, 20, 12, 8, 5])[0])).isoformat(),
                                         "appointment_id": aid, "vin": v, "campaign_code": code,
                                         "operations_count": len(ops), "est_minutes_total": sum(o["est_minutes"] for o in ops)})
                if rng.random() < 0.08:  # warranty work outside campaigns
                    for _ in range(rng.randint(1, 3)):
                        is_labour = rng.random() < 0.6
                        p = rng.choice(parts)
                        warranty.append({"line_id": f"WAR-{rid(rng, 10)}", "appointment_id": aid, "vin": v, "line_type": "LABOUR" if is_labour else "PART",
                                         "code": f"L{rng.randint(1000, 9999)}" if is_labour else p["part_ref"],
                                         "hundredths_hour": rng.choice([20, 40, 60, 100]) if is_labour else "", "quantity": "" if is_labour else rng.randint(1, 3),
                                         "mechanic": rng.choice(MECHANICS), "line_date": day.isoformat(),
                                         "status": "INVOICED" if status == "Invoiced" else rng.choice(["DRAFT", "DONE"])})
            # parts sold over the counter
            for _ in range(rng.choice([0, 0, 1, 2])):
                p = rng.choice(parts)
                q = rng.randint(1, 4)
                ensure_stock(p, q, day)
                stock[p["part_id"]] -= q
                consumed[p["part_id"]] += q
                n_mov += 1
                movements.append({"movement_id": f"MV-{n_mov:07d}", "movement_date": day.isoformat(), "part_id": p["part_id"], "part_ref": p["part_ref"],
                                  "movement_type": "COUNTER_SALE", "quantity": q, "repair_id": ""})
                sales.append({"sale_id": f"SALE-{rid(rng, 10)}", "sale_date": day.isoformat(), "part_id": p["part_id"], "part_ref": p["part_ref"],
                              "units": q, "unit_price": p["unit_price"], "amount": round(q * p["unit_price"], 2)})
        # weekly replenishment on Mondays: order what is below 2x minimum
        if day.weekday() == 0:
            po_no = f"PO-{day:%Y%m%d}"
            for p in parts:
                # order up to ~3 weeks of average demand when stock drops below ~40% of that target
                rate = consumed[p["part_id"]] / ((day - d0).days + 1)
                target = max(2 * max(p["min_stock"], 3), int(rate * 21) + 1)
                need = target - stock[p["part_id"]] if stock[p["part_id"]] < 0.4 * target else 0
                if need > 0:
                    line = f"{po_no}-{p['part_id']}"
                    recv_day = day + dt.timedelta(days=rng.choice([2, 3, 4, 7]))
                    received = need if recv_day <= d1 and rng.random() > 0.05 else 0
                    pos.append({"po_line_id": line, "po_number": po_no, "supplier": rng.choice(["Factory", "Distributor"]), "part_id": p["part_id"],
                                "part_ref": p["part_ref"], "qty_ordered": need, "unit_cost": round(p["unit_price"] * 0.7, 2), "order_date": day.isoformat(),
                                "qty_received": received, "line_status": "COMPLETE" if received else "PENDING"})
                    if received:
                        stock[p["part_id"]] += received
                        receipts.append({"receipt_id": f"RC-{rid(rng, 10)}", "po_line_id": line, "part_ref": p["part_ref"], "qty_received": received,
                                         "receipt_date": recv_day.isoformat()})
                        n_mov += 1
                        movements.append({"movement_id": f"MV-{n_mov:07d}", "movement_date": recv_day.isoformat(), "part_id": p["part_id"],
                                          "part_ref": p["part_ref"], "movement_type": "IN", "quantity": received, "repair_id": ""})
            if rng.random() < 0.3:  # parts shipped to the home-repair partner
                for p in rng.sample(parts, rng.randint(1, 4)):
                    sent = rng.randint(1, 6)
                    home.append({"line_id": f"HR-{rid(rng, 10)}", "order_no": f"HR-{day:%Y%m%d}", "ship_date": day.isoformat(), "part_id": p["part_id"],
                                 "part_ref": p["part_ref"], "units_sent": sent, "units_returned": rng.randint(0, sent),
                                 "line_status": rng.choice(["PENDING", "PARTIAL", "COMPLETE", "CLOSED"])})
        if day.weekday() < 5 and rng.random() < 0.35:
            wforms.append({"form_id": f"WF-{rid(rng, 10)}", "form_date": day.isoformat(), "vin": vin(rng), "inspection_minutes": rng.choice([30, 45, 60, 90])})
        day += dt.timedelta(days=1)

    for p in parts:
        p["stock_on_hand"] = stock[p["part_id"]]

    tables = {
        "customers": (customers, None), "parts": (parts, None), "operations": (operations, None), "campaign_parts": (campaign_parts, None),
        "appointments": (appts, "entry_ts"), "repairs": (repairs, "start_ts"), "invoices": (invoices, "invoice_date"),
        "stock_movements": (movements, "movement_date"), "warranty_lines": (warranty, "line_date"), "parts_sales": (sales, "sale_date"),
        "purchase_orders": (pos, "order_date"), "receipts": (receipts, "receipt_date"), "home_repair": (home, "ship_date"),
        "warranty_form": (wforms, "form_date"),
    }
    for name, (rows, date_col) in tables.items():
        write(out, name, rows, date_col)
    return {name: len(rows) for name, (rows, _) in tables.items()}


def _in_databricks_notebook():
    try:
        dbutils  # noqa: F821  (injected in Databricks notebooks)
        return True
    except NameError:
        return False


if _in_databricks_notebook():
    dbutils.widgets.text("out", "")  # noqa: F821
    for t, n in generate(dbutils.widgets.get("out")).items():  # noqa: F821
        print(f"{t:18} {n:8,}")
elif __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="./landing")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--start", default="2024-01-01")
    ap.add_argument("--end", default="2025-12-31")
    ap.add_argument("--daily", type=int, default=70, help="average appointments per working day")
    a = ap.parse_args()
    for t, n in generate(a.out, a.seed, a.start, a.end, a.daily).items():
        print(f"{t:18} {n:8,}")
