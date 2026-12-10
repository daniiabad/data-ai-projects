"""Smoke test for the synthetic generator: reproducible and consistent.
Run: python tests/test_generator.py"""
import csv
import hashlib
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src" / "generator"))
from generate_data import generate  # noqa: E402


def read(folder, table):
    rows = []
    for f in sorted((pathlib.Path(folder) / table).glob("*.csv")):
        with open(f, encoding="utf-8") as h:
            rows += list(csv.DictReader(h))
    return rows


def digest(folder):
    h = hashlib.sha256()
    for f in sorted(pathlib.Path(folder).rglob("*.csv")):
        h.update(f.relative_to(folder).as_posix().encode() + f.read_bytes())
    return h.hexdigest()


with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
    kw = dict(seed=7, start="2025-01-01", end="2025-03-31", daily_appointments=20)
    generate(a, **kw)
    generate(b, **kw)
    assert digest(a) == digest(b), "same seed must produce identical files"

    appts = read(a, "appointments")
    assert appts and all(r["vin"].startswith("SYN") and len(r["vin"]) == 17 for r in appts)
    ids = {r["appointment_id"] for r in appts}
    invoices = read(a, "invoices")
    assert all(r["appointment_id"] in ids for r in invoices), "invoice without appointment"
    keys = [(r["appointment_id"], r["campaign_code"]) for r in invoices]
    assert len(keys) == len(set(keys)), "a vehicle must not be invoiced twice for the same campaign"
    invoiced = {r["appointment_id"] for r in appts if r["status"] == "Invoiced"}
    assert {k[0] for k in keys} == invoiced, "every invoiced appointment has invoices and vice versa"
    repairs = read(a, "repairs")
    assert all(r["appointment_id"] in ids for r in repairs)
    assert all(r["mechanic"].startswith("MECH-") for r in repairs), "mechanics are pseudonymous codes"
    assert all(int(p["stock_on_hand"]) >= 0 for p in read(a, "parts")), "stock can never go negative"
print("generator tests passed")
