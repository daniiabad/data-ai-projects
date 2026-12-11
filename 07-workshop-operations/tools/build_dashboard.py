"""Builds dashboards/service_center_overview.lvdash.json (AI/BI dashboard, 5 pages + global filters, navy theme).

Generated from Python so every query field name matches its encoding fieldName
(the most common cause of broken widgets). Run: python tools/build_dashboard.py
"""
import json
import pathlib

OUT = pathlib.Path(__file__).resolve().parents[1] / "dashboards" / "service_center_overview.lvdash.json"
NAVY, BLUE, TEAL, AMBER, CORAL, PLUM, SKY, GREY = "#14275C", "#2B6CB0", "#1C9A8A", "#F2A541", "#E4572E", "#8E5BA8", "#5BC0EB", "#9AA5B1"
SEVERITY = [{"value": "Critical", "color": "#B3261E"}, {"value": "High", "color": CORAL}, {"value": "Medium", "color": AMBER}, {"value": "Low", "color": TEAL}]
STATUS = [{"value": "Invoiced", "color": NAVY}, {"value": "Pending invoicing", "color": SKY}, {"value": "Pending repair", "color": AMBER},
          {"value": "Not arrived", "color": GREY}, {"value": "Cancelled", "color": CORAL}]
COVERAGE = [{"value": "1 · 0-7 days", "color": CORAL}, {"value": "2 · 7-30 days", "color": AMBER}, {"value": "3 · 30-90 days", "color": TEAL},
            {"value": "4 · 90+ days", "color": BLUE}, {"value": "5 · No recent use", "color": GREY}]
ABC = [{"value": "A", "color": NAVY}, {"value": "B", "color": BLUE}, {"value": "C", "color": SKY}]
EUR = {"type": "number-currency", "currencyCode": "EUR", "abbreviation": "compact", "decimalPlaces": {"type": "max", "places": 1}}
COMPACT = {"type": "number-plain", "abbreviation": "compact", "decimalPlaces": {"type": "max", "places": 1}}
DEC2 = {"type": "number-plain", "decimalPlaces": {"type": "exact", "places": 2}}
DEC1 = {"type": "number-plain", "decimalPlaces": {"type": "exact", "places": 1}}
PCT = {"type": "number-percent", "decimalPlaces": {"type": "max", "places": 1}}
NAVY_RAMP = {"mode": "custom-sequential", "colors": {"start": "#DCE6F5", "end": NAVY}}

