"""Builds dashboards/quality_overview.lvdash.json (AI/BI dashboard, 5 pages + global filters).

Generated from Python so every query field name matches its encoding fieldName.
Run: python tools/build_dashboard.py [--genie-space-id <id>]
"""
import argparse
import json
import pathlib

OUT = pathlib.Path(__file__).resolve().parents[1] / "dashboards" / "quality_overview.lvdash.json"
NAVY, BLUE, TEAL, AMBER, CORAL, PLUM, SKY, GREY = "#14275C", "#2B6CB0", "#1C9A8A", "#F2A541", "#E4572E", "#8E5BA8", "#5BC0EB", "#9AA5B1"
SEVERITY = [{"value": "Critical", "color": "#B3261E"}, {"value": "Major", "color": AMBER}, {"value": "Minor", "color": TEAL}]
COMPACT = {"type": "number-plain", "abbreviation": "compact", "decimalPlaces": {"type": "max", "places": 1}}
DEC2 = {"type": "number-plain", "decimalPlaces": {"type": "exact", "places": 2}}
PCT = {"type": "number-percent", "decimalPlaces": {"type": "max", "places": 1}}

DATASETS = [
    {"name": "ds_vehicles", "displayName": "Vehicles (one row per inspected vehicle)",
     "queryLines": ["SELECT vin, model, body_style, color, shift, is_pilot_build, inspection_date,\n",
                    "       CASE WHEN is_pilot_build THEN 'Pilot' ELSE 'Series' END AS build_type,\n",
                    "       CASE WHEN is_inspected THEN 1 ELSE 0 END AS inspected_flag,\n",
                    "       CASE WHEN is_inspected AND inline_defects = 0 THEN 1 ELSE 0 END AS fpy_flag,\n",
                    "       CASE WHEN is_inspected THEN inline_defects ELSE 0 END AS inline_defects_insp,\n",
                    "       CASE WHEN is_inspected THEN critical_defects ELSE 0 END AS critical_defects_insp,\n",
                    "       open_defects,\n",
                    "       CASE WHEN is_road_tested THEN 1 ELSE 0 END AS road_tested_flag, road_test_defects,\n",
                    "       CASE WHEN is_audited THEN 1 ELSE 0 END AS audited_flag, audit_defects\n",
                    "FROM gold_vehicle_quality\n",
                    "WHERE inspection_date IS NOT NULL"],
     "columns": [
         {"displayName": "Vehicles Inspected", "description": "Vehicles that passed final inspection", "expression": "SUM(`inspected_flag`)"},
         {"displayName": "Defects per Unit", "description": "In-line defects / vehicles inspected", "expression": "SUM(`inline_defects_insp`) * 1.0 / SUM(`inspected_flag`)"},
         {"displayName": "First-Pass Yield", "description": "Share of vehicles with zero in-line defects", "expression": "SUM(`fpy_flag`) * 1.0 / SUM(`inspected_flag`)"},
         {"displayName": "Critical per 100", "description": "Critical in-line defects per 100 vehicles", "expression": "SUM(`critical_defects_insp`) * 100.0 / SUM(`inspected_flag`)"},
         {"displayName": "Open Defects", "description": "Defects not yet repaired or accepted", "expression": "SUM(`open_defects`)"},
         {"displayName": "Road Test DPU", "description": "Road-test defects / vehicles road-tested", "expression": "SUM(`road_test_defects`) * 1.0 / SUM(`road_tested_flag`)"},
         {"displayName": "Audit DPU", "description": "Customer-audit defects / vehicles audited", "expression": "SUM(`audit_defects`) * 1.0 / SUM(`audited_flag`)"},
         {"displayName": "Vehicles Audited", "description": "Vehicles sampled by the customer audit", "expression": "SUM(`audited_flag`)"},
     ]},
    {"name": "ds_defects", "displayName": "Defects (one row per defect)",
     "queryLines": ["SELECT defect_id, model, shift, is_pilot_build, detection_date, hour(detected_ts) AS detection_hour,\n",
                    "       zone, defect_type, severity, origin, detected_at AS checkpoint, status, repair_bay, repair_outcome, repair_minutes,\n",
                    "       CASE WHEN is_inline THEN 'In-line' ELSE 'Escaped' END AS stage,\n",
                    "       CASE WHEN status = 'Repaired' THEN 1 ELSE 0 END AS repaired_flag,\n",
                    "       CASE WHEN status = 'Accepted' THEN 1 ELSE 0 END AS accepted_flag,\n",
                    "       CASE WHEN is_open THEN 1 ELSE 0 END AS open_flag,\n",
                    "       CASE WHEN severity = 'Critical' THEN 1 ELSE 0 END AS critical_flag,\n",
                    "       CASE WHEN NOT is_open THEN NULL\n",
                    "            WHEN DATEDIFF(MAX(detection_date) OVER (), detection_date) <= 7 THEN '1. 0-7 days'\n",
                    "            WHEN DATEDIFF(MAX(detection_date) OVER (), detection_date) <= 30 THEN '2. 8-30 days'\n",
                    "            WHEN DATEDIFF(MAX(detection_date) OVER (), detection_date) <= 90 THEN '3. 31-90 days'\n",
                    "            ELSE '4. >90 days' END AS open_age\n",
                    "FROM gold_defects"],
     "columns": [
         {"displayName": "Defects", "description": "Number of defects", "expression": "COUNT(`defect_id`)"},
         {"displayName": "Avg Repair Minutes", "description": "Average rework time", "expression": "AVG(`repair_minutes`)"},
         {"displayName": "Repaired", "description": "Defects repaired", "expression": "SUM(`repaired_flag`)"},
         {"displayName": "Accepted", "description": "Defects shipped as is, within tolerance", "expression": "SUM(`accepted_flag`)"},
         {"displayName": "Open", "description": "Defects still open", "expression": "SUM(`open_flag`)"},
         {"displayName": "Repair Rate", "description": "Repaired / all defects", "expression": "SUM(`repaired_flag`) * 1.0 / COUNT(`defect_id`)"},
         {"displayName": "Critical Share", "description": "Critical / all defects", "expression": "SUM(`critical_flag`) * 1.0 / COUNT(`defect_id`)"},
     ]},
]

