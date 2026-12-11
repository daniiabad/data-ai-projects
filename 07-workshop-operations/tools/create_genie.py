"""Creates (or updates) the Genie space from genie/instructions.md and genie/sample_questions.md.

Usage: python tools/create_genie.py --catalog workspace --schema <schema> --warehouse <id> --profile <p> [--space-id <id>]
Requires the Databricks CLI. Table names in the examples are qualified automatically.
"""
import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
TABLES = ["gold_appointments", "gold_campaign_kpis", "gold_mechanic_daily", "gold_stock_status", "gold_stock_flows",
          "silver_operations", "silver_repairs", "silver_invoices"]


def hid(text):
    return hashlib.md5(text.encode()).hexdigest()  # stable 32-hex ids


def build(catalog, schema):
    fq = lambda t: f"{catalog}.{schema}.{t}"
    md = (ROOT / "genie" / "sample_questions.md").read_text(encoding="utf-8")
    pairs = re.findall(r"### \d+\. (.+?)\n```sql\n(.+?);?\n```", md, flags=re.S)
    assert len(pairs) == 10, len(pairs)
    qualify = lambda sql: re.sub(r"\b(service_center_metrics|gold_\w+|silver_\w+)\b", lambda m_: fq(m_.group(1)), sql)
    instr = (ROOT / "genie" / "instructions.md").read_text(encoding="utf-8")
    general = instr.split("## General instructions (paste into the space)")[1].split("## Sample questions")[0].strip()
    examples = sorted(({"id": hid("sql" + q), "question": [q], "sql": [qualify(s.strip())]} for q, s in pairs), key=lambda e: e["id"])
    samples = sorted(({"id": hid("sample" + q), "question": [q]} for q, _ in pairs[:6]), key=lambda e: e["id"])
    cat_cols = [{"column_name": c, "enable_entity_matching": True, "enable_format_assistance": True}
                for c in sorted(["brand", "campaign_category", "customer_type", "dealer_region", "powertrain", "segment", "severity", "status", "vehicle_model"])]
    tables = []
    for t in sorted(TABLES):
        entry = {"identifier": fq(t)}
        if t == "gold_appointments":
            entry["column_configs"] = cat_cols
        tables.append(entry)
    return {
        "version": 2,
        "config": {"sample_questions": samples},
        "data_sources": {"tables": sorted(tables, key=lambda x: x["identifier"]),
                         "metric_views": [{"identifier": fq("service_center_metrics")}]},
        "instructions": {"text_instructions": [{"id": hid("general"), "content": [general]}], "example_question_sqls": examples},
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for a in ("--catalog", "--schema", "--warehouse", "--profile"):
        ap.add_argument(a, required=True)
    ap.add_argument("--space-id")
    a = ap.parse_args()
    payload = json.dumps(build(a.catalog, a.schema))
    if a.space_id:
        body = {"serialized_space": payload, "title": "Acme Motors - Service Center assistant"}
        cmd = ["databricks", "genie", "update-space", a.space_id]
    else:
        body = {"warehouse_id": a.warehouse, "serialized_space": payload, "title": "Acme Motors - Service Center assistant",
                "description": "Ask questions about workshop visits, campaigns, labour and parts. Synthetic data."}
        cmd = ["databricks", "genie", "create-space"]
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(body, f)
    out = subprocess.run(cmd + ["--json", f"@{f.name}", "--profile", a.profile, "-o", "json"], capture_output=True, text=True)
    print(out.stdout[-1500:] or out.stderr[-1500:])
