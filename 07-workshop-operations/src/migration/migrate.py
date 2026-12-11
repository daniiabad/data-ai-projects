"""Migration of the workshop app from its spreadsheet backend to the relational model (src/operational/ddl.sql).

  clean(legacy)        fixes every incident of the legacy export (see src/legacy/make_legacy_export.py)
                       and returns the tables in the shape of the DDL, plus a count of each fix
  delta_sync(db, t)    makes the database equal to the cleaned snapshot: inserts, updates and
                       deletes per table, in ONE transaction (all or nothing), parents before
                       children; a second run with the same snapshot changes nothing
  validate(db, truth)  compares the database with the clean source of truth

Usage: python migrate.py --db workshop.db --legacy <initial export> [--legacy <final export>] --truth <clean folder>
Each --legacy is synced in turn (trial load, then cutover); validation runs after the last one.
"""
import argparse
import csv
import datetime as dt
import hashlib
import pathlib
import sqlite3
import sys
from collections import defaultdict
from zoneinfo import ZoneInfo

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "legacy"))
from make_legacy_export import read  # noqa: E402  (same CSV reader)

DDL = pathlib.Path(__file__).resolve().parents[1] / "operational" / "ddl.sql"
LOCAL = ZoneInfo("Europe/Berlin")
ORDER = {  # table -> primary key, in foreign-key order (parents first)
    "customers": "customer_id", "parts": "part_id", "operations": "operation_id", "campaign_parts": "line_id",
    "appointments": "appointment_id", "repairs": "repair_id", "invoices": "invoice_id", "stock_movements": "movement_id",
    "warranty_lines": "line_id", "purchase_orders": "po_line_id", "receipts": "receipt_id",
}


def utc(text):
    """'dd/mm/yyyy HH:MM' local time -> ISO UTC, the format of the operational model."""
    if not text:
        return None
    t = dt.datetime.strptime(text, "%d/%m/%Y %H:%M").replace(tzinfo=LOCAL)
    return t.astimezone(dt.timezone.utc).replace(tzinfo=None).isoformat()


def appointment_id(vin, entry):
    """Standard id: prefix + timestamp + short hash. Deterministic, so every snapshot maps the same way."""
    return f"APT-{entry[:16].replace('-', '').replace(':', '').replace('T', '')}-{hashlib.sha1((vin + entry).encode()).hexdigest()[:6]}"


