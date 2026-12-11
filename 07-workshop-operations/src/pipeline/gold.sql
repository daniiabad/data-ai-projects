-- Gold: business-ready tables for the metric view, Genie and the dashboard.

-- One row per appointment (vehicle visit), enriched with vehicle, campaign and repair effort.
CREATE OR REFRESH MATERIALIZED VIEW gold_appointments COMMENT 'Appointment fact enriched for workshop KPIs' AS
WITH effort AS (
  SELECT r.appointment_id,
         COUNT(*) AS operations_planned,
         COUNT_IF(r.end_ts IS NOT NULL AND NOT r.is_not_applicable) AS operations_done,
         SUM(CASE WHEN r.end_ts IS NOT NULL AND NOT r.is_not_applicable THEN o.est_minutes END) AS est_minutes_done,
         SUM(CASE WHEN NOT r.is_not_applicable THEN r.actual_minutes END) AS actual_minutes
  FROM silver_repairs r JOIN silver_operations o USING (operation_id)
  GROUP BY r.appointment_id
),
campaign AS (  -- category/severity of the visit = most severe campaign on it
  SELECT campaign_code, FIRST(campaign_category) AS campaign_category, FIRST(severity) AS severity
  FROM silver_operations GROUP BY campaign_code
),
visit_campaign AS (
  SELECT v.appointment_id,
         MAX_BY(c.campaign_category, CASE c.severity WHEN 'Critical' THEN 4 WHEN 'High' THEN 3 WHEN 'Medium' THEN 2 ELSE 1 END) AS campaign_category,
         MAX_BY(c.severity, CASE c.severity WHEN 'Critical' THEN 4 WHEN 'High' THEN 3 WHEN 'Medium' THEN 2 ELSE 1 END) AS severity
  FROM (SELECT appointment_id, explode(campaign_codes) AS code FROM silver_appointments) v
  JOIN campaign c ON c.campaign_code = v.code
  GROUP BY v.appointment_id
),
billing AS (
  SELECT appointment_id, COUNT(*) AS invoices, MIN(invoice_date) AS first_invoice_date
  FROM silver_invoices GROUP BY appointment_id
)
SELECT a.appointment_id, a.vin, a.customer_id, c.customer_type,
       CAST(a.entry_ts AS DATE) AS entry_date, date_trunc('WEEK', a.entry_ts) AS entry_week, hour(a.entry_ts) AS entry_hour,
       concat(weekday(a.entry_ts) + 1, ' · ', date_format(a.entry_ts, 'E')) AS entry_weekday,
       a.entry_ts, a.closed_ts, a.status, a.arrival_type,
       a.vehicle_model, a.brand, a.segment, a.powertrain, a.model_year,
       year(a.entry_ts) - a.model_year AS vehicle_age_years, a.odometer_km, a.dealer_region,
       size(a.campaign_codes) AS campaigns_count, a.campaign_codes,
       vc.campaign_category, vc.severity,
       coalesce(e.operations_planned, 0) AS operations_planned, coalesce(e.operations_done, 0) AS operations_done,
       e.est_minutes_done, e.actual_minutes,
       coalesce(b.invoices, 0) AS invoices, b.first_invoice_date,
       datediff(a.closed_ts, a.entry_ts) AS turnaround_days,
       datediff(b.first_invoice_date, CAST(a.closed_ts AS DATE)) AS days_to_invoice,
       a.csat_score,
       a.status = 'Invoiced' AS is_invoiced,
       a.status IN ('Pending repair', 'Pending invoicing') AS is_open,
       a.status = 'Cancelled' AS is_cancelled
FROM silver_appointments a
LEFT JOIN silver_customers c USING (customer_id)
LEFT JOIN effort e USING (appointment_id)
LEFT JOIN visit_campaign vc USING (appointment_id)
LEFT JOIN billing b USING (appointment_id);

-- Campaign performance: volume, effort vs. standard time.
CREATE OR REFRESH MATERIALIZED VIEW gold_campaign_kpis COMMENT 'Monthly campaign volume and labour efficiency' AS
SELECT date_trunc('MONTH', r.start_ts) AS month, r.campaign_code, o.brand, o.vehicle_model, o.campaign_category, o.severity,
       COUNT(DISTINCT r.appointment_id) AS vehicles,
       COUNT_IF(r.end_ts IS NOT NULL AND NOT r.is_not_applicable) AS operations_done,
       COUNT_IF(r.is_not_applicable) AS operations_not_applicable,
       SUM(CASE WHEN r.end_ts IS NOT NULL AND NOT r.is_not_applicable THEN o.est_minutes END) AS standard_minutes,
       SUM(CASE WHEN NOT r.is_not_applicable THEN r.actual_minutes END) AS actual_minutes
FROM silver_repairs r JOIN silver_operations o USING (operation_id)
GROUP BY ALL;

-- Mechanic productivity (pseudonymous mechanic codes only).
CREATE OR REFRESH MATERIALIZED VIEW gold_mechanic_daily COMMENT 'Daily labour per mechanic code' AS
SELECT CAST(r.start_ts AS DATE) AS work_date, date_trunc('WEEK', r.start_ts) AS work_week, r.mechanic, o.campaign_category,
       COUNT(*) AS operations_done,
       SUM(o.est_minutes) AS standard_minutes,
       SUM(r.actual_minutes) AS actual_minutes
FROM silver_repairs r JOIN silver_operations o USING (operation_id)
WHERE r.end_ts IS NOT NULL AND NOT r.is_not_applicable
GROUP BY ALL;