MODEL_C_LAUNCH = [{"type": "vertical-line", "encodings": {"x": {"dataValue": "2025-03-03T00:00:00.000", "dataType": "DATETIME"},
                                                          "label": {"value": "Model C launch"}, "color": {"value": CORAL}}}]


def query(ds, fields, name="main_query", order=None):
    q = {"datasetName": ds, "disaggregated": False, "fields": [{"name": n, "expression": e} for n, e in fields]}
    if order:
        q["orders"] = [{"direction": d, "expression": e} for e, d in order]
    return [{"name": name, "query": q}]


def m(name):
    return (f"measure({name})", f"MEASURE(`{name}`)")


def col(c):
    return (c, f"`{c}`")


def week(c):
    return (f"weekly({c})", f'DATE_TRUNC("WEEK", `{c}`)')


def pos(x, y, w, h):
    return {"x": x, "y": y, "width": w, "height": h}


def text(name, lines, p):
    return {"widget": {"name": name, "multilineTextboxSpec": {"lines": lines}}, "position": p}


def kpi(name, title, ds, measure, p, fmt, period=None):
    fields = [m(measure)] + ([week(period)] if period else [])
    enc = {"value": {"fieldName": m(measure)[0], "displayName": title, "format": fmt}}
    if period:
        enc["period"] = {"fieldName": week(period)[0]}
    order = [(week(period)[1], "DESC")] if period else None
    return {"widget": {"name": name, "queries": query(ds, fields, order=order),
                       "spec": {"version": 2, "widgetType": "counter", "encodings": enc, "frame": {"title": title, "showTitle": True}}},
            "position": p}


def chart(name, title, kind, ds, x, y, p, x_title, y_title, color=None, color_title=None, horizontal=False, mappings=None,
          y_fmt=None, layout=None, order=None, sort=None, annotations=None):
    fields = [x, y] + ([color] if color else [])
    xt = "temporal" if x[0].startswith("weekly") else "categorical"
    xe = {"fieldName": x[0], "scale": {"type": xt}, "displayName": x_title}
    if sort:
        xe["scale"]["sort"] = sort
    ye = {"fieldName": y[0], "scale": {"type": "quantitative"}, "displayName": y_title}
    if y_fmt:
        ye["format"] = y_fmt
    if horizontal:
        xe, ye = ye, xe
    enc = {"x": xe, "y": ye}
    if color:
        enc["color"] = {"fieldName": color[0], "scale": {"type": "categorical"}, "displayName": color_title}
        if mappings:
            enc["color"]["scale"]["mappings"] = mappings
    spec = {"version": 3, "widgetType": kind, "encodings": enc, "frame": {"title": title, "showTitle": True}}
    if layout:
        spec["mark"] = {"layout": layout}
    if annotations:
        spec["annotations"] = annotations
    return {"widget": {"name": name, "queries": query(ds, fields, order=order), "spec": spec}, "position": p}


