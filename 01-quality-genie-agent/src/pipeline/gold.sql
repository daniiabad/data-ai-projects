-- Gold: business-ready tables for the metric view and Genie.

-- One row per defect, enriched with vehicle attributes and repair effort (Pareto / drill-down questions).
CREATE OR REFRESH MATERIALIZED VIEW gold_defects COMMENT 'Defect fact enriched with vehicle and repair details' AS
SELECT d.defect_id, d.vin, v.model, v.body_style, v.is_pilot_build, v.shift, v.build_date,
       d.defect_code, d.zone, d.defect_type, d.severity, d.origin, d.status, d.detected_at,
       d.detected_ts, CAST(d.detected_ts AS DATE) AS detection_date,
       d.detected_at IN ('END_OF_LINE', 'FINAL_INSPECTION') AS is_inline,
       r.repair_bay, r.outcome AS repair_outcome, r.repair_minutes,
       d.status = 'Repaired' AS is_repaired, d.status = 'Open' AS is_open
FROM silver_defects d
JOIN silver_vehicles v USING (vin)
LEFT JOIN silver_repairs r USING (defect_id);

-- One row per vehicle: the grain of every quality KPI (defects per unit, first-pass yield...).
CREATE OR REFRESH MATERIALIZED VIEW gold_vehicle_quality COMMENT 'Vehicle-level quality summary used by the metric view' AS
WITH passes AS (
  SELECT vin,
         MIN(CASE WHEN checkpoint = 'FINAL_INSPECTION' THEN pass_ts END) AS final_inspection_ts,
         COUNT_IF(checkpoint = 'ROAD_TEST') > 0 AS is_road_tested,
         COUNT_IF(checkpoint = 'CUSTOMER_AUDIT') > 0 AS is_audited
  FROM silver_checkpoint_passes GROUP BY vin
),
defects AS (
  SELECT vin,
         COUNT(*) AS total_defects,
         COUNT_IF(is_inline) AS inline_defects,
         COUNT_IF(is_inline AND severity = 'Critical') AS critical_defects,
         COUNT_IF(detected_at = 'ROAD_TEST') AS road_test_defects,
         COUNT_IF(detected_at = 'CUSTOMER_AUDIT') AS audit_defects,
         COUNT_IF(is_repaired) AS repaired_defects,
         COUNT_IF(is_open) AS open_defects,
         SUM(repair_minutes) AS repair_minutes
  FROM gold_defects GROUP BY vin
)
SELECT v.vin, v.model, v.body_style, v.color, v.is_pilot_build, v.shift, v.build_date,
       p.final_inspection_ts, CAST(p.final_inspection_ts AS DATE) AS inspection_date,
       p.final_inspection_ts IS NOT NULL AS is_inspected,
       coalesce(p.is_road_tested, false) AS is_road_tested, coalesce(p.is_audited, false) AS is_audited,
       coalesce(d.total_defects, 0) AS total_defects, coalesce(d.inline_defects, 0) AS inline_defects,
       coalesce(d.critical_defects, 0) AS critical_defects, coalesce(d.road_test_defects, 0) AS road_test_defects,
       coalesce(d.audit_defects, 0) AS audit_defects, coalesce(d.repaired_defects, 0) AS repaired_defects,
       coalesce(d.open_defects, 0) AS open_defects, coalesce(d.repair_minutes, 0) AS repair_minutes
FROM silver_vehicles v
LEFT JOIN passes p USING (vin)
LEFT JOIN defects d USING (vin);