-- Stock status: on-hand vs. minimum, value, consumption, days of cover and ABC class.
CREATE OR REFRESH MATERIALIZED VIEW gold_stock_status COMMENT 'Current stock, value, coverage and ABC class per part' AS
WITH last_day AS (SELECT MAX(movement_date) AS d FROM silver_stock_movements),
usage AS (
  SELECT m.part_id,
         SUM(CASE WHEN m.movement_type <> 'IN' AND m.movement_date > date_sub(l.d, 90) THEN m.quantity END) AS consumed_90d,
         SUM(CASE WHEN m.movement_type <> 'IN' AND m.movement_date > date_sub(l.d, 365) THEN m.quantity END) AS consumed_365d
  FROM silver_stock_movements m CROSS JOIN last_day l GROUP BY m.part_id
),
base AS (
  SELECT p.part_id, p.part_ref, p.description, split(p.description, ' ')[0] AS part_family, p.bin_location, p.unit,
         p.stock_on_hand, p.min_stock, p.unit_price, p.stock_on_hand * p.unit_price AS stock_value,
         coalesce(u.consumed_90d, 0) AS consumed_90d, coalesce(u.consumed_365d, 0) AS consumed_365d,
         coalesce(u.consumed_365d, 0) * p.unit_price AS consumption_value_365d,
         CASE WHEN coalesce(u.consumed_90d, 0) = 0 THEN NULL ELSE round(p.stock_on_hand / (u.consumed_90d / 90.0), 1) END AS days_of_cover
  FROM silver_parts p LEFT JOIN usage u USING (part_id)
  WHERE p.is_active
),
ranked AS (
  SELECT *, SUM(consumption_value_365d) OVER (ORDER BY consumption_value_365d DESC, part_id ROWS UNBOUNDED PRECEDING)
              / NULLIF(SUM(consumption_value_365d) OVER (), 0) AS cumulative_share,
            ROW_NUMBER() OVER (ORDER BY consumption_value_365d DESC, part_id) AS consumption_rank
  FROM base
)
SELECT *,
       CASE WHEN cumulative_share <= 0.8 THEN 'A' WHEN cumulative_share <= 0.95 THEN 'B' ELSE 'C' END AS abc_class,
       stock_on_hand <= min_stock AS below_minimum,
       CASE WHEN stock_on_hand = 0 THEN 'Out of stock' WHEN days_of_cover < 7 THEN 'Critical'
            WHEN stock_on_hand <= min_stock OR days_of_cover < 30 THEN 'Watch' ELSE 'OK' END AS stock_status,
       CASE WHEN days_of_cover IS NULL THEN '5 · No recent use' WHEN days_of_cover < 7 THEN '1 · 0-7 days'
            WHEN days_of_cover < 30 THEN '2 · 7-30 days' WHEN days_of_cover < 90 THEN '3 · 30-90 days' ELSE '4 · 90+ days' END AS coverage_bucket,
       greatest(1, 2 * min_stock - stock_on_hand, CAST(ceil(consumed_90d / 90.0 * 30) AS INT) - stock_on_hand) AS suggested_order_qty
FROM ranked;

-- Month-end stock value (rebuilt backwards from today's stock), consumption and rush purchases.
CREATE OR REFRESH MATERIALIZED VIEW gold_stock_monthly COMMENT 'Month-end inventory value, consumption value and rush orders' AS
WITH months AS (SELECT DISTINCT date_trunc('MONTH', movement_date) AS month FROM silver_stock_movements),
mv AS (SELECT part_id, date_trunc('MONTH', movement_date) AS month, SUM(signed_quantity) AS net FROM silver_stock_movements GROUP BY ALL),
closing AS (
  SELECT mo.month, p.part_id, p.unit_price,
         p.stock_on_hand - coalesce(SUM(CASE WHEN mv.month > mo.month THEN mv.net END), 0) AS closing_units
  FROM months mo CROSS JOIN silver_parts p LEFT JOIN mv ON mv.part_id = p.part_id
  GROUP BY mo.month, p.part_id, p.unit_price, p.stock_on_hand
),
consumption AS (
  SELECT date_trunc('MONTH', m.movement_date) AS month,
         SUM(CASE WHEN m.movement_type <> 'IN' THEN m.quantity * p.unit_price END) AS consumption_value,
         SUM(CASE WHEN m.movement_type = 'IN' THEN m.quantity * p.unit_price END) AS receipts_value
  FROM silver_stock_movements m JOIN silver_parts p USING (part_id) GROUP BY ALL
),
rush AS (
  SELECT date_trunc('MONTH', order_date) AS month, COUNT(*) AS rush_orders, SUM(qty_ordered * unit_cost) AS rush_cost
  FROM silver_purchase_orders WHERE po_number LIKE 'PO-RUSH%' GROUP BY ALL
)
SELECT c.month, SUM(c.closing_units * c.unit_price) AS closing_stock_value,
       FIRST(co.consumption_value) AS consumption_value, FIRST(co.receipts_value) AS receipts_value,
       coalesce(FIRST(r.rush_orders), 0) AS rush_orders, coalesce(FIRST(r.rush_cost), 0) AS rush_cost
FROM closing c LEFT JOIN consumption co USING (month) LEFT JOIN rush r USING (month)
GROUP BY c.month;

-- Monthly stock flows in units and value, by movement type and part family.
CREATE OR REFRESH MATERIALIZED VIEW gold_stock_flows COMMENT 'Monthly stock movements in units and euros' AS
SELECT date_trunc('MONTH', m.movement_date) AS month, m.movement_type, split(p.description, ' ')[0] AS part_family,
       SUM(m.quantity) AS units, SUM(m.quantity * p.unit_price) AS value_eur
FROM silver_stock_movements m JOIN silver_parts p USING (part_id)
GROUP BY ALL;