def table(name, title, ds, cols, p, order=None):
    columns = [dict({"fieldName": f[0], "displayName": d}, **({"format": fmt} if fmt else {})) for f, d, fmt in cols]
    return {"widget": {"name": name, "queries": query(ds, [c[0] for c in cols], order=order),
                       "spec": {"version": 2, "widgetType": "table", "encodings": {"columns": columns},
                                "frame": {"title": title, "showTitle": True}}},
            "position": p}


def heatmap(name, title, ds, x, y, value, p, x_title, y_title):
    return {"widget": {"name": name, "queries": query(ds, [x, y, value]),
                       "spec": {"version": 3, "widgetType": "heatmap",
                                "encodings": {"x": {"fieldName": x[0], "scale": {"type": "categorical"}, "displayName": x_title},
                                              "y": {"fieldName": y[0], "scale": {"type": "categorical"}, "displayName": y_title},
                                              "color": {"fieldName": value[0], "displayName": "Defects",
                                                        "scale": {"type": "quantitative", "colorRamp": {"mode": "custom-sequential", "start": "#E8EEF8", "end": NAVY}}}},
                                "frame": {"title": title, "showTitle": True}}},
            "position": p}


def header(prefix, title, subtitle):
    return [text(f"{prefix}-title", [f"# {title}\n"], pos(0, 0, 12, 1)),
            text(f"{prefix}-sub", [f"{subtitle}  \n", "*Acme Motors — all data is synthetic and generated for demonstration.*\n"], pos(0, 1, 12, 1))]


def flt(name, title, kind, bindings, p):
    """bindings: [(dataset, field)] — one filter can drive several datasets."""
    queries, fields = [], []
    for ds, field in bindings:
        qn = f"q_{name.replace('-', '_')}_{ds}"
        queries += query(ds, [col(field)], name=qn)
        f = {"fieldName": field, "queryName": qn}
        if kind != "filter-date-range-picker":
            f["displayName"] = title
        fields.append(f)
    return {"widget": {"name": name, "queries": queries,
                       "spec": {"version": 2, "widgetType": kind, "encodings": {"fields": fields}, "frame": {"showTitle": True, "title": title}}},
            "position": p}


overview = [
    text("title", ["# Plant A — End-of-line quality\n"], pos(0, 0, 12, 1)),
    text("sub", ["Defects per unit, first-pass yield and where defects come from. Pilot builds can be excluded with the filter.  \n",
                 "*Acme Motors — all data is synthetic and generated for demonstration.*\n"], pos(0, 1, 12, 1)),
    kpi("k-insp", "Vehicles inspected", "ds_vehicles", "Vehicles Inspected", pos(0, 2, 3, 3), COMPACT),
    kpi("k-dpu", "Defects per unit", "ds_vehicles", "Defects per Unit", pos(3, 2, 3, 3), DEC2),
    kpi("k-fpy", "First-pass yield", "ds_vehicles", "First-Pass Yield", pos(6, 2, 3, 3), PCT),
    kpi("k-open", "Open defects", "ds_vehicles", "Open Defects", pos(9, 2, 3, 3), COMPACT),
    chart("c-dpu-model", "Weekly defects per unit by model", "line", "ds_vehicles", week("inspection_date"), m("Defects per Unit"),
          pos(0, 5, 8, 6), "Inspection week", "Defects per unit", color=col("model"), color_title="Model", y_fmt=DEC2,
          annotations=MODEL_C_LAUNCH),
    chart("c-zone", "Defects by zone", "bar", "ds_defects", col("zone"), m("Defects"), pos(8, 5, 4, 6), "Zone", "Defects",
          horizontal=True,  # largest first; the synthetic data is deterministic, so the Pareto order is stable
          sort={"by": "custom-order", "orderedValues": ["Paint", "Body", "Trim", "Electrical", "Interior", "Chassis", "Powertrain", "Glass"]}),
    table("t-shift", "KPIs by shift", "ds_vehicles",
          [(col("shift"), "Shift", None), (m("Vehicles Inspected"), "Vehicles", COMPACT), (m("Defects per Unit"), "DPU", DEC2),
           (m("First-Pass Yield"), "First-pass yield", PCT), (m("Critical per 100"), "Critical / 100", DEC2)],
          pos(0, 11, 4, 6), order=[("MEASURE(`Defects per Unit`)", "DESC")]),
    chart("c-checkpoint", "Defects by checkpoint and severity", "bar", "ds_defects", col("checkpoint"), m("Defects"), pos(4, 11, 4, 6),
          "Checkpoint", "Defects", color=col("severity"), color_title="Severity", mappings=SEVERITY, layout="stack",
          sort={"by": "custom-order", "orderedValues": ["END_OF_LINE", "FINAL_INSPECTION", "ROAD_TEST", "CUSTOMER_AUDIT"]}),
    chart("c-paint", "Weekly defects by zone", "line", "ds_defects", week("detection_date"), m("Defects"), pos(8, 11, 4, 6),
          "Detection week", "Defects", color=col("zone"), color_title="Zone"),
    table("t-pareto", "Defect Pareto — top defect types", "ds_defects",
          [(col("zone"), "Zone", None), (col("defect_type"), "Defect type", None), (m("Defects"), "Defects", COMPACT),
           (m("Avg Repair Minutes"), "Avg repair (min)", DEC2)], pos(0, 17, 12, 6), order=[("MEASURE(`Defects`)", "DESC")]),
]