FILTER_COLS = "entry_date, vehicle_model, powertrain, dealer_region, customer_type, campaign_category"
DATASETS = [
    {"name": "ds_appts", "displayName": "Appointments",
     "queryLines": ["SELECT appointment_id, vin, entry_date, entry_week, entry_hour, entry_weekday, status, arrival_type, customer_type,\n",
                    "       vehicle_model, brand, segment, powertrain, model_year, vehicle_age_years, dealer_region,\n",
                    "       campaign_category, severity, campaigns_count, operations_done, est_minutes_done, actual_minutes,\n",
                    "       turnaround_days, days_to_invoice, csat_score,\n",
                    "       CASE WHEN is_invoiced THEN 1 ELSE 0 END AS invoiced_flag,\n",
                    "       CASE WHEN is_open THEN 1 ELSE 0 END AS open_flag,\n",
                    "       CASE WHEN is_cancelled THEN 1 ELSE 0 END AS cancelled_flag\n",
                    "FROM gold_appointments"],
     "columns": [
         {"displayName": "Appointments", "description": "Vehicle visits", "expression": "COUNT(`appointment_id`)"},
         {"displayName": "Invoiced", "description": "Visits fully invoiced", "expression": "SUM(`invoiced_flag`)"},
         {"displayName": "Open", "description": "Pending repair or invoicing", "expression": "SUM(`open_flag`)"},
         {"displayName": "Cancellation Rate", "description": "Cancelled / all visits", "expression": "SUM(`cancelled_flag`) * 1.0 / COUNT(`appointment_id`)"},
         {"displayName": "Avg Turnaround", "description": "Days from entry to close", "expression": "AVG(`turnaround_days`)"},
         {"displayName": "Avg Days to Invoice", "description": "Days from close to invoice", "expression": "AVG(`days_to_invoice`)"},
         {"displayName": "Labour Hours", "description": "Actual labour hours", "expression": "SUM(`actual_minutes`) / 60.0"},
         {"displayName": "Labour Efficiency", "description": "Standard / actual minutes", "expression": "SUM(`est_minutes_done`) * 1.0 / SUM(`actual_minutes`)"},
         {"displayName": "Avg CSAT", "description": "Customer satisfaction 1-5", "expression": "AVG(`csat_score`)"},
     ]},
    {"name": "ds_funnel", "displayName": "Visit funnel",
     "queryLines": [f"SELECT {FILTER_COLS}, s.stage, s.n\n",
                    "FROM gold_appointments\n",
                    "LATERAL VIEW stack(4,\n",
                    "  '1 · Booked', CASE WHEN NOT is_cancelled THEN 1 ELSE 0 END,\n",
                    "  '2 · Arrived', CASE WHEN status IN ('Pending repair', 'Pending invoicing', 'Invoiced') THEN 1 ELSE 0 END,\n",
                    "  '3 · Repaired', CASE WHEN status IN ('Pending invoicing', 'Invoiced') THEN 1 ELSE 0 END,\n",
                    "  '4 · Invoiced', CASE WHEN is_invoiced THEN 1 ELSE 0 END) s AS stage, n"]},
    {"name": "ds_mech", "displayName": "Mechanic labour",
     "queryLines": ["SELECT work_date, work_week, mechanic, campaign_category, operations_done, standard_minutes, actual_minutes\n",
                    "FROM gold_mechanic_daily"],
     "columns": [
         {"displayName": "Operations", "description": "Operations completed", "expression": "SUM(`operations_done`)"},
         {"displayName": "Hours", "description": "Actual hours", "expression": "SUM(`actual_minutes`) / 60.0"},
         {"displayName": "Efficiency", "description": "Standard / actual minutes", "expression": "SUM(`standard_minutes`) * 1.0 / SUM(`actual_minutes`)"},
     ]},
    {"name": "ds_ops", "displayName": "Operation efficiency",
     "queryLines": ["SELECT CAST(r.start_ts AS DATE) AS work_date, o.campaign_category,\n",
                    "       CASE WHEN o.est_minutes * 1.0 / r.actual_minutes < 0.8 THEN '1 · < 0.80'\n",
                    "            WHEN o.est_minutes * 1.0 / r.actual_minutes < 0.9 THEN '2 · 0.80-0.90'\n",
                    "            WHEN o.est_minutes * 1.0 / r.actual_minutes < 1.0 THEN '3 · 0.90-1.00'\n",
                    "            WHEN o.est_minutes * 1.0 / r.actual_minutes < 1.1 THEN '4 · 1.00-1.10'\n",
                    "            WHEN o.est_minutes * 1.0 / r.actual_minutes < 1.2 THEN '5 · 1.10-1.20'\n",
                    "            ELSE '6 · >= 1.20' END AS efficiency_band\n",
                    "FROM silver_repairs r JOIN silver_operations o USING (operation_id)\n",
                    "WHERE r.end_ts IS NOT NULL AND NOT r.is_not_applicable"]},
    {"name": "ds_campaigns", "displayName": "Campaigns",
     "queryLines": ["SELECT month, campaign_code, brand, vehicle_model, campaign_category, severity, vehicles, operations_done,\n",
                    "       operations_not_applicable, standard_minutes, actual_minutes\n",
                    "FROM gold_campaign_kpis"],
     "columns": [
         {"displayName": "Vehicles Treated", "description": "Vehicles treated", "expression": "SUM(`vehicles`)"},
         {"displayName": "Campaign Efficiency", "description": "Standard / actual minutes", "expression": "SUM(`standard_minutes`) * 1.0 / SUM(`actual_minutes`)"},
     ]},
    {"name": "ds_stock", "displayName": "Stock status",
     "queryLines": ["SELECT part_ref, description, part_family, bin_location, stock_on_hand, min_stock, unit_price, stock_value,\n",
                    "       stock_status, coverage_bucket, abc_class, suggested_order_qty, consumed_90d, days_of_cover,\n",
                    "       consumption_value_365d, cumulative_share, consumption_rank,\n",
                    "       CASE WHEN days_of_cover < 7 OR stock_on_hand = 0 THEN 1 ELSE 0 END AS at_risk_flag\n",
                    "FROM gold_stock_status"],
     "columns": [
         {"displayName": "Stock Value", "description": "On hand x unit price", "expression": "SUM(`stock_value`)"},
         {"displayName": "Parts at Risk", "description": "Out of stock or under 7 days of cover", "expression": "SUM(`at_risk_flag`)"},
         {"displayName": "Parts", "description": "Active parts", "expression": "COUNT(`part_ref`)"},
     ]},
    {"name": "ds_stock_month", "displayName": "Stock by month",
     "queryLines": ["SELECT month, closing_stock_value, consumption_value, receipts_value, rush_orders, rush_cost FROM gold_stock_monthly"],
     "columns": [
         {"displayName": "Inventory Value", "description": "Month-end stock value", "expression": "SUM(`closing_stock_value`)"},
         {"displayName": "Consumption", "description": "Value of parts consumed", "expression": "SUM(`consumption_value`)"},
         {"displayName": "Rush Orders", "description": "Urgent purchase lines", "expression": "SUM(`rush_orders`)"},
         {"displayName": "Rush Cost", "description": "Cost of urgent purchases", "expression": "SUM(`rush_cost`)"},
         {"displayName": "Annual Turnover", "description": "Annualised consumption / average stock value",
          "expression": "SUM(`consumption_value`) * 12.0 / COUNT(`month`) / AVG(`closing_stock_value`)"},
     ]},
    {"name": "ds_pareto", "displayName": "ABC top 40",
     "queryLines": ["SELECT consumption_rank, consumption_value_365d, abc_class FROM gold_stock_status WHERE consumption_rank <= 40"]},
    {"name": "ds_critical", "displayName": "Critical parts",
     "queryLines": ["SELECT part_ref, part_family, abc_class, stock_on_hand, days_of_cover, stock_status, suggested_order_qty\n",
                    "FROM gold_stock_status WHERE stock_status <> 'OK'"]},
    {"name": "ds_flows", "displayName": "Consumption by family",
     "queryLines": ["SELECT month, part_family, units, value_eur FROM gold_stock_flows WHERE movement_type <> 'IN'"]},
]


