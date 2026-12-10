# service-center-databricks-agent

Lakehouse analytics and a natural-language assistant for a vehicle **service center** that executes recall campaigns — built on Databricks with fully **synthetic data** for the fictitious company *Acme Motors, Plant A*.

## Problem
A workshop runs its day-to-day operations in a Power Apps + Dataverse app: appointments, repair orders, campaign operations, parts and invoicing. The app is great for data entry but not for analysis: managers cannot easily answer *"which campaigns take longer than the standard time?"*, *"how many vehicles are waiting to be invoiced?"* or *"which parts will run out next week?"* without exporting to spreadsheets.

## Solution & architecture
![Architecture](images/architecture.png)

- **Production path:** Dataverse tables are exported incrementally with **Azure Synapse Link** and ingested into Unity Catalog with **Lakeflow Connect / Auto Loader**.
- **In this replica the ingestion is simulated:** a seeded Python generator writes the same folder layout (one folder per table, monthly CSV partitions) into a Unity Catalog volume, so the rest of the platform is identical.
- A **Lakeflow Spark Declarative Pipeline** builds the medallion layers:
  - **Bronze** – 14 append-only streaming tables with lineage columns (`_source_file`, `_ingested_at`).
  - **Silver** – typed, de-duplicated entities with data-quality expectations (valid status, VIN length, positive quantities, end ≥ start).
  - **Gold** – `gold_appointments`, `gold_campaign_kpis`, `gold_mechanic_daily`, `gold_stock_status` (with ABC class and days of cover), `gold_stock_monthly` and `gold_stock_flows`.
- A **Unity Catalog metric view** (`service_center_metrics`) defines the workshop KPIs once.
- The same KPIs feed a **Genie space** (natural-language Q&A with 10 trusted example queries) and an **AI/BI dashboard**.
- Everything except the Genie space is deployed with one **Declarative Automation Bundle**.

## Key features
- **Reproducible synthetic data:** fixed seed, standard library only, ~460k rows across 14 tables (≈38k visits and ≈120k repair operations over two years). It runs in under 20 s locally and is covered by a smoke test (identical output per seed, referential integrity, one invoice per vehicle and campaign).
- **Car-domain data:** a fictitious line-up of 7 models across 3 brands, segments, powertrains (petrol, diesel, hybrid, electric), model year and mileage. Campaigns have a category (safety recall, emissions, software, quality) and a severity. The data also includes dealer regions and a post-invoice satisfaction score.
- **Realistic business rules:**
  - appointment lifecycle (`Not arrived → Pending repair → Pending invoicing → Invoiced`, plus `Cancelled`);
  - one invoice per vehicle × campaign;
  - labour standard vs. actual time;
  - parts consumed by repairs and counter sales;
  - demand-driven weekly replenishment, plus rush orders when a part runs out;
  - each mechanic has a different speed against the standard time;
  - a home-repair partner flow and a warranty inspection flow.
- **Privacy by design:** no names, plates, phones or e-mails are generated. Mechanics are pseudonymous codes and VINs carry a `SYN` prefix.
- **Governed KPIs:** 10 measures in the metric view are reused by Genie and the dashboard: appointments, invoiced, open, cancellation rate, turnaround, days to invoice, labour hours, labour efficiency…
- **5-page AI/BI dashboard** with global filters (date, model, powertrain, region, customer type, campaign category) and an *Ask Genie* entry point:
  - Workshop week;
  - Productivity;
  - Campaigns & vehicles;
  - Stock · inventory health;
  - Customers & regions.
- **One-command deployment** to Databricks Free Edition (serverless pipeline and job). The Genie space is created by a script from the versioned `genie/` files.

## Tech stack
- Databricks:
  - Unity Catalog (schemas, volumes, metric views);
  - Lakeflow Spark Declarative Pipelines (Python + SQL);
  - Auto Loader;
  - Lakeflow Jobs;
  - AI/BI dashboards;
  - Genie;
  - Declarative Automation Bundles.
- Python 3 (standard library) and Pillow for the diagram.
- Reference source system: Power Apps, Dataverse, Azure Synapse Link.

## Screenshots
All screenshots come from the deployed replica on Databricks Free Edition (synthetic data only).

**Workshop week** – KPIs, booking-to-invoice flow, weekly status and arrival heatmap
![Workshop week](images/01_workshop_week.png)

**Productivity** – efficiency by campaign category, efficiency bands and mechanic scorecard
![Productivity](images/02_productivity.png)

**Campaigns & vehicles** – category → model → powertrain sankey, severity and monthly trend
![Campaigns & vehicles](images/03_campaigns_vehicles.png)

**Stock · inventory health** – inventory value vs. consumption, coverage traffic light, ABC analysis and consumption heatmap
![Stock](images/04_stock_inventory_health.png)

**Customers & regions** – CSAT by region and segment, customer mix and vehicle age
![Customers & regions](images/05_customers_regions.png)

## Results
- **Pipeline:** an end-to-end run (generate → bronze → silver → gold → metric view) is triggered by one job. The gold tables answer the typical manager questions in a single query instead of a spreadsheet export.
- **Data volume:** ≈460k synthetic rows. That is ~50–100× the volume of a real single-site workshop, enough to make partitioning and incremental processing meaningful.
- **KPI layer:** 10 governed KPIs and 10 trusted Genie examples, so natural-language answers use the same definitions as the dashboard.
- **Quality:** data-quality expectations on every silver entity, and a reproducibility test for the generator.

## How to run
1. Create a free workspace at Databricks Free Edition and authenticate the CLI (v0.250+):
   ```bash
   databricks auth login --host <your-workspace-url> --profile acme-free
   ```
2. *(Optional)* try the generator locally:
   ```bash
   python src/generator/generate_data.py --out ./landing
   python tests/test_generator.py
   ```
3. Deploy the bundle (schema, landing volume, pipeline, job and dashboard):
   ```bash
   databricks bundle validate -t dev --profile acme-free
   databricks bundle deploy -t dev --profile acme-free
   ```
4. Run everything: generate the synthetic export, refresh the pipeline and create the metric view.
   ```bash
   databricks bundle run service_center_end_to_end -t dev --profile acme-free
   ```
5. Open **Dashboards › Acme Motors - Service Center Overview** and publish it.
6. Create the Genie space from the versioned instructions and examples, then link it to the dashboard:
   ```bash
   python tools/create_genie.py --catalog workspace --schema <deployed schema> --warehouse <warehouse id> --profile acme-free
   python tools/build_dashboard.py <genie space id>   # adds the Ask Genie button
   databricks bundle deploy -t dev --profile acme-free
   ```

Variables: `catalog` (default `workspace`), `schema` (default `acme_service_center`) and `warehouse_id` (looked up from *Serverless Starter Warehouse*). To regenerate the derived assets:
```bash
python tools/build_dashboard.py      # dashboards/service_center_overview.lvdash.json
python tools/make_architecture.py    # images/architecture.png
```