launch = header("ml", "Model launch", "How a new model ramps up: Model C started on 2025-03-03 with pilot builds and converged towards the rest of the range.") + [
    kpi("ml-k1", "Model C vehicles", "ds_vehicles", "Vehicles Inspected", pos(0, 2, 4, 3), COMPACT),
    kpi("ml-k2", "Model C DPU", "ds_vehicles", "Defects per Unit", pos(4, 2, 4, 3), DEC2),
    kpi("ml-k3", "Model C first-pass yield", "ds_vehicles", "First-Pass Yield", pos(8, 2, 4, 3), PCT),
    chart("ml-fpy", "Weekly first-pass yield by model", "line", "ds_vehicles", week("inspection_date"), m("First-Pass Yield"), pos(0, 5, 12, 6),
          "Inspection week", "First-pass yield", color=col("model"), color_title="Model", y_fmt=PCT, annotations=MODEL_C_LAUNCH),
    table("ml-pilot", "Pilot vs series builds", "ds_vehicles",
          [(col("model"), "Model", None), (col("build_type"), "Build", None), (m("Vehicles Inspected"), "Vehicles", COMPACT),
           (m("Defects per Unit"), "DPU", DEC2), (m("First-Pass Yield"), "First-pass yield", PCT), (m("Critical per 100"), "Critical / 100", DEC2)],
          pos(0, 11, 6, 6), order=[("`model`", "ASC")]),
    chart("ml-body", "Defects per unit by body style and model", "bar", "ds_vehicles", col("body_style"), m("Defects per Unit"), pos(6, 11, 6, 6),
          "Body style", "Defects per unit", color=col("model"), color_title="Model", y_fmt=DEC2, layout="group"),
]
# Model C KPIs on this page are filtered to Model C through their own query filter
for w in launch:
    if w["widget"]["name"] in ("ml-k1", "ml-k2", "ml-k3"):
        w["widget"]["queries"][0]["query"]["filters"] = [{"expression": "`model` = 'Model C'"}]