# ---------------------------------------------------------------- widget helpers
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


def month(c):
    return (f"monthly({c})", f'DATE_TRUNC("MONTH", `{c}`)')


def pos(x, y, w, h):
    return {"x": x, "y": y, "width": w, "height": h}


def text(name, lines, p):
    return {"widget": {"name": name, "multilineTextboxSpec": {"lines": lines}}, "position": p}


def widget(name, ds, fields, spec, p, order=None):
    return {"widget": {"name": name, "queries": query(ds, fields, order=order), "spec": spec}, "position": p}


def frame(title, desc=None):
    f = {"title": title, "showTitle": True}
    if desc:
        f.update({"description": desc, "showDescription": True})
    return f


def kpi(name, title, ds, measure, p, fmt=None, period=None, desc=None):
    fields = [m(measure)] + ([period] if period else [])
    value = {"fieldName": m(measure)[0], "displayName": title}
    if fmt:
        value["format"] = fmt
    enc = {"value": value}
    if period:
        enc["period"] = {"fieldName": period[0]}
    order = [(period[1], "DESC")] if period else None
    return widget(name, ds, fields, {"version": 2, "widgetType": "counter", "encodings": enc, "frame": frame(title, desc)}, p, order)


def axis(f, kind, name=None, fmt=None, hide=False):
    e = {"fieldName": f[0], "scale": {"type": kind}, "displayName": name or f[0]}
    if fmt:
        e["format"] = fmt
    if hide:
        e["axis"] = {"hideTitle": True}
    return e


