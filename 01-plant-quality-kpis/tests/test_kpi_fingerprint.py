"""KPI fingerprint: regression test for any change to the generator or the KPI rules.

Recomputes the daily KPIs (vehicles inspected, defects per unit, first-pass yield, critical defects)
from freshly generated data and compares them, day by day, with the committed baseline
tests/kpi_fingerprint.csv. A refactor must not move a single number; an intended change is
accepted explicitly by regenerating the baseline with --update and reviewing the diff in git.

Run: python tests/test_kpi_fingerprint.py [--update]
"""
import collections
import csv
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "generator"))
from generate_data import generate  # noqa: E402

BASELINE = ROOT / "tests" / "kpi_fingerprint.csv"
INLINE = {"END_OF_LINE", "FINAL_INSPECTION"}


def rows(folder, table):
    for f in sorted((pathlib.Path(folder) / table).glob("*.csv")):
        with open(f, encoding="utf-8") as h:
            yield from csv.DictReader(h)


def fingerprint(folder):
    """Same rules as gold_vehicle_quality and the metric view (all builds, by inspection date)."""
    inspected = {p["vin"]: p["pass_ts"][:10] for p in rows(folder, "checkpoint_passes") if p["checkpoint"] == "FINAL_INSPECTION"}
    inline, critical = collections.Counter(), collections.Counter()
    for d in rows(folder, "defects"):
        if d["detected_at"] in INLINE:
            inline[d["vin"]] += 1
            critical[d["vin"]] += d["severity"] == "Critical"
    days = collections.defaultdict(list)
    for vin, day in inspected.items():
        days[day].append(vin)
    return [{"inspection_date": day, "vehicles": len(v),
             "dpu": f"{sum(inline[x] for x in v) / len(v):.6f}",
             "fpy": f"{sum(inline[x] == 0 for x in v) / len(v):.6f}",
             "critical_per_100": f"{100 * sum(critical[x] for x in v) / len(v):.6f}"} for day, v in sorted(days.items())]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        generate(tmp)
        current = fingerprint(tmp)
    if "--update" in sys.argv:
        with open(BASELINE, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(current[0]))
            w.writeheader()
            w.writerows(current)
        print(f"baseline written: {len(current)} days")
        return
    with open(BASELINE, encoding="utf-8") as f:
        baseline = {r["inspection_date"]: r for r in csv.DictReader(f)}
    diffs = [(r["inspection_date"], k, baseline.get(r["inspection_date"], {}).get(k), str(v))
             for r in current for k, v in r.items() if baseline.get(r["inspection_date"], {}).get(k) != str(v)]
    diffs += [(d, "missing day", "present", None) for d in baseline.keys() - {r["inspection_date"] for r in current}]
    for d in diffs[:20]:
        print("DIFF", *d)
    assert not diffs, f"{len(diffs)} KPI values moved - review them, then run with --update if the change is intended"
    print(f"OK - {len(current)} days x 4 KPIs identical to the baseline")


if __name__ == "__main__":
    main()
