# Sample questions with expected SQL

Table names are unqualified; the space resolves them in the project catalog/schema.
Pilot builds are excluded unless the question asks for them.

### 1. What were the defects per unit and first-pass yield each month?
```sql
SELECT `Inspection Month`,
       MEASURE(`Vehicles Inspected`) AS vehicles,
       ROUND(MEASURE(`Defects per Unit`), 2) AS dpu,
       ROUND(100 * MEASURE(`First-Pass Yield`), 1) AS fpy_pct
FROM quality_metrics
WHERE `Pilot Build` = false
GROUP BY ALL
ORDER BY `Inspection Month`;
```

### 2. Which model has the highest defects per unit?
```sql
SELECT `Model`, ROUND(MEASURE(`Defects per Unit`), 2) AS dpu, MEASURE(`Vehicles Inspected`) AS vehicles
FROM quality_metrics
WHERE `Pilot Build` = false
GROUP BY ALL
ORDER BY dpu DESC;
```

### 3. How did Model C quality evolve week by week after its launch?
```sql
SELECT `Inspection Week`,
       ROUND(MEASURE(`Defects per Unit`), 2) AS dpu,
       ROUND(100 * MEASURE(`First-Pass Yield`), 1) AS fpy_pct
FROM quality_metrics
WHERE `Model` = 'Model C' AND `Pilot Build` = false
GROUP BY ALL
ORDER BY `Inspection Week`;
```

### 4. Compare the three shifts on defects per unit and critical defects.
```sql
SELECT `Shift`,
       ROUND(MEASURE(`Defects per Unit`), 2) AS dpu,
       ROUND(MEASURE(`Critical Defects per 100 Units`), 2) AS critical_per_100
FROM quality_metrics
WHERE `Pilot Build` = false
GROUP BY ALL
ORDER BY dpu DESC;
```

### 5. Top 10 defect types found in line last month (Pareto).
```sql
WITH last_month AS (SELECT date_trunc('MONTH', MAX(detection_date)) AS m FROM gold_defects)
SELECT zone, defect_type, COUNT(*) AS defects,
       ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_of_total
FROM gold_defects, last_month
WHERE is_inline AND NOT is_pilot_build AND date_trunc('MONTH', detection_date) = last_month.m
GROUP BY zone, defect_type
ORDER BY defects DESC
LIMIT 10;
```

### 6. Was there any day with an unusual spike in paint defects?
```sql
WITH daily AS (
  SELECT detection_date, COUNT_IF(zone = 'Paint') AS paint_defects
  FROM gold_defects
  WHERE is_inline AND NOT is_pilot_build
  GROUP BY detection_date
)
SELECT detection_date, paint_defects,
       ROUND(paint_defects / AVG(paint_defects) OVER (), 2) AS ratio_to_average
FROM daily
ORDER BY ratio_to_average DESC
LIMIT 10;
```

### 7. How much worse are pilot builds than regular production for Model C?
```sql
SELECT `Pilot Build`,
       MEASURE(`Vehicles Inspected`) AS vehicles,
       ROUND(MEASURE(`Defects per Unit`), 2) AS dpu,
       ROUND(100 * MEASURE(`First-Pass Yield`), 1) AS fpy_pct
FROM quality_metrics
WHERE `Model` = 'Model C'
GROUP BY ALL;
```

### 8. What are the audit defects per unit by month, and how does it compare with the in-line DPU?
```sql
SELECT `Inspection Month`,
       MEASURE(`Vehicles Audited`) AS audited,
       ROUND(MEASURE(`Audit Defects per Unit`), 2) AS audit_dpu,
       ROUND(MEASURE(`Defects per Unit`), 2) AS inline_dpu
FROM quality_metrics
WHERE `Pilot Build` = false
GROUP BY ALL
ORDER BY `Inspection Month`;
```

### 9. Which defect types take the longest to repair, on average?
```sql
SELECT zone, defect_type, COUNT(*) AS repairs, ROUND(AVG(repair_minutes), 1) AS avg_repair_minutes
FROM gold_defects
WHERE is_repaired
GROUP BY zone, defect_type
HAVING COUNT(*) >= 50
ORDER BY avg_repair_minutes DESC
LIMIT 10;
```

### 10. How many defects are still open, by severity and checkpoint?
```sql
SELECT severity, detected_at, COUNT(*) AS open_defects
FROM gold_defects
WHERE is_open
GROUP BY severity, detected_at
ORDER BY CASE severity WHEN 'Critical' THEN 1 WHEN 'Major' THEN 2 ELSE 3 END, open_defects DESC;
```

### 11. How many vehicles had at least one critical in-line defect?
```sql
SELECT COUNT_IF(critical_defects > 0) AS vehicles_with_critical_defect,
       ROUND(100.0 * COUNT_IF(critical_defects > 0) / COUNT(*), 1) AS pct_of_inspected
FROM gold_vehicle_quality
WHERE is_inspected AND NOT is_pilot_build;
```