def chart(name, title, kind, ds, x, y, p, color=None, horizontal=False, mappings=None, layout=None, y_fmt=None, desc=None, x_name=None, y_name=None):
    xt = "temporal" if x[0].startswith(("weekly", "monthly")) else "categorical"
    xe = axis(x, xt, x_name, hide=x_name is None)
    ye = axis(y, "quantitative", y_name or y[0].replace("measure(", "").rstrip(")"), y_fmt)
    if horizontal:
        xe, ye = ye, xe
    enc = {"x": xe, "y": ye}
    fields = [x, y]
    if color:
        fields.append(color)
        enc["color"] = {"fieldName": color[0], "scale": {"type": "categorical"}, "displayName": color[0].replace("_", " ").capitalize()}
        if mappings:
            enc["color"]["scale"]["mappings"] = mappings
    spec = {"version": 3, "widgetType": kind, "encodings": enc, "frame": frame(title, desc)}
    if layout:
        spec["mark"] = {"layout": layout}
    return widget(name, ds, fields, spec, p)


def combo(name, title, ds, x, bars, line, p, bar_name, line_name, bar_fmt=None, line_fmt=None, desc=None, x_kind=None):
    xe = axis(x, x_kind or ("temporal" if x[0].startswith(("weekly", "monthly")) else "categorical"), hide=True)
    bf = {"fieldName": bars[0], "displayName": bar_name}
    lf = {"fieldName": line[0], "displayName": line_name}
    if bar_fmt:
        bf["format"] = bar_fmt
    if line_fmt:
        lf["format"] = line_fmt
    spec = {"version": 1, "widgetType": "combo", "frame": frame(title, desc),
            "encodings": {"x": xe, "y": {"scale": {"type": "quantitative"}, "primary": {"fields": [bf]}, "secondary": {"fields": [lf]}},
                          "label": {"show": False}}}
    return widget(name, ds, [x, bars, line], spec, p)


def heatmap(name, title, ds, x, y, value, p, desc=None):
    spec = {"version": 3, "widgetType": "heatmap", "frame": frame(title, desc),
            "encodings": {"x": axis(x, "temporal" if x[0].startswith(("weekly", "monthly")) else "categorical", hide=True),
                          "y": axis(y, "categorical", hide=True),
                          "color": {"fieldName": value[0], "scale": {"type": "quantitative", "colorRamp": NAVY_RAMP}}}}
    return widget(name, ds, [x, y, value], spec, p)


def pie(name, title, ds, value, by, p, mappings=None):
    color = {"fieldName": by[0], "scale": {"type": "categorical"}, "displayName": by[0].replace("_", " ").capitalize()}
    if mappings:
        color["scale"]["mappings"] = mappings
    return widget(name, ds, [value, by], {"version": 3, "widgetType": "pie", "frame": frame(title),
                                          "encodings": {"angle": {"fieldName": value[0], "scale": {"type": "quantitative"}}, "color": color, "label": {"show": True}}}, p)


def rules(*pairs):
    """(operator, value, hex) -> conditional cell background rules (first match wins)."""
    return {"type": "basic", "rules": [{"condition": {"operand": {"type": "data-value", "value": str(v)}, "operator": op},
                                        "backgroundColor": {"hex": c}} for op, v, c in pairs]}