analysis = header("da", "Defect analysis", "Where defects come from: zone, origin (line, supplier, logistics, design), severity and time of day.") + [
    heatmap("da-heat", "Defects by zone and origin", "ds_defects", col("origin"), col("zone"), m("Defects"), pos(0, 2, 6, 7), "Origin", "Zone"),
    chart("da-sev", "Severity mix by zone", "bar", "ds_defects", col("zone"), m("Defects"), pos(6, 2, 6, 7), "Zone", "Defects",
          color=col("severity"), color_title="Severity", mappings=SEVERITY, layout="stack"),
    chart("da-origin", "Weekly defects by origin", "line", "ds_defects", week("detection_date"), m("Defects"), pos(0, 9, 6, 6),
          "Detection week", "Defects", color=col("origin"), color_title="Origin"),
    chart("da-hour", "Defects by hour of detection", "bar", "ds_defects", col("detection_hour"), m("Defects"), pos(6, 9, 6, 6),
          "Hour of day", "Defects"),
    table("da-types", "Defect types — volume, criticality and repair effort", "ds_defects",
          [(col("zone"), "Zone", None), (col("defect_type"), "Defect type", None), (col("origin"), "Origin", None), (m("Defects"), "Defects", COMPACT),
           (m("Critical Share"), "Critical share", PCT), (m("Avg Repair Minutes"), "Avg repair (min)", DEC2)],
          pos(0, 15, 12, 7), order=[("MEASURE(`Defects`)", "DESC")]),
]

escapes = header("es", "Escapes", "Defects the line did not catch: found at the road test or by the customer audit (about 6% of vehicles are audited).") + [
    kpi("es-k1", "Road-test DPU", "ds_vehicles", "Road Test DPU", pos(0, 2, 4, 3), DEC2),
    kpi("es-k2", "Audit DPU", "ds_vehicles", "Audit DPU", pos(4, 2, 4, 3), DEC2),
    kpi("es-k3", "Vehicles audited", "ds_vehicles", "Vehicles Audited", pos(8, 2, 4, 3), COMPACT),
    chart("es-trend", "Weekly road-test and audit DPU", "line", "ds_vehicles", week("inspection_date"), m("Road Test DPU"), pos(0, 5, 6, 6),
          "Inspection week", "Road-test DPU", y_fmt=DEC2, annotations=MODEL_C_LAUNCH),
    chart("es-model", "Audit DPU by model", "bar", "ds_vehicles", col("model"), m("Audit DPU"), pos(6, 5, 6, 6), "Model", "Audit DPU", y_fmt=DEC2),
    chart("es-zone", "Escaped defects by zone and checkpoint", "bar", "ds_defects", col("zone"), m("Defects"), pos(0, 11, 6, 6), "Zone", "Defects",
          color=col("checkpoint"), color_title="Checkpoint", layout="stack"),
    table("es-types", "Most frequent escaped defect types", "ds_defects",
          [(col("checkpoint"), "Found at", None), (col("zone"), "Zone", None), (col("defect_type"), "Defect type", None), (m("Defects"), "Defects", COMPACT),
           (m("Critical Share"), "Critical share", PCT)], pos(6, 11, 6, 6), order=[("MEASURE(`Defects`)", "DESC")]),
]
for w in escapes:
    if w["widget"]["name"] in ("es-zone", "es-types"):
        w["widget"]["queries"][0]["query"]["filters"] = [{"expression": "`stage` = 'Escaped'"}]

rework = header("rw", "Repair & rework", "What happens after detection: repaired, accepted within tolerance or still open — and how long rework takes.") + [
    kpi("rw-k1", "Repaired", "ds_defects", "Repaired", pos(0, 2, 3, 3), COMPACT),
    kpi("rw-k2", "Accepted as is", "ds_defects", "Accepted", pos(3, 2, 3, 3), COMPACT),
    kpi("rw-k3", "Still open", "ds_defects", "Open", pos(6, 2, 3, 3), COMPACT),
    kpi("rw-k4", "Avg repair time (min)", "ds_defects", "Avg Repair Minutes", pos(9, 2, 3, 3), DEC2),
    chart("rw-minutes", "Average repair minutes by defect type", "bar", "ds_defects", col("defect_type"), m("Avg Repair Minutes"), pos(0, 5, 6, 8),
          "Defect type", "Avg repair minutes", horizontal=True, y_fmt=DEC2),
    chart("rw-age", "Open defects by age and severity", "bar", "ds_defects", col("open_age"), m("Defects"), pos(6, 5, 6, 8), "Age of open defect", "Defects",
          color=col("severity"), color_title="Severity", mappings=SEVERITY, layout="stack"),
    chart("rw-status", "Weekly defects by status", "bar", "ds_defects", week("detection_date"), m("Defects"), pos(0, 13, 8, 6), "Detection week", "Defects",
          color=col("status"), color_title="Status", layout="stack",
          mappings=[{"value": "Repaired", "color": TEAL}, {"value": "Accepted", "color": SKY}, {"value": "Open", "color": CORAL}]),
    table("rw-bays", "Rework bays", "ds_defects",
          [(col("repair_bay"), "Bay", None), (m("Repaired"), "Repaired", COMPACT), (m("Avg Repair Minutes"), "Avg min", DEC2)],
          pos(8, 13, 4, 6), order=[("`repair_bay`", "ASC")]),
]
for w in rework:
    if w["widget"]["name"] == "rw-age":
        w["widget"]["queries"][0]["query"]["filters"] = [{"expression": "`open_flag` = 1"}]
    if w["widget"]["name"] == "rw-bays":
        w["widget"]["queries"][0]["query"]["filters"] = [{"expression": "`repair_bay` IS NOT NULL"}]


