"""Turns the clean synthetic workshop data into what the app's spreadsheet backend actually held:
a workbook export with the data-quality incidents found during the project, so the migration in
src/migration/migrate.py has real problems to solve.

Incidents planted (each one found in production, see README "Data-quality incidents"):
  double_click   - the save button fired twice: the same repair stored twice, 2 seconds apart
  closed_twice   - the repair list showed only the first 500 rows, so a repair that was not visible
                   was closed a second time later: same repair, two closures
  hundredths     - the "minutes" column really held hundredths of an hour (the labour-time unit)
  zero_minutes   - the timer was not stopped: 0 minutes on a finished repair
  local_time     - timestamps stored as local-time text (dd/mm/yyyy HH:MM), not UTC
  row_number_ids - appointments keyed by workbook row number; repairs, invoices and warranty
                   lines point at that row number
  theoretical_stock - stock was decreased by the parts in the bill of materials of every repair
                   started, not by the parts actually used: undone and not-applicable repairs
                   still consumed stock, which ends up negative for some parts
Snapshot "initial" (as of the trial load) differs from "final" (cutover) the way a live system does:
fewer appointments, some still waiting for their invoice, and a few test rows deleted later.

Usage: python make_legacy_export.py --truth <clean folder> --out <legacy folder> [--as-of YYYY-MM-DD]
"""
import argparse
import csv
import datetime as dt
import hashlib
import os
import pathlib
from collections import defaultdict
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Europe/Berlin")
UTC = dt.timezone.utc


def read(folder, table):
    rows = []
    for f in sorted((pathlib.Path(folder) / table).glob("*.csv")):
        with open(f, encoding="utf-8") as h:
            rows += list(csv.DictReader(h))
    return rows


def write(folder, table, rows):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{table}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def pick(key, share):
    """Deterministic 'random' choice per key, so both snapshots get the same incidents."""
    return int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < share


def local(ts):
    """Clean timestamps are UTC; the workbook stored local-time text."""
    if not ts:
        return ""
    return dt.datetime.fromisoformat(ts).replace(tzinfo=UTC).astimezone(LOCAL).strftime("%d/%m/%Y %H:%M")


