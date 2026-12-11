"""Build the Genie space definition (serialized_space v2) from genie/*.md.

Usage: python tools/build_genie_space.py [--catalog workspace] [--schema acme_quality]
Writes genie/space.json, ready for `databricks genie create-space` / `update-space`.
"""
import argparse, json, re, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLES = ["gold_defects", "gold_vehicle_quality"]
METRIC_VIEW = "quality_metrics"


def hexid(n: int, kind: str) -> str:
    # deterministic 32-hex ids so re-running gives the same file
    return uuid.uuid5(uuid.NAMESPACE_URL, f"acme-quality/{kind}/{n}").hex


def build(catalog: str, schema: str) -> dict:
    fq = lambda t: f"{catalog}.{schema}.{t}"
    md = (ROOT / "genie/sample_questions.md").read_text(encoding="utf-8")
    pairs = re.findall(r"^### \d+\. (.+?)\n```sql\n(.*?)```", md, re.S | re.M)
    assert len(pairs) >= 10, f"expected at least 10 sample questions, found {len(pairs)}"

    def qualify(sql: str) -> str:
        for t in TABLES + [METRIC_VIEW]:
            sql = re.sub(rf"\b(?<![.`]){t}\b", fq(t), sql)
        return sql.strip()

    inst = (ROOT / "genie/instructions.md").read_text(encoding="utf-8")
    general = inst.split("## General instructions (paste into the space)")[1].split("## Sample questions")[0].strip()

    return {
        "version": 2,
        "config": {"sample_questions": sorted(
            [{"id": hexid(i, "sample"), "question": [q]} for i, (q, _) in enumerate(pairs[:5])],
            key=lambda x: x["id"])},
        "data_sources": {
            "tables": [{"identifier": fq(t)} for t in sorted(TABLES)],
            "metric_views": [{"identifier": fq(METRIC_VIEW)}],
        },
        "instructions": {
            "text_instructions": [{"id": hexid(0, "text"), "content": [general]}],
            "example_question_sqls": sorted(
                [{"id": hexid(i, "sql"), "question": [q], "sql": [qualify(s)]} for i, (q, s) in enumerate(pairs)],
                key=lambda x: x["id"]),
        },
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", default="workspace")
    ap.add_argument("--schema", default="acme_quality")
    a = ap.parse_args()
    space = build(a.catalog, a.schema)
    out = ROOT / "genie/space.json"
    out.write_text(json.dumps(space, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}: {len(space['instructions']['example_question_sqls'])} example SQLs")
