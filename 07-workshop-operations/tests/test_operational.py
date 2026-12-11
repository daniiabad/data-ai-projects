"""End-to-end test of the operational model and its migration (standard library only).

1. Business rules live in the database: each rule is tried with a row that breaks it and must be refused.
2. A sync that fails half-way leaves the database exactly as it was (one transaction).
3. Migration: trial load + cutover from legacy exports full of incidents, validated against the
   clean source; a second sync of the same snapshot changes nothing.

Run: python tests/test_operational.py
"""
import pathlib
import sqlite3
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
for sub in ("generator", "legacy", "migration"):
    sys.path.insert(0, str(ROOT / "src" / sub))
import generate_data  # noqa: E402
import make_legacy_export  # noqa: E402
import migrate  # noqa: E402


def refused(db, sql, *args):
    try:
        db.execute(sql, args)
    except sqlite3.IntegrityError as e:
        return str(e)
    raise AssertionError(f"accepted a row that breaks a rule: {sql} {args}")


with tempfile.TemporaryDirectory() as tmp:
    truth = f"{tmp}/truth"
    generate_data.generate(truth, start="2025-09-01", end="2025-10-31", daily_appointments=6)
    db = migrate.connect(":memory:")
    initial, _ = migrate.clean(make_legacy_export.export(truth, migrate.dt.date(2025, 10, 20))[0])
    final, fixes = migrate.clean(make_legacy_export.export(truth)[0])
    migrate.delta_sync(db, initial)
    counts = migrate.delta_sync(db, final)
    assert counts["appointments"][2] == 12, "the test rows of the trial load are deleted at cutover"
    assert all(v == (0, 0, 0) for v in migrate.delta_sync(db, final).values()), "second sync must change nothing"
    for name, value, expected in migrate.validate(db, truth):
        assert expected is None or value == expected, f"{name}: {value} != {expected}"
    assert fixes["duplicate repairs removed"] > 0 and fixes["zero durations recomputed"] > 0 and fixes["parts with stock corrected"] > 0

    # 1. business rules enforced by the database
    a = db.execute("SELECT appointment_id, customer_id FROM appointments WHERE status = 'Invoiced' LIMIT 1").fetchone()
    r = db.execute("SELECT repair_id, appointment_id, operation_id, mechanic, start_ts FROM repairs LIMIT 1").fetchone()
    i = db.execute("SELECT appointment_id, campaign_code FROM invoices LIMIT 1").fetchone()
    po = db.execute("SELECT po_line_id, qty_ordered FROM purchase_orders LIMIT 1").fetchone()
    rules = {
        "double click: same repair twice": refused(db, "INSERT INTO repairs (repair_id, appointment_id, operation_id, mechanic, start_ts, not_applicable) "
                                                       "VALUES ('REP-x', ?, ?, ?, ?, 0)", *r[1:]),
        "two invoices for one vehicle and campaign": refused(db, "INSERT INTO invoices VALUES ('INV-x', 'INV-x', '2025-10-01', ?, ?)", *i),
        "invoiced without a closing time": refused(db, "UPDATE appointments SET closed_ts = NULL WHERE appointment_id = ?", a[0]),
        "unknown status": refused(db, "UPDATE appointments SET status = 'Done' WHERE appointment_id = ?", a[0]),
        "zero minutes on a finished repair": refused(db, "UPDATE repairs SET actual_minutes = 0 WHERE repair_id = ?", r[0]),
        "end before start": refused(db, "UPDATE repairs SET end_ts = '2000-01-01T00:00:00', actual_minutes = 5 WHERE repair_id = ?", r[0]),
        "negative stock": refused(db, "UPDATE parts SET stock_on_hand = -1 WHERE rowid = 1"),
        "receive more than ordered": refused(db, "UPDATE purchase_orders SET qty_received = ? WHERE po_line_id = ?", po[1] + 1, po[0]),
        "warranty labour line with a part quantity": refused(db, "INSERT INTO warranty_lines VALUES ('W-x', ?, 'LABOUR', 'L1', 20, 1, 'DRAFT')", a[0]),
        "repair of an appointment that does not exist": refused(db, "INSERT INTO repairs (repair_id, appointment_id, operation_id, mechanic, start_ts, not_applicable) "
                                                                     "VALUES ('REP-y', 'APT-none', ?, 'M', '2025-01-01', 0)", r[2]),
    }

    # audit trail: a status change is logged
    before = db.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
    db.execute("UPDATE appointments SET status = 'Pending invoicing' WHERE appointment_id = ? AND status = 'Invoiced'", (a[0],))
    assert db.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == before + 1

    # 2. atomic sync: break the last table of the snapshot, nothing may change
    snapshot = {t: [dict(x) for x in rows] for t, rows in final.items()}
    snapshot["appointments"].append(dict(snapshot["appointments"][0], appointment_id="APT-new", repair_order_no=None))
    snapshot["receipts"][0]["po_line_id"] = "PO-does-not-exist"
    rows_before = db.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
    try:
        migrate.delta_sync(db, snapshot)
        raise AssertionError("a snapshot with an orphan must be refused")
    except sqlite3.IntegrityError:
        pass
    assert db.execute("SELECT COUNT(*) FROM appointments").fetchone()[0] == rows_before, "half a sync was written"

print(f"OK - migration validated, {len(rules)} business rules refused by the database, audit and atomic sync checked")
