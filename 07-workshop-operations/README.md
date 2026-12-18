# Workshop operations — from a spreadsheet backend to a governed relational model and lakehouse analytics

The data side of a vehicle workshop app, followed for three months: a workshop app whose backend was a spreadsheet workbook, the data-quality incidents it produced, the move to a relational database with the rules enforced by the database itself, a validated migration with delta sync, and finally a read-only analytics replica on Databricks.

Everything here runs locally (Python standard library + SQLite) or on Databricks Free Edition, with **synthetic data** for the fictitious company *Acme Motors, Plant A*. The replica rebuilds each technical problem of the original project; data, names and figures are invented.

> [!IMPORTANT]
> **Everything in this project is anonymised.** No real company, workshop, customer, vehicle, person, internal system, link or figure appears here. All data is synthetic and produced by the generators in this repo; names, codes, prices and numbers are invented. The workshop app from the real project is not published. Its screenshots below have every real value (customers, vehicles, part references, campaign codes, counts) covered with grey bars; the rest of the repo rebuilds the data problems it raised with synthetic data.

## The project in four acts

| Act | Problem | What was done | In this repo |
|---|---|---|---|
| **1. Run the workshop** | A campaign workshop needed appointments, repairs, parts, stock, invoicing and warranty in one app, fast. | **Power Apps** canvas app over a spreadsheet backend: appointment → repair → invoice flow, stock decreased by repairs, partial invoicing, weekly closing report. 13 versions in three months. | [app screenshots](#power-apps-app-real-project-data-masked) (data masked; the app itself is not published) |
| **2. Fix the data** | Duplicated repairs, durations that made no sense, stock going negative, ids that broke links. | Every incident traced to its root cause and fixed at the source, then turned into a rule the database enforces. | `src/legacy/make_legacy_export.py`, `src/operational/ddl.sql`, `tests/test_operational.py` |
| **3. Migrate** | The workbook was about to cross the 2,000 rows the app could read (the Power Apps delegation limit). Some tables already had. | Relational model in **Microsoft Dataverse** with keys, checks, soft delete and an audit trail. Clean-up and migration, a trial load, then an **atomic delta sync** at cutover, validated against the source down to the cent. Here SQLite plays Dataverse's role. | `src/operational/ddl.sql`, `src/migration/migrate.py`, `src/analytics/capacity.py` |
| **4. Analyse without touching the app** | Managers wanted KPIs, trends and natural-language questions. | Decision: the operational database stays the system of record; analytics get a one-way, read-only replica on Databricks (medallion pipeline, metric view, dashboard, Genie). | `src/pipeline/`, `src/metrics/`, `genie/`, `dashboards/` |

## Architecture
![Architecture](images/architecture.png)

**Why a read-only replica (the act 4 decision).** Letting the app write straight into lakehouse tables was considered and rejected:
- the workshop needs row-level transactions, constraints and immediate consistency, which an operational database gives and analytics tables do not;
- one-way replication keeps a heavy analytical query from ever slowing down the front desk;
- it also keeps one system of record, so there is no question of which copy is right.

**Operational model** (`src/operational/ddl.sql`, 11 tables plus `audit_log`):

```mermaid
erDiagram
  customers ||--o{ appointments : books
  appointments ||--o{ repairs : "has"
  appointments ||--o{ invoices : "one per campaign"
  appointments ||--o{ warranty_lines : "has"
  operations ||--o{ repairs : "is done as"
  operations ||--o{ campaign_parts : "bill of materials"
  parts ||--o{ campaign_parts : "listed in"
  parts ||--o{ stock_movements : "moves"
  repairs ||--o{ stock_movements : "consumes"
  parts ||--o{ purchase_orders : "ordered"
  purchase_orders ||--o{ receipts : "received in parts"
```

## Act 2 — Data-quality incidents
Each incident was found in production. `make_legacy_export.py` plants it again in a copy of the clean data, `migrate.py` fixes it, and the DDL now makes it impossible.

| Symptom | Root cause | Fix | Now enforced by |
|---|---|---|---|
| The same repair appears twice, 2 s apart | The save button fired twice (double click) | Keep the first saved row per appointment × operation | `UNIQUE (appointment_id, operation_id)` on `repairs` |
| A repair closed twice, a day apart | The repair list only showed the first 500 rows, so a repair that was not visible got closed again | Same rule as above; the list limit was raised and the list filtered | same `UNIQUE` key |
| Repairs of "100 minutes" that took one hour | The minutes column really held **hundredths of an hour**, the manufacturer's labour unit | × 0.6 on migration; warranty lines keep the unit explicitly (`hundredths_hour`) | `actual_minutes` documented as minutes, `CHECK > 0` |
| Finished repairs with 0 minutes | The timer was never stopped | Recompute from start and end | `CHECK (actual_minutes > 0)` |
| Times one or two hours off | Local time stored as text | Converted to UTC on migration | ISO UTC timestamps |
| Links between tables lost after edits | Appointments keyed by workbook row number | Standard ids (`prefix-timestamp-hash`) with every child row re-pointed | primary and foreign keys, 0 orphans |
| Stock negative for some parts | Stock was decreased by the **theoretical** bill of materials of every repair started, not by the parts actually used | Give back what undone and not-applicable repairs consumed | `CHECK (stock_on_hand >= 0)` |
| A half-saved receipt | A multi-row save was not atomic | One transaction per business operation | `delta_sync` runs in one transaction |

**10 business rules** are tested by trying to break each one with a bad row: same repair twice, two invoices for one vehicle and campaign, invoiced without a closing time, unknown status, zero minutes, end before start, negative stock, receiving more than ordered, a warranty labour line carrying a part quantity, a repair for a non-existent appointment. A status change is checked to land in `audit_log`. A sync that fails half-way is checked to leave the database untouched.

## Act 3 — Migration with delta sync
![Growth and capacity](images/capacity_growth.png)

The left chart is the reason for the migration. The app could only read the first 2,000 rows of a table. Stock movements crossed that limit in mid-November, and repairs were about to. The right chart is the weekly capacity plan that came out of the same data: labour demand of 42 to 189 hours a week, so 2 to 6 mechanics.

The migration replays what happened: a trial load a few weeks before cutover, then a delta sync at cutover from the same workbook. Both start from exports full of the incidents above.

| Step | Appointments (ins / upd / del) | Repairs inserted | Notes |
|---|---|---|---|
| Trial load | 465 / 0 / 0 | 1,651 | 55 duplicate repairs removed, 26 zero durations recomputed, stock corrected on 54 parts |
| Cutover delta sync | 91 / 33 / 12 | 295 | 33 appointments invoiced since the trial; 12 test rows deleted |
| Same snapshot again | 0 / 0 / 0 | 0 | idempotent |

Validation against the clean source after cutover:

| Check | Result |
|---|---|
| Appointments: missing, extra, or with a different status or closing time | 0 |
| Repairs: missing or extra, or a different end time or duration | 0 |
| Invoices missing or extra | 0 |
| Parts with a different stock | 0 |
| Stock value difference | **0 cents** on €1,882,145.66 |
| Orphan rows (`PRAGMA foreign_key_check`) | 0 |
| Status changes in the audit trail | 33 |

## Act 4 — Analytics replica on Databricks
- **Source (simulated):** a seeded Python generator writes the operational tables into a Unity Catalog volume. It stands in for the replica feed; the same generator, at workshop scale, is the source of truth for acts 2 and 3.
- A **Lakeflow Spark Declarative Pipeline** builds the medallion layers:
  - **Bronze:** 14 append-only streaming tables with lineage columns (`_source_file`, `_ingested_at`).
  - **Silver:** typed, de-duplicated entities with data-quality expectations (valid status, VIN length, positive quantities, end ≥ start).
  - **Gold:** `gold_appointments`, `gold_campaign_kpis`, `gold_mechanic_daily`, `gold_stock_status` (with ABC class and days of cover), `gold_stock_monthly` and `gold_stock_flows`.
- A **Unity Catalog metric view** (`service_center_metrics`) defines the workshop KPIs once.
- The same KPIs feed a **Genie space** (natural-language Q&A with 10 trusted example queries) and an **AI/BI dashboard**.
- Everything except the Genie space is deployed with one **Declarative Automation Bundle**.

The analytics replica runs at scale on purpose. It covers two years at about 70 appointments a day, roughly 460k rows. Acts 2 and 3 use the size of a single workshop: 6 appointments a day over three and a half months, about 7.6k rows.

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
- Power Platform (real project): Power Apps canvas app and Microsoft Dataverse as the operational database; reproduced here with SQLite.
- Databricks:
  - Unity Catalog (schemas, volumes, metric views);
  - Lakeflow Spark Declarative Pipelines (Python + SQL);
  - Auto Loader;
  - Lakeflow Jobs;
  - AI/BI dashboards;
  - Genie;
  - Declarative Automation Bundles.
- SQLite (operational model, constraints, triggers) and Python 3 standard library for the migration.
- Python 3 (standard library), matplotlib for the capacity chart and Pillow for the diagram.

## Screenshots

### Power Apps app (real project, data masked)
The canvas app running on Dataverse. Layout and flow are real; every value that could identify a customer, vehicle, part or figure is covered with a grey bar.

**Home** – today's KPIs and the six areas of the workshop
![Home](images/pa-home.png)

**Appointments** – searchable list with status filters and the appointment form
![Appointments](images/pa-citas.png)

**Mechanic panel** – today / overdue / in-progress queues and repair progress per vehicle
![Mechanic panel](images/pa-mecanico.png)

**Invoicing** – closed repairs waiting for an invoice number, by days pending
![Invoicing](images/pa-facturacion.png)

**Stock** – parts with minimum-level bars, orders, receptions and warranty returns
![Stock](images/pa-stock.png)

**Campaigns** and **Customers** – catalogue screens with brand and segment filters
![Campaigns](images/pa-campanas.png)
![Customers](images/pa-clientes.png)

### Analytics replica on Databricks (synthetic data)
All screenshots in this part come from the deployed replica on Databricks Free Edition.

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
- **Operational side:** 8 data-quality incidents traced to the root cause and turned into database rules; migration validated to 0 differences and 0 cents of stock value; delta sync idempotent.

## How to run
**Acts 2–3 (local, standard library + SQLite):**
```bash
python src/generator/generate_data.py --out ./ops --start 2025-09-01 --end 2025-12-12 --daily 6
python src/legacy/make_legacy_export.py --truth ./ops --out ./legacy_initial --as-of 2025-11-24
python src/legacy/make_legacy_export.py --truth ./ops --out ./legacy_final
python src/migration/migrate.py --db workshop.db --legacy ./legacy_initial --legacy ./legacy_final --truth ./ops
python src/analytics/capacity.py ./ops          # redraws images/capacity_growth.png (needs matplotlib)
python tests/test_operational.py                # rules, audit, atomic sync, migration
```

**Act 4 (Databricks):**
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