def clean(legacy):
    fixes = defaultdict(int)
    t = {}
    t["customers"] = [dict(c, active=int(c["active"] == "Y")) for c in legacy["customers"]]
    t["operations"] = [{k: o[k] for k in ("operation_id", "campaign_code", "campaign_category", "severity", "vehicle_model",
                                          "labour_code", "operation_type", "est_minutes")} for o in legacy["operations"]]
    t["campaign_parts"] = [{k: c[k] for k in ("line_id", "operation_id", "part_ref", "quantity")} for c in legacy["campaign_parts"]]

    # 1. row-number keys -> standard ids, every child re-pointed
    new_id = {}
    t["appointments"] = []
    for a in legacy["appointments"]:
        entry = utc(a["entry_local"])
        new_id[a["row_no"]] = appointment_id(a["vin"], entry)
        t["appointments"].append({"appointment_id": new_id[a["row_no"]], "vin": a["vin"], "customer_id": a["customer_id"],
                                  "entry_ts": entry, "closed_ts": utc(a["closed_local"]), "campaign_codes": a["campaign_codes"],
                                  "status": a["status"], "repair_order_no": a["repair_order_no"] or None,
                                  "arrival_type": a["arrival_type"], "deleted_at": None})
    fixes["appointment ids standardised"] = len(new_id)

    # 2. duplicates (double click, closed twice): keep the first saved row per appointment and operation
    seen, repairs = set(), []
    for r in sorted(legacy["repairs"], key=lambda r: (utc(r["start_local"]), utc(r["end_local"]) or "")):  # stable sort
        key = (r["appointment_row"], r["operation_id"])
        if key in seen:
            fixes["duplicate repairs removed"] += 1
            continue
        seen.add(key)
        start, end = utc(r["start_local"]), utc(r["end_local"])
        minutes = None
        if r["minutes"]:
            minutes = round(float(r["minutes"]) * 0.6)  # 3. hundredths of an hour -> minutes
            fixes["hundredths converted to minutes"] += 1
            if minutes == 0:  # 4. timer not stopped: recompute from the timestamps
                minutes = int((dt.datetime.fromisoformat(end) - dt.datetime.fromisoformat(start)).total_seconds() // 60)
                fixes["zero durations recomputed"] += 1
        repairs.append({"repair_id": r["repair_id"], "appointment_id": new_id[r["appointment_row"]], "operation_id": r["operation_id"],
                        "mechanic": r["mechanic"], "start_ts": start, "end_ts": end, "actual_minutes": minutes,
                        "not_applicable": int(r["not_applicable"] == "Y"), "deleted_at": None})
    t["repairs"] = repairs

    t["invoices"] = [{"invoice_id": i["invoice_id"], "invoice_no": i["invoice_no"], "invoice_date": i["invoice_date"],
                      "appointment_id": new_id[i["appointment_row"]], "campaign_code": i["campaign_code"]} for i in legacy["invoices"]]
    t["warranty_lines"] = [{"line_id": w["line_id"], "appointment_id": new_id[w["appointment_row"]], "line_type": w["line_type"],
                            "code": w["code"], "hundredths_hour": int(w["hundredths_hour"]) if w["hundredths_hour"] else None,
                            "quantity": int(w["quantity"]) if w["quantity"] else None, "status": w["status"]} for w in legacy["warranty_lines"]]

    # 5. stock: give back what was consumed by the bill of materials of repairs that used no parts
    bom = defaultdict(list)
    for cp in t["campaign_parts"]:
        bom[cp["operation_id"]].append(cp)
    give_back = defaultdict(int)
    for r in repairs:
        if r["end_ts"] is None or r["not_applicable"]:
            for cp in bom[r["operation_id"]]:
                give_back[cp["part_ref"]] += int(cp["quantity"])
    t["parts"] = []
    for p in legacy["parts"]:
        fixes["parts with stock corrected"] += bool(give_back[p["part_ref"]])
        t["parts"].append({"part_id": p["part_id"], "part_ref": p["part_ref"], "description": p["description"],
                           "stock_on_hand": int(p["stock_on_hand"]) + give_back[p["part_ref"]], "min_stock": int(p["min_stock"]),
                           "bin_location": p["bin_location"], "unit_price": float(p["unit_price"]), "unit": p["unit"],
                           "active": int(p["active"] == "Y")})
    t["stock_movements"] = [{"movement_id": m["movement_id"], "movement_date": m["movement_date"], "part_ref": m["part_ref"],
                             "movement_type": m["movement_type"], "quantity": int(m["quantity"]), "repair_id": m["repair_id"] or None}
                            for m in legacy["stock_movements"]]
    t["purchase_orders"] = [{k: p[k] for k in ("po_line_id", "po_number", "supplier", "part_ref", "qty_ordered", "qty_received", "order_date")}
                            for p in legacy["purchase_orders"]]
    t["receipts"] = [{k: r[k] for k in ("receipt_id", "po_line_id", "qty_received", "receipt_date")} for r in legacy["receipts"]]
    return t, dict(fixes)


def read_export(folder):
    """The legacy export: one CSV per table."""
    out = {}
    for f in pathlib.Path(folder).glob("*.csv"):
        with open(f, encoding="utf-8") as h:
            out[f.stem] = list(csv.DictReader(h))
    return out


def connect(path):
    db = sqlite3.connect(path, isolation_level=None)  # explicit transactions below
    db.execute("PRAGMA foreign_keys = ON")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'appointments'").fetchone():
        db.executescript(DDL.read_text(encoding="utf-8"))
    return db


def delta_sync(db, tables):
    """Returns {table: (inserted, updated, deleted)}. All tables change together or not at all."""
    def norm(v):  # compare as the database stores it: '' is NULL, a NUMERIC 192.0 comes back as 192
        if v in ("", None):
            return None
        return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)
    plan = {}
    for table, pk in ORDER.items():
        cols = list(tables[table][0])
        src = {r[pk]: r for r in tables[table]}
        cur = {row[0]: row for row in db.execute(f"SELECT {pk}, {', '.join(cols)} FROM {table}")}
        ins = [r for k, r in src.items() if k not in cur]
        upd = [r for k, r in src.items() if k in cur and [norm(v) for v in cur[k][1:]] != [norm(r[c]) for c in cols]]
        plan[table] = (cols, pk, ins, upd, [k for k in cur if k not in src])
    db.execute("BEGIN")
    try:
        for table, (cols, pk, ins, upd, _) in plan.items():
            db.executemany(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                           [[r[c] for c in cols] for r in ins])
            sets = ", ".join(f"{c} = ?" for c in cols if c != pk)
            db.executemany(f"UPDATE {table} SET {sets} WHERE {pk} = ?", [[r[c] for c in cols if c != pk] + [r[pk]] for r in upd])
        for table, (_, pk, _, _, dele) in reversed(plan.items()):
            db.executemany(f"DELETE FROM {table} WHERE {pk} = ?", [[k] for k in dele])
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise sqlite3.IntegrityError("orphan rows")
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    return {t: (len(p[2]), len(p[3]), len(p[4])) for t, p in plan.items()}