def table(name, title, ds, cols, p, order=None, desc=None):
    """cols: list of (field_tuple, display_name, format_or_None, style_or_None)"""
    columns = []
    for f, disp, fmt, style in cols:
        c = {"fieldName": f[0], "displayName": disp}
        if fmt:
            c["format"] = fmt
        if style:
            c["style"] = style
        columns.append(c)
    return widget(name, ds, [c[0] for c in cols], {"version": 2, "widgetType": "table", "encodings": {"columns": columns}, "frame": frame(title, desc)},
                  p, order)


def header(prefix, title, subtitle):
    return [text(f"{prefix}-title", [f"# {title}\n"], pos(0, 0, 12, 1)),
            text(f"{prefix}-sub", [f"{subtitle}  \n", "*Acme Motors · Plant A — fictitious company, all data synthetic.*\n"], pos(0, 1, 12, 1))]


def section(name, title, y):
    return text(name, [f"### {title}\n"], pos(0, y, 12, 1))


# ---------------------------------------------------------------- pages
week_page = header("wk", "Workshop week", "The daily pulse of the service center: visits, flow through the workshop and arrival pattern.") + [
    kpi("wk-k1", "Appointments", "ds_appts", "Appointments", pos(0, 2, 2, 3), COMPACT, desc="Vehicle visits booked"),
    kpi("wk-k2", "Invoiced", "ds_appts", "Invoiced", pos(2, 2, 2, 3), COMPACT, desc="Visits fully invoiced"),
    kpi("wk-k3", "Open in workshop", "ds_appts", "Open", pos(4, 2, 2, 3), COMPACT, desc="Pending repair or invoicing"),
    kpi("wk-k4", "Avg turnaround (days)", "ds_appts", "Avg Turnaround", pos(6, 2, 2, 3), DEC2, desc="Entry to close"),
    kpi("wk-k5", "Avg days to invoice", "ds_appts", "Avg Days to Invoice", pos(8, 2, 2, 3), DEC2, desc="Close to invoice"),
    kpi("wk-k6", "Cancellation rate", "ds_appts", "Cancellation Rate", pos(10, 2, 2, 3), PCT, desc="Cancelled / booked"),
    chart("wk-funnel", "From booking to invoice", "bar", "ds_funnel", col("stage"), ("sum(n)", "SUM(`n`)"), pos(0, 5, 4, 7),
          horizontal=True, desc="Booked visits reaching each stage", y_name="Visits"),
    chart("wk-status", "Weekly visits by status", "bar", "ds_appts", week("entry_date"), m("Appointments"), pos(4, 5, 8, 7),
          color=col("status"), mappings=STATUS, desc="Recent weeks still have visits in progress"),
    heatmap("wk-heat", "When do vehicles arrive?", "ds_appts", col("entry_hour"), col("entry_weekday"), m("Appointments"), pos(0, 12, 7, 6),
            desc="Visits by weekday and hour"),
    chart("wk-arrival", "Visits by arrival type", "bar", "ds_appts", col("arrival_type"), m("Appointments"), pos(7, 12, 5, 6), horizontal=True),
]

