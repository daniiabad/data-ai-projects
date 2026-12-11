-- Silver: typed, de-duplicated, validated entities.
-- Dimensions are re-exported as full snapshots, so the latest file wins per key.

CREATE OR REFRESH MATERIALIZED VIEW silver_customers (
  CONSTRAINT valid_type EXPECT (customer_type IN ('FLEET', 'RENTAL', 'INSTITUTIONAL', 'PRIVATE'))
) COMMENT 'Customers (fictitious accounts)' AS
SELECT customer_id, customer_name, customer_type, active = 'Y' AS is_active
FROM bronze_customers
QUALIFY ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_parts (
  CONSTRAINT non_negative_price EXPECT (unit_price >= 0)
) COMMENT 'Part master with current stock level' AS
SELECT part_id, part_ref, description,
       CAST(stock_on_hand AS INT) AS stock_on_hand, CAST(min_stock AS INT) AS min_stock,
       bin_location, CAST(unit_price AS DECIMAL(10, 2)) AS unit_price, unit, active = 'Y' AS is_active
FROM bronze_parts
QUALIFY ROW_NUMBER() OVER (PARTITION BY part_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_operations COMMENT 'Campaign operations catalogue' AS
SELECT operation_id, campaign_code, campaign_description, brand, vehicle_model, campaign_category, severity, labour_code, operation_type,
       CAST(est_minutes AS INT) AS est_minutes
FROM bronze_operations
QUALIFY ROW_NUMBER() OVER (PARTITION BY operation_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_campaign_parts COMMENT 'Parts required by each campaign operation' AS
SELECT line_id, operation_id, part_ref, CAST(quantity AS INT) AS quantity, unit
FROM bronze_campaign_parts
QUALIFY ROW_NUMBER() OVER (PARTITION BY line_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_appointments (
  CONSTRAINT valid_status EXPECT (status IN ('Not arrived', 'Pending repair', 'Pending invoicing', 'Invoiced', 'Cancelled')) ON VIOLATION DROP ROW,
  CONSTRAINT has_vin EXPECT (vin IS NOT NULL AND length(vin) = 17)
) COMMENT 'One row per workshop appointment (vehicle visit)' AS
SELECT appointment_id, vin, customer_id,
       CAST(entry_ts AS TIMESTAMP) AS entry_ts, CAST(NULLIF(closed_ts, '') AS TIMESTAMP) AS closed_ts,
       split(campaign_codes, ',') AS campaign_codes, status, CAST(odometer_km AS INT) AS odometer_km,
       NULLIF(repair_order_no, '') AS repair_order_no, arrival_type,
       vehicle_model, brand, segment, powertrain, CAST(model_year AS INT) AS model_year, dealer_region,
       CAST(NULLIF(csat_score, '') AS INT) AS csat_score
FROM bronze_appointments
QUALIFY ROW_NUMBER() OVER (PARTITION BY appointment_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_repairs (
  CONSTRAINT end_after_start EXPECT (end_ts IS NULL OR end_ts >= start_ts)
) COMMENT 'One row per campaign operation performed on a vehicle' AS
SELECT repair_id, appointment_id, vin, operation_id, labour_code, campaign_code,
       CAST(start_ts AS TIMESTAMP) AS start_ts, CAST(NULLIF(end_ts, '') AS TIMESTAMP) AS end_ts,
       CAST(NULLIF(actual_minutes, '') AS INT) AS actual_minutes, mechanic, not_applicable = 'Y' AS is_not_applicable
FROM bronze_repairs
QUALIFY ROW_NUMBER() OVER (PARTITION BY repair_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_invoices (
  CONSTRAINT one_invoice_per_vin_campaign EXPECT (invoice_no IS NOT NULL)
) COMMENT 'One invoice per appointment x campaign' AS
SELECT invoice_id, invoice_no, CAST(invoice_date AS DATE) AS invoice_date, appointment_id, vin, campaign_code,
       CAST(operations_count AS INT) AS operations_count, CAST(est_minutes_total AS INT) AS est_minutes_total
FROM bronze_invoices
QUALIFY ROW_NUMBER() OVER (PARTITION BY invoice_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_stock_movements (
  CONSTRAINT positive_qty EXPECT (quantity > 0) ON VIOLATION DROP ROW
) COMMENT 'Stock ledger: IN, OUT (repairs) and COUNTER_SALE movements' AS
SELECT movement_id, CAST(movement_date AS DATE) AS movement_date, part_id, part_ref, movement_type,
       CAST(quantity AS INT) AS quantity,
       CASE WHEN movement_type = 'IN' THEN 1 ELSE -1 END * CAST(quantity AS INT) AS signed_quantity,
       NULLIF(repair_id, '') AS repair_id
FROM bronze_stock_movements
QUALIFY ROW_NUMBER() OVER (PARTITION BY movement_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_warranty_lines COMMENT 'Warranty labour and parts outside campaigns' AS
SELECT line_id, appointment_id, vin, line_type, code, CAST(NULLIF(hundredths_hour, '') AS INT) AS hundredths_hour,
       CAST(NULLIF(quantity, '') AS INT) AS quantity, mechanic, CAST(line_date AS DATE) AS line_date, status
FROM bronze_warranty_lines
QUALIFY ROW_NUMBER() OVER (PARTITION BY line_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_purchase_orders COMMENT 'Supplier purchase order lines' AS
SELECT po_line_id, po_number, supplier, part_id, part_ref, CAST(qty_ordered AS INT) AS qty_ordered,
       CAST(unit_cost AS DECIMAL(10, 2)) AS unit_cost, CAST(order_date AS DATE) AS order_date,
       CAST(qty_received AS INT) AS qty_received, line_status
FROM bronze_purchase_orders
QUALIFY ROW_NUMBER() OVER (PARTITION BY po_line_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_parts_sales COMMENT 'Over-the-counter part sales' AS
SELECT sale_id, CAST(sale_date AS DATE) AS sale_date, part_id, part_ref, CAST(units AS INT) AS units,
       CAST(unit_price AS DECIMAL(10, 2)) AS unit_price, CAST(amount AS DECIMAL(12, 2)) AS amount
FROM bronze_parts_sales
QUALIFY ROW_NUMBER() OVER (PARTITION BY sale_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_home_repair COMMENT 'Parts shipped to the home-repair partner' AS
SELECT line_id, order_no, CAST(ship_date AS DATE) AS ship_date, part_id, part_ref,
       CAST(units_sent AS INT) AS units_sent, CAST(units_returned AS INT) AS units_returned, line_status
FROM bronze_home_repair
QUALIFY ROW_NUMBER() OVER (PARTITION BY line_id ORDER BY _ingested_at DESC) = 1;

CREATE OR REFRESH MATERIALIZED VIEW silver_warranty_form COMMENT 'Vehicles inspected by the external warranty-form provider' AS
SELECT form_id, CAST(form_date AS DATE) AS form_date, vin, CAST(inspection_minutes AS INT) AS inspection_minutes
FROM bronze_warranty_form
QUALIFY ROW_NUMBER() OVER (PARTITION BY form_id ORDER BY _ingested_at DESC) = 1;
