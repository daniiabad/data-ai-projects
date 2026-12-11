"""Smoke test for the synthetic generator: reproducible, incremental and consistent.
Run: python tests/test_generator.py"""
import csv
import hashlib
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src" / "generator"))
from generate_data import generate, next_day  # noqa: E402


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
    generate(a, "2025-03-03", "2025-03-14")
    generate(b, "2025-03-10", "2025-03-14")  # a sub-range...
    generate(b, "2025-03-03", "2025-03-09")  # ...then the rest: days are seeded independently
    assert digest(a) == digest(b), "same days must produce identical files"
    assert generate(a, "2025-03-03", "2025-03-14") == 0, "existing days are never rewritten"
    assert next_day(a) == "2025-03-17", "next working day skips the weekend"

    vehicles, passes, defects, repairs = (read(a, t) for t in ("vehicles", "checkpoint_passes", "defects", "repairs"))
    vins = {v["vin"] for v in vehicles}
    codes = {c["defect_code"] for c in read(a, "defect_catalog")}
    assert len(vins) == len(vehicles) and all(v.startswith("SYN") and len(v) == 17 for v in vins)
    assert {p["vin"] for p in passes} <= vins and {d["vin"] for d in defects} <= vins
    assert {d["defect_code"] for d in defects} <= codes
    repaired = {d["defect_id"] for d in defects if d["status"] == "Repaired"}
    assert {r["defect_id"] for r in repairs} == repaired, "exactly the repaired defects have a repair"
    assert all(r["end_ts"] > r["start_ts"] for r in repairs)
    assert len({d["defect_id"] for d in defects}) == len(defects)
    print(f"OK - {len(vehicles)} vehicles, {len(defects)} defects, {len(repairs)} repairs")