prod_page = header("pr", "Productivity", "Labour against the standard time of each campaign operation. Efficiency above 1.00 = faster than standard.") + [
    kpi("pr-k1", "Operations completed", "ds_mech", "Operations", pos(0, 2, 3, 3), COMPACT, desc="Campaign operations closed"),
    kpi("pr-k2", "Labour hours", "ds_mech", "Hours", pos(3, 2, 3, 3), COMPACT, desc="Actual hours worked"),
    kpi("pr-k3", "Labour efficiency", "ds_mech", "Efficiency", pos(6, 2, 3, 3), DEC2, desc="Standard / actual minutes"),
    kpi("pr-k4", "Avg turnaround (days)", "ds_appts", "Avg Turnaround", pos(9, 2, 3, 3), DEC2, desc="Entry to close"),
    chart("pr-eff", "Monthly efficiency by campaign category", "line", "ds_mech", month("work_date"), m("Efficiency"), pos(0, 5, 8, 6),
          color=col("campaign_category"), y_fmt=DEC2),
    chart("pr-hist", "Efficiency per operation", "bar", "ds_ops", col("efficiency_band"), ("count(*)", "COUNT(`*`)"), pos(8, 5, 4, 6),
          desc="Standard / actual time, operations per band", y_name="Operations"),
    table("pr-table", "Mechanic scorecard", "ds_mech",
          [(col("mechanic"), "Mechanic", None, None), (m("Operations"), "Operations", COMPACT, None), (m("Hours"), "Hours", COMPACT, None),
           (m("Efficiency"), "Efficiency", DEC2, rules((">=", 1.0, "#D6F0EA"), (">=", 0.95, "#FDF0DA"), ("<", 0.95, "#FBE3DC")))],
          pos(0, 11, 6, 7), order=[("MEASURE(`Efficiency`)", "DESC")], desc="Green >= 1.00, amber 0.95-1.00, red below"),
    chart("pr-mech", "Hours by mechanic and category", "bar", "ds_mech", col("mechanic"), m("Hours"), pos(6, 11, 6, 7),
          color=col("campaign_category")),
]

camp_page = header("cp", "Campaigns & vehicles", "Which campaigns, models and powertrains drive the workload, and how severe they are.") + [
    widget("cp-sankey", "ds_appts", [col("campaign_category"), col("vehicle_model"), col("powertrain"), m("Appointments")],
           {"version": 1, "widgetType": "sankey", "frame": frame("Campaign category → model → powertrain", "Visits flowing through each combination"),
            "encodings": {"value": {"fieldName": m("Appointments")[0]},
                          "stages": [{"fieldName": "campaign_category", "displayName": "Category"}, {"fieldName": "vehicle_model", "displayName": "Model"},
                                     {"fieldName": "powertrain", "displayName": "Powertrain"}]}},
           pos(0, 2, 8, 8)),
    chart("cp-sev", "Vehicles by category and severity", "bar", "ds_campaigns", col("campaign_category"), m("Vehicles Treated"), pos(8, 2, 4, 8),
          color=col("severity"), mappings=SEVERITY, horizontal=True),
    chart("cp-trend", "Monthly vehicles by category", "area", "ds_campaigns", month("month"), m("Vehicles Treated"), pos(0, 10, 8, 6),
          color=col("campaign_category")),
    pie("cp-pt", "Visits by powertrain", "ds_appts", m("Appointments"), col("powertrain"), pos(8, 10, 4, 6)),
    table("cp-table", "Campaign scorecard", "ds_campaigns",
          [(col("campaign_code"), "Campaign", None, None), (col("vehicle_model"), "Model", None, None), (col("campaign_category"), "Category", None, None),
           (col("severity"), "Severity", None, None), (m("Vehicles Treated"), "Vehicles", COMPACT, None),
           (m("Campaign Efficiency"), "Efficiency", DEC2, rules((">=", 1.0, "#D6F0EA"), (">=", 0.95, "#FDF0DA"), ("<", 0.95, "#FBE3DC")))],
          pos(0, 16, 12, 7), order=[("MEASURE(`Vehicles Treated`)", "DESC")]),
]