filters = [
    flt("f-date", "Date", "filter-date-range-picker", [("ds_vehicles", "inspection_date"), ("ds_defects", "detection_date")], pos(0, 0, 3, 2)),
    flt("f-model", "Model", "filter-multi-select", [("ds_vehicles", "model"), ("ds_defects", "model")], pos(3, 0, 3, 2)),
    flt("f-shift", "Shift", "filter-multi-select", [("ds_vehicles", "shift"), ("ds_defects", "shift")], pos(6, 0, 3, 2)),
    flt("f-pilot", "Pilot build", "filter-single-select", [("ds_vehicles", "is_pilot_build"), ("ds_defects", "is_pilot_build")], pos(9, 0, 3, 2)),
]


def build(genie_space_id=None):
    ui = {"theme": {
        "canvasBackgroundColor": {"light": "#EEF1F7", "dark": "#0F1626"},
        "widgetBackgroundColor": {"light": "#FFFFFF", "dark": "#18223A"},
        "widgetBorderColor": {"light": "#FFFFFF", "dark": "#18223A"},
        "fontColor": {"light": NAVY, "dark": "#E8ECF4"},
        "selectionColor": {"light": BLUE, "dark": "#8ACAFF"},
        "visualizationColors": [NAVY, AMBER, TEAL, CORAL, PLUM, SKY, BLUE, GREY],
        "widgetHeaderAlignment": "LEFT", "fontFamily": "Inter", "widgetCornerRadius": 10}}
    if genie_space_id:
        ui["genieSpace"] = {"isEnabled": True, "overrideId": genie_space_id, "enablementMode": "ENABLED"}
    return {"datasets": DATASETS,
            "pages": [{"name": n, "displayName": t, "pageType": "PAGE_TYPE_CANVAS", "layoutVersion": "GRID_V1", "layout": l}
                      for n, t, l in [("overview", "Quality overview", overview), ("launch", "Model launch", launch),
                                      ("analysis", "Defect analysis", analysis), ("escapes", "Escapes", escapes),
                                      ("rework", "Repair & rework", rework)]] + [
                      {"name": "filters", "displayName": "Filters", "pageType": "PAGE_TYPE_GLOBAL_FILTERS", "layoutVersion": "GRID_V1", "layout": filters}],
            "uiSettings": ui}


def check(d):
    """Self-check: field/encoding names match, rows fill 12 columns, no qualified table names."""
    for ds in d["datasets"]:
        assert " FROM workspace." not in "".join(ds["queryLines"]), ds["name"]
    for page in d["pages"]:
        rows = {}
        for item in page["layout"]:
            w, p = item["widget"], item["position"]
            rows.setdefault(p["y"], 0)
            rows[p["y"]] += p["width"]
            spec = w.get("spec", {})
            if spec.get("widgetType", "").startswith("filter"):
                continue
            names = {f["name"] for q in w.get("queries", []) for f in q["query"]["fields"]}
            enc = spec.get("encodings", {})
            used = [e["fieldName"] for e in enc.get("columns", [])] + [v["fieldName"] for k, v in enc.items() if isinstance(v, dict) and "fieldName" in v]
            assert set(used) <= names, (w["name"], set(used) - names)
        if page["pageType"] == "PAGE_TYPE_CANVAS":
            assert all(v == 12 for v in rows.values()), (page["name"], rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--genie-space-id", help="link the dashboard's 'Ask Genie' button to this space")
    a = ap.parse_args()
    d = build(a.genie_space_id)
    check(d)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(d, indent=2), encoding="utf-8")
    print(f"wrote {OUT.name}: {sum(len(p['layout']) for p in d['pages'])} widgets, self-check OK")