def validate(db, truth):
    """[(check, value, expected)] - expected None means informative only."""
    q = lambda sql: db.execute(sql).fetchone()[0]
    ta = read(truth, "appointments")
    tid = {appointment_id(a["vin"], a["entry_ts"]): a for a in ta}
    db_a = {r[0]: r[1:] for r in db.execute("SELECT appointment_id, status, closed_ts FROM appointments")}
    tr = {r["repair_id"]: r for r in read(truth, "repairs")}
    db_r = {r[0]: r[1:] for r in db.execute("SELECT repair_id, end_ts, actual_minutes FROM repairs")}
    parts = {p["part_ref"]: p for p in read(truth, "parts")}
    db_p = dict(db.execute("SELECT part_ref, stock_on_hand FROM parts"))
    value = lambda stock: round(sum(stock[k] * float(parts[k]["unit_price"]) for k in parts), 2)
    return [
        ("appointments: rows vs source", len(db_a) - len(tid), 0),
        ("appointments: status or closing time different", sum(tid[k]["status"] != v[0] or (tid[k]["closed_ts"] or None) != v[1]
                                                               for k, v in db_a.items() if k in tid), 0),
        ("appointments: not in source", len(db_a.keys() - tid.keys()), 0),
        ("repairs: missing / extra", len(tr.keys() ^ db_r.keys()), 0),
        ("repairs: end time or minutes different", sum((tr[k]["end_ts"] or None) != v[0] or
                                                       (int(tr[k]["actual_minutes"]) if tr[k]["actual_minutes"] else None) != v[1]
                                                       for k, v in db_r.items() if k in tr), 0),
        ("invoices: missing / extra", len({i["invoice_id"] for i in read(truth, "invoices")} ^
                                          {r[0] for r in db.execute("SELECT invoice_id FROM invoices")}), 0),
        ("parts: stock different", sum(int(parts[k]["stock_on_hand"]) != v for k, v in db_p.items()), 0),
        ("stock value difference (cents)", round(100 * (value(db_p) - value({k: int(p["stock_on_hand"]) for k, p in parts.items()}))), 0),
        ("stock value (EUR)", value(db_p), None),
        ("orphan rows (foreign_key_check)", len(db.execute("PRAGMA foreign_key_check").fetchall()), 0),
        ("negative stock", q("SELECT COUNT(*) FROM parts WHERE stock_on_hand < 0"), 0),
        ("audit entries written", q("SELECT COUNT(*) FROM audit_log"), None),
    ]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--legacy", action="append", required=True)
    ap.add_argument("--truth", required=True)
    a = ap.parse_args()
    db = connect(a.db)
    tables = None
    for folder in a.legacy:
        legacy = read_export(folder)
        tables, fixes = clean(legacy)
        print(folder, "fixes:", fixes)
        print("sync (inserted, updated, deleted):", delta_sync(db, tables))
    print("re-sync of the same snapshot:", delta_sync(db, tables))
    ok = True
    for name, val, exp in validate(db, a.truth):
        good = exp is None or val == exp
        ok &= good
        print("OK  " if good else "FAIL", name, "=", val)
    sys.exit(0 if ok else 1)