stock_page = header("sk", "Stock · inventory health", "Money tied up in parts, what is about to run out, and how often the workshop has to buy in a rush.") + [
    kpi("sk-k1", "Inventory value", "ds_stock_month", "Inventory Value", pos(0, 2, 3, 3), EUR, month("month"), "Month-end value and trend"),
    kpi("sk-k2", "Parts at risk", "ds_stock", "Parts at Risk", pos(3, 2, 3, 3), desc="Out of stock or < 7 days of cover"),
    kpi("sk-k3", "Annual turnover", "ds_stock_month", "Annual Turnover", pos(6, 2, 3, 3), DEC1, desc="Consumption / average stock"),
    kpi("sk-k4", "Rush orders", "ds_stock_month", "Rush Orders", pos(9, 2, 3, 3), COMPACT, month("month"), "Urgent purchases per month"),
    combo("sk-value", "Inventory value vs. monthly consumption", "ds_stock_month", month("month"), m("Consumption"), m("Inventory Value"),
          pos(0, 5, 8, 6), "Consumption (EUR)", "Inventory value (EUR)", EUR, EUR),
    chart("sk-cover", "Coverage traffic light", "bar", "ds_stock", col("coverage_bucket"), m("Parts"), pos(8, 5, 4, 6),
          color=col("coverage_bucket"), mappings=COVERAGE, horizontal=True, desc="Parts by days of stock left"),
    chart("sk-pareto", "ABC analysis · top 40 parts by consumption", "bar", "ds_pareto", col("consumption_rank"),
          ("sum(consumption_value_365d)", "SUM(`consumption_value_365d`)"), pos(0, 11, 6, 6), color=col("abc_class"), mappings=ABC,
          y_fmt=EUR, desc="Class A = parts carrying 80% of the consumption value", x_name="Rank", y_name="Consumption, last 12 months"),
    heatmap("sk-heat", "Consumption by part family and month", "ds_flows", month("month"), col("part_family"), ("sum(value_eur)", "SUM(`value_eur`)"),
            pos(6, 11, 6, 6), "Value of parts consumed"),
    table("sk-table", "Critical parts", "ds_critical",
          [(col("part_ref"), "Part", None, None), (col("part_family"), "Family", None, None), (col("abc_class"), "ABC", None, None),
           (col("stock_on_hand"), "On hand", None, None), (col("days_of_cover"), "Days of cover", DEC1,
                                                             rules(("<", 7, "#FBE3DC"), ("<", 30, "#FDF0DA"))),
           (col("stock_status"), "Status", None, None), (col("suggested_order_qty"), "Suggested order", None, None)],
          pos(0, 17, 12, 7), order=[("`days_of_cover`", "ASC")], desc="Red < 7 days of cover, amber < 30"),
]

cust_page = header("cu", "Customers & regions", "Satisfaction and demand by customer type, region and vehicle age.") + [
    kpi("cu-k1", "Avg CSAT (1-5)", "ds_appts", "Avg CSAT", pos(0, 2, 4, 3), DEC2, desc="Post-invoice survey"),
    kpi("cu-k2", "Vehicles served", "ds_appts", "Appointments", pos(4, 2, 4, 3), COMPACT),
    kpi("cu-k3", "Cancellation rate", "ds_appts", "Cancellation Rate", pos(8, 2, 4, 3), PCT),
    heatmap("cu-heat", "CSAT by region and segment", "ds_appts", col("dealer_region"), col("segment"), m("Avg CSAT"), pos(0, 5, 6, 6),
            "Darker = happier customers"),
    chart("cu-ctype", "Visits by customer type and region", "bar", "ds_appts", col("customer_type"), m("Appointments"), pos(6, 5, 6, 6),
          color=col("dealer_region")),
    chart("cu-age", "Visits by vehicle age (years)", "bar", "ds_appts", col("vehicle_age_years"), m("Appointments"), pos(0, 11, 6, 6),
          color=col("powertrain")),
    chart("cu-csat-trend", "Monthly avg CSAT by segment", "line", "ds_appts", month("entry_date"), m("Avg CSAT"), pos(6, 11, 6, 6),
          color=col("segment"), y_fmt=DEC2),
]


def flt(name, title, ds, field, kind, p):
    qn = f"q_{name.replace('-', '_')}"
    f = {"fieldName": field, "queryName": qn}
    if kind != "filter-date-range-picker":
        f["displayName"] = title
    return {"widget": {"name": name, "queries": query(ds, [col(field)], name=qn),
                       "spec": {"version": 2, "widgetType": kind, "encodings": {"fields": [f]}, "frame": {"showTitle": True, "title": title}}},
            "position": p}