def export(truth, as_of=None):
    appts = sorted(read(truth, "appointments"), key=lambda a: (a["entry_ts"], a["appointment_id"]))
    row_no = {a["appointment_id"]: str(i) for i, a in enumerate(appts, 2)}  # row 1 is the header
    cut = as_of.isoformat() if as_of else "9999"
    rollback = (as_of - dt.timedelta(days=7)).isoformat() if as_of else "9999"
    keep = {a["appointment_id"] for a in appts if a["entry_ts"] < cut}
    not_yet_invoiced = {a["appointment_id"] for a in appts if rollback <= a["entry_ts"] < cut and a["status"] == "Invoiced"}

    out = {"appointments": [], "repairs": [], "invoices": [], "warranty_lines": []}
    for a in appts:
        if a["appointment_id"] not in keep:
            continue
        status = "Pending invoicing" if a["appointment_id"] in not_yet_invoiced else a["status"]
        out["appointments"].append({"row_no": row_no[a["appointment_id"]], "vin": a["vin"], "customer_id": a["customer_id"],
                                    "entry_local": local(a["entry_ts"]), "closed_local": local(a["closed_ts"]),
                                    "campaign_codes": a["campaign_codes"], "status": status,
                                    "repair_order_no": a["repair_order_no"], "arrival_type": a["arrival_type"]})
    if as_of:  # test rows typed during the trial, deleted before the cutover
        for i in range(12):
            out["appointments"].append({"row_no": str(900000 + i), "vin": f"SYNTEST{i:010d}", "customer_id": appts[0]["customer_id"],
                                        "entry_local": local(f"{rollback}T08:00:00"), "closed_local": "", "campaign_codes": "",
                                        "status": "Not arrived", "repair_order_no": "", "arrival_type": "Scheduled"})

    repairs = [r for r in read(truth, "repairs") if r["appointment_id"] in keep]
    theoretical = defaultdict(int)
    bom = defaultdict(list)
    for cp in read(truth, "campaign_parts"):
        bom[cp["operation_id"]].append(cp)
    incidents = defaultdict(int)
    for r in repairs:
        done = bool(r["end_ts"])
        minutes = int(r["actual_minutes"]) if done else None
        if done and pick("zero" + r["repair_id"], 0.015):
            minutes = 0
            incidents["zero_minutes"] += 1
        row = {"repair_id": r["repair_id"], "appointment_row": row_no[r["appointment_id"]], "operation_id": r["operation_id"],
               "mechanic": r["mechanic"], "start_local": local(r["start_ts"]), "end_local": local(r["end_ts"]),
               "minutes": "" if minutes is None else f"{minutes * 100 / 60:.2f}", "not_applicable": r["not_applicable"]}
        out["repairs"].append(row)
        if not done or r["not_applicable"] == "Y":  # the app consumed the bill of materials anyway
            for cp in bom[r["operation_id"]]:
                theoretical[cp["part_ref"]] += int(cp["quantity"])
        if pick("dbl" + r["repair_id"], 0.02):
            start = dt.datetime.fromisoformat(r["start_ts"]) + dt.timedelta(seconds=2)
            out["repairs"].append(dict(row, repair_id="REP-" + hashlib.sha1(("dbl" + r["repair_id"]).encode()).hexdigest()[:10],
                                       start_local=local(start.isoformat())))
            incidents["double_click"] += 1
        elif done and pick("twice" + r["repair_id"], 0.01):
            end = dt.datetime.fromisoformat(r["end_ts"]) + dt.timedelta(days=1)
            out["repairs"].append(dict(row, repair_id="REP-" + hashlib.sha1(("twice" + r["repair_id"]).encode()).hexdigest()[:10],
                                       end_local=local(end.isoformat())))
            incidents["closed_twice"] += 1

    for i in read(truth, "invoices"):
        if i["appointment_id"] in keep and i["appointment_id"] not in not_yet_invoiced:
            out["invoices"].append({"invoice_id": i["invoice_id"], "invoice_no": i["invoice_no"], "invoice_date": i["invoice_date"],
                                    "appointment_row": row_no[i["appointment_id"]], "campaign_code": i["campaign_code"]})
    for w in read(truth, "warranty_lines"):
        if w["appointment_id"] in keep:
            out["warranty_lines"].append({k: w[k] for k in ("line_id", "line_type", "code", "hundredths_hour", "quantity", "status")}
                                         | {"appointment_row": row_no[w["appointment_id"]]})

    out["parts"] = [dict(p, stock_on_hand=str(int(p["stock_on_hand"]) - theoretical[p["part_ref"]])) for p in read(truth, "parts")]
    incidents["theoretical_stock_parts"] = sum(1 for p in out["parts"] if theoretical[p["part_ref"]])
    incidents["negative_stock_parts"] = sum(1 for p in out["parts"] if int(p["stock_on_hand"]) < 0)
    kept_repairs = {r["repair_id"] for r in repairs}
    out["stock_movements"] = [m for m in read(truth, "stock_movements")
                              if m["movement_date"] < cut and (not m["repair_id"] or m["repair_id"] in kept_repairs)]
    out["purchase_orders"] = [p for p in read(truth, "purchase_orders") if p["order_date"] < cut]
    pos = {p["po_line_id"] for p in out["purchase_orders"]}
    out["receipts"] = [r for r in read(truth, "receipts") if r["po_line_id"] in pos and r["receipt_date"] < cut]
    for t in ("customers", "operations", "campaign_parts"):
        out[t] = read(truth, t)
    return out, dict(incidents)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--truth", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--as-of", type=dt.date.fromisoformat)
    a = ap.parse_args()
    tables, incidents = export(a.truth, a.as_of)
    for t, rows in tables.items():
        write(a.out, t, rows)
    print({t: len(r) for t, r in tables.items()}, incidents)
