# Sample questions with expected SQL

Table names are unqualified; the space resolves them in the project catalog/schema.

### 1. How many appointments did we have each month, and how many were invoiced?
```sql
SELECT `Entry Month`, MEASURE(`Appointments`) AS appointments, MEASURE(`Invoiced Appointments`) AS invoiced
FROM service_center_metrics
GROUP BY ALL
ORDER BY `Entry Month`;
```

### 2. What is the average turnaround time by customer type?
```sql
SELECT `Customer Type`, ROUND(MEASURE(`Avg Turnaround Days`), 2) AS avg_turnaround_days
FROM service_center_metrics
GROUP BY ALL
ORDER BY avg_turnaround_days DESC;
```

### 3. Which 10 campaigns had the most vehicles in the last 3 months?
```sql
SELECT campaign_code, brand, SUM(vehicles) AS vehicles
FROM gold_campaign_kpis
WHERE month >= add_months(date_trunc('MONTH', (SELECT MAX(month) FROM gold_campaign_kpis)), -2)
GROUP BY campaign_code, brand
ORDER BY vehicles DESC
LIMIT 10;
```

### 4. How many vehicles are waiting to be repaired or invoiced right now?
```sql
SELECT status, COUNT(*) AS vehicles
FROM gold_appointments
WHERE is_open
GROUP BY status;
```

### 5. Which vehicle models and powertrains bring the most safety recalls?
```sql
SELECT `Vehicle Model`, `Powertrain`, MEASURE(`Appointments`) AS visits, ROUND(MEASURE(`Avg CSAT`), 2) AS avg_csat
FROM service_center_metrics
WHERE `Campaign Category` = 'Safety recall'
GROUP BY ALL
ORDER BY visits DESC
LIMIT 15;
```

### 6. Which campaigns take longer than their standard time?
```sql
SELECT campaign_code, SUM(standard_minutes) AS standard_minutes, SUM(actual_minutes) AS actual_minutes,
       ROUND(SUM(standard_minutes) / SUM(actual_minutes), 3) AS efficiency
FROM gold_campaign_kpis
GROUP BY campaign_code
HAVING SUM(actual_minutes) > SUM(standard_minutes)
ORDER BY efficiency
LIMIT 20;
```

### 7. Which parts are below minimum stock and how many should we order?
```sql
SELECT part_ref, description, stock_on_hand, min_stock, suggested_order_qty, days_of_cover
FROM gold_stock_status
WHERE below_minimum
ORDER BY consumed_90d DESC;
```

### 8. What is the total value of the parts inventory?
```sql
SELECT ROUND(SUM(stock_value), 2) AS inventory_value, COUNT_IF(below_minimum) AS parts_below_minimum
FROM gold_stock_status;
```

### 9. What is the cancellation rate by arrival type?
```sql
SELECT `Arrival Type`, ROUND(MEASURE(`Cancellation Rate`) * 100, 2) AS cancellation_rate_pct, MEASURE(`Appointments`) AS appointments
FROM service_center_metrics
GROUP BY ALL
ORDER BY cancellation_rate_pct DESC;
```

### 10. How many operations did each mechanic complete last week?
```sql
SELECT mechanic, SUM(operations_done) AS operations, ROUND(SUM(actual_minutes) / 60.0, 1) AS hours,
       ROUND(SUM(standard_minutes) / SUM(actual_minutes), 3) AS efficiency
FROM gold_mechanic_daily
WHERE work_date >= date_sub((SELECT MAX(work_date) FROM gold_mechanic_daily), 6)
GROUP BY mechanic
ORDER BY operations DESC;
```