filters = [
    flt("f-date", "Visit date", "ds_appts", "entry_date", "filter-date-range-picker", pos(0, 0, 2, 2)),
    flt("f-model", "Vehicle model", "ds_appts", "vehicle_model", "filter-multi-select", pos(2, 0, 2, 2)),
    flt("f-pt", "Powertrain", "ds_appts", "powertrain", "filter-multi-select", pos(4, 0, 2, 2)),
    flt("f-region", "Dealer region", "ds_appts", "dealer_region", "filter-multi-select", pos(6, 0, 2, 2)),
    flt("f-ctype", "Customer type", "ds_appts", "customer_type", "filter-multi-select", pos(8, 0, 2, 2)),
    flt("f-cat", "Campaign category", "ds_appts", "campaign_category", "filter-multi-select", pos(10, 0, 2, 2)),
]

dashboard = {
    "datasets": DATASETS,
    "pages": [
        {"name": p, "displayName": d, "pageType": "PAGE_TYPE_CANVAS", "layoutVersion": "GRID_V1", "layout": l}
        for p, d, l in [("week", "Workshop week", week_page), ("productivity", "Productivity", prod_page),
                        ("campaigns", "Campaigns & vehicles", camp_page), ("stock", "Stock", stock_page),
                        ("customers", "Customers & regions", cust_page)]
    ] + [{"name": "filters", "displayName": "Filters", "pageType": "PAGE_TYPE_GLOBAL_FILTERS", "layoutVersion": "GRID_V1", "layout": filters}],
    "uiSettings": {"theme": {
        "canvasBackgroundColor": {"light": "#EEF1F7", "dark": "#0F1626"},
        "widgetBackgroundColor": {"light": "#FFFFFF", "dark": "#18223A"},
        "widgetBorderColor": {"light": "#FFFFFF", "dark": "#18223A"},
        "fontColor": {"light": NAVY, "dark": "#E8ECF4"},
        "selectionColor": {"light": BLUE, "dark": "#8ACAFF"},
        "visualizationColors": [NAVY, AMBER, TEAL, BLUE, CORAL, PLUM, SKY, GREY],
        "widgetHeaderAlignment": "LEFT",
        "fontFamily": "Inter",
        "widgetCornerRadius": 12}},
}

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:  # optional "Ask Genie" button: python tools/build_dashboard.py <genie_space_id>
        dashboard["uiSettings"]["genieSpace"] = {"isEnabled": True, "overrideId": sys.argv[1], "enablementMode": "ENABLED"}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(dashboard, indent=2, ensure_ascii=False), encoding="utf-8")
    ds_names = {d["name"] for d in DATASETS}
    for page in dashboard["pages"]:
        cells = set()
        for item in page["layout"]:
            p = item["position"]
            for x in range(p["x"], p["x"] + p["width"]):
                for y in range(p["y"], p["y"] + p["height"]):
                    assert (x, y) not in cells, (page["name"], item["widget"]["name"], "overlaps")
                    cells.add((x, y))
            w = item["widget"]
            if "spec" not in w:
                continue
            assert all(q["query"]["datasetName"] in ds_names for q in w["queries"]), w["name"]
            names = {f["name"] for qq in w["queries"] for f in qq["query"]["fields"]}
            enc = w["spec"]["encodings"]
            used = set()
            for k, v in enc.items():
                if isinstance(v, dict) and "fieldName" in v:
                    used.add(v["fieldName"])
                elif isinstance(v, dict):  # combo y.primary/secondary
                    for side in ("primary", "secondary"):
                        used |= {f["fieldName"] for f in v.get(side, {}).get("fields", [])}
                elif isinstance(v, list):  # columns, fields, stages
                    used |= {f["fieldName"] for f in v}
            assert names == used, (w["name"], names ^ used)
    print("written", OUT, "pages:", len(dashboard["pages"]))
