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

-- KPI reconciliation, one row per inspection day. Rebuilds the first-pass yield the way a legacy
-- daily report computed it and removes its four bugs one at a time, so every step of the gap
-- against the official figure (gold_vehicle_quality) is explained. The last step must equal the
-- official figure on every day: src/checks/kpi_checks.py fails the daily job otherwise.
CREATE OR REFRESH MATERIALIZED VIEW gold_kpi_reconciliation
COMMENT 'Daily FPY and DPU: legacy (naive) calculation, each fix applied in turn, and the official figure' AS
WITH inline AS (  -- each in-line defect with the pass of the checkpoint where it was found
  SELECT d.defect_id, d.vin, d.origin, d.detected_ts, CAST(d.detected_ts AS DATE) AS detection_date, p.pass_ts
  FROM silver_defects d
  JOIN silver_checkpoint_passes p ON p.vin = d.vin AND p.checkpoint = d.detected_at
  WHERE d.detected_at IN ('END_OF_LINE', 'FINAL_INSPECTION')
),
inspected AS (SELECT vin, inspection_date FROM gold_vehicle_quality WHERE is_inspected),
official AS (
  SELECT inspection_date AS kpi_date, COUNT(*) AS vehicles_inspected,
         COUNT_IF(inline_defects > 0) AS official_defective, SUM(inline_defects) AS official_defects
  FROM gold_vehicle_quality WHERE is_inspected GROUP BY 1
),
-- 0. legacy report: vehicles with a defect DETECTED that day (not the cohort inspected that day),
--    strict `>` that drops defects logged in the same second as the pass, and a family filter
--    (origin <> 'Design') left on at report level.
naive AS (SELECT detection_date AS kpi_date, COUNT(DISTINCT vin) AS n FROM inline
          WHERE detected_ts > pass_ts AND origin <> 'Design' GROUP BY 1),
-- 1. cohort fix: numerator restricted to the vehicles in the denominator
fix_cohort AS (SELECT i.inspection_date AS kpi_date, COUNT(DISTINCT x.vin) AS n FROM inline x JOIN inspected i USING (vin)
               WHERE x.detected_ts > x.pass_ts AND x.origin <> 'Design' GROUP BY 1),
-- 2. boundary fix: `>=` keeps defects logged in the same second as the pass
fix_boundary AS (SELECT i.inspection_date AS kpi_date, COUNT(DISTINCT x.vin) AS n FROM inline x JOIN inspected i USING (vin)
                 WHERE x.detected_ts >= x.pass_ts AND x.origin <> 'Design' GROUP BY 1),
-- 3. filter fix: no hidden family filter
fix_filter AS (SELECT i.inspection_date AS kpi_date, COUNT(DISTINCT x.vin) AS n FROM inline x JOIN inspected i USING (vin)
               WHERE x.detected_ts >= x.pass_ts GROUP BY 1),
-- DPU double count: legacy joined each defect to every in-line pass of the vehicle (one row per gate)
dpu_naive AS (SELECT i.inspection_date AS kpi_date, COUNT(*) AS n
              FROM inline x JOIN silver_checkpoint_passes p ON p.vin = x.vin AND p.checkpoint IN ('END_OF_LINE', 'FINAL_INSPECTION')
              JOIN inspected i ON i.vin = x.vin GROUP BY 1)
SELECT o.kpi_date, o.vehicles_inspected,
       coalesce(n0.n, 0) AS naive_defective, coalesce(n1.n, 0) AS cohort_defective,
       coalesce(n2.n, 0) AS boundary_defective, coalesce(n3.n, 0) AS filter_defective, o.official_defective,
       1 - coalesce(n0.n, 0) / o.vehicles_inspected AS fpy_naive,
       1 - coalesce(n1.n, 0) / o.vehicles_inspected AS fpy_fix_cohort,
       1 - coalesce(n2.n, 0) / o.vehicles_inspected AS fpy_fix_boundary,
       1 - coalesce(n3.n, 0) / o.vehicles_inspected AS fpy_fix_filter,
       1 - o.official_defective / o.vehicles_inspected AS fpy_official,
       coalesce(dn.n, 0) / o.vehicles_inspected AS dpu_naive,
       o.official_defects / o.vehicles_inspected AS dpu_official
FROM official o
LEFT JOIN naive n0 USING (kpi_date) LEFT JOIN fix_cohort n1 USING (kpi_date)
LEFT JOIN fix_boundary n2 USING (kpi_date) LEFT JOIN fix_filter n3 USING (kpi_date)
LEFT JOIN dpu_naive dn USING (kpi_date);
