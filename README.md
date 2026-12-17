# Data portfolio

Hands-on data and AI projects built around manufacturing and after-sales service. Each folder is self-contained. Every dataset is synthetic and every project is anonymised: no real company, person, internal system or figure appears.

| Project | Stack | What it shows |
|---|---|---|
| [01 · Plant quality KPIs](01-plant-quality-kpis/) | Databricks · Lakeflow SDP · Unity Catalog metric views · Delta MERGE · Genie · AI/BI · DABs | A quality KPI project end to end: legacy KPI reconciled to zero difference with a daily check, regression fingerprint, migration from a source that deletes history (idempotent MERGE, validated field by field), and a governed Genie assistant tested with 33 questions |
| [07 · Workshop operations](07-workshop-operations/) | SQL (relational model, constraints, triggers) · Python · SQLite · Databricks · Lakeflow SDP · metric views · Genie · AI/BI · DABs | The data side of a workshop app: data-quality incidents traced to root cause and enforced as database rules, a migration from a spreadsheet backend validated to the cent with atomic delta sync, capacity planning, and a read-only analytics replica on Databricks |

More projects coming soon.
