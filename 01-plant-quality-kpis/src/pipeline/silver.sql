-- Silver: typed, de-duplicated, validated entities (latest landed row wins per key).

CREATE OR REFRESH MATERIALIZED VIEW silver_defect_catalog COMMENT 'Defect catalogue: zone and defect type per code' AS
SELECT defect_code, zone, defect_type, CAST(mean_repair_minutes AS INT) AS mean_repair_minutes
FROM bronze_defect_catalog
QUALIFY ROW_NUMBER() OVER (PARTITION BY defect_code ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_vehicles (
  CONSTRAINT valid_vin EXPECT (vin IS NOT NULL AND length(vin) = 17) ON VIOLATION DROP ROW,
  CONSTRAINT valid_shift EXPECT (shift IN ('Morning', 'Afternoon', 'Night'))
) COMMENT 'One row per vehicle built at Plant A (synthetic VINs, prefix SYN)' AS
SELECT vin, model, body_style, color, is_pilot_build = 'Y' AS is_pilot_build, shift,
       CAST(build_ts AS TIMESTAMP) AS build_ts, CAST(CAST(build_ts AS TIMESTAMP) AS DATE) AS build_date
FROM bronze_vehicles
QUALIFY ROW_NUMBER() OVER (PARTITION BY vin ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_checkpoint_passes (
  CONSTRAINT valid_checkpoint EXPECT (checkpoint IN ('END_OF_LINE', 'FINAL_INSPECTION', 'ROAD_TEST', 'CUSTOMER_AUDIT')) ON VIOLATION DROP ROW
) COMMENT 'One row per vehicle passing a quality checkpoint' AS
SELECT pass_id, vin, checkpoint, CAST(pass_ts AS TIMESTAMP) AS pass_ts
FROM bronze_checkpoint_passes
QUALIFY ROW_NUMBER() OVER (PARTITION BY pass_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_defects (
  CONSTRAINT valid_severity EXPECT (severity IN ('Minor', 'Major', 'Critical')),
  CONSTRAINT valid_status EXPECT (status IN ('Open', 'Repaired', 'Accepted')) ON VIOLATION DROP ROW,
  CONSTRAINT known_code EXPECT (zone IS NOT NULL)
) COMMENT 'One row per defect detected on a vehicle, with zone and type from the catalogue' AS
SELECT d.defect_id, d.vin, d.defect_code, c.zone, c.defect_type, d.detected_at,
       CAST(d.detected_ts AS TIMESTAMP) AS detected_ts, d.severity, d.origin, d.status
FROM bronze_defects d
LEFT JOIN silver_defect_catalog c USING (defect_code)
QUALIFY ROW_NUMBER() OVER (PARTITION BY d.defect_id ORDER BY d._ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_repairs (
  CONSTRAINT end_after_start EXPECT (end_ts >= start_ts) ON VIOLATION DROP ROW
) COMMENT 'One row per repair of a defect in a rework bay' AS
SELECT repair_id, defect_id, repair_bay, outcome,
       CAST(start_ts AS TIMESTAMP) AS start_ts, CAST(end_ts AS TIMESTAMP) AS end_ts,
       timestampdiff(MINUTE, CAST(start_ts AS TIMESTAMP), CAST(end_ts AS TIMESTAMP)) AS repair_minutes
FROM bronze_repairs
QUALIFY ROW_NUMBER() OVER (PARTITION BY repair_id ORDER BY _ingested_at DESC) = 1;
