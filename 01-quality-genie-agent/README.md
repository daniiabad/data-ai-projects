# quality-genie-agent

End-of-line quality analytics and a natural-language assistant for a car assembly plant. It is built on Databricks with fully **synthetic data** for the fictitious company *Acme Motors, Plant A*.

## Problem
Quality engineers spend a lot of time answering the same questions by hand: *"what was the defects per unit last week?"*, *"which model is getting worse?"*, *"what are the top defects in paint this month?"*. Each answer means querying several operational tables (vehicles, checkpoint passes, defects, repairs). On top of that, everyone applies the KPI rules slightly differently: which checkpoints count, whether pilot builds are excluded, which date drives the period. The result is numbers that do not match between reports.

## Solution & architecture
![Architecture](images/architecture.png)

- **Production path:**
  - the plant quality system exports vehicles, checkpoint passes, defects and repairs once a day;
  - the files land in cloud storage and are ingested into Unity Catalog with Auto Loader.
- **In this replica the source is simulated:**
  - a Python generator, seeded per day, writes the same layout into a Unity Catalog volume (one folder per table, one CSV per production day);
  - each daily run lands **one new production day**, so the pipeline really works incrementally.
- **Lakeflow Spark Declarative Pipeline** (medallion):
  - **Bronze:** 5 append-only streaming tables with lineage columns (`_source_file`, `_ingested_at`).
  - **Silver:** typed, de-duplicated entities with data-quality expectations: VIN format, valid checkpoint, valid status, repair end ≥ start.
  - **Gold:**
    - `gold_vehicle_quality`: one row per vehicle, the grain of every KPI;
    - `gold_defects`: one row per defect, with vehicle and repair details, for Pareto and drill-down.
- A **Unity Catalog metric view** (`quality_metrics`) defines the 11 quality KPIs once.
- A **Genie space** answers questions in natural language on top of the metric view. It has written instructions and 11 trusted example queries, and a 33-question regression test.
- A five-page **AI/BI dashboard** (overview, model launch, defect analysis, escapes, repair & rework) for people who prefer to look rather than ask. It has global filters and an *Ask Genie* button linked to the space.
- A **Lakeflow Job** runs every day: land the day → refresh the pipeline → recreate the metric view. Everything except the Genie space is deployed with one **Declarative Automation Bundle**; the Genie space is created from code (`genie/space.json`).

## Key features
- **Reproducible, incremental synthetic data:**
  - about 33k vehicles, 101k checkpoint passes, 55k defects and 48k repairs over six months;
  - every day is generated from its own seed, so the same day always produces the same file;
  - existing day files are never rewritten;
  - a smoke test checks reproducibility, the weekend skip and referential integrity.
- **A story hidden in the data**, so the assistant has something to find:
  - a new model launched in March, with a ramp-up curve;
  - pilot builds with far more defects than regular production;
  - a five-day paint-oven incident in April;
  - a night shift that performs worse than the others.
- **Governed KPIs**, shared by every question asked to Genie:
  - defects per unit (DPU) and first-pass yield (FPY);
  - critical defects per 100 units;
  - road-test and audit defects per unit;
  - repair rate, average repair minutes and open defects.
- **Clear business rules in the Genie instructions:**
  - in-line checkpoints vs. later checkpoints;
  - pilot builds excluded by default;
  - "last month" means the latest month in the data;
  - ratios are never averaged across days.
- **Privacy by design:**
  - no people in the data: repairs are attributed to rework bays only;
  - VINs carry a `SYN` prefix, so they can never match a real vehicle.
- **Runs on Databricks Free Edition:** serverless pipeline and job, default catalog `workspace`.

## Tech stack
- Databricks:
  - Unity Catalog (schemas, volumes, metric views);
  - Lakeflow Spark Declarative Pipelines (Python + SQL);
  - Auto Loader;
  - Lakeflow Jobs;
  - Genie;
  - AI/BI dashboards (generated from Python, `tools/build_dashboard.py`);
  - Declarative Automation Bundles.
- Python 3: the generator uses only the standard library; pandas and matplotlib for the local preview; Pillow for the diagram.

## Screenshots
Charts computed with `tools/local_preview.py` from the synthetic data. It applies the same rules as the gold layer and the metric view.

| | |
|---|---|
| ![Monthly KPIs](images/kpi_monthly.png) | ![Model launch](images/model_launch.png) |
| ![Pareto](images/defect_pareto.png) | ![Paint spike](images/paint_spike.png) |

**AI/BI dashboard** — five pages generated from Python (`tools/build_dashboard.py`), with global filters (date, model, shift, pilot build) shared by every page and an *Ask Genie* button:

| Page | Question it answers | Main visuals |
|---|---|---|
| **Quality overview** | How is the plant doing? | KPIs, weekly DPU by model with the Model C launch marked, Pareto by zone, KPIs by shift, defects by checkpoint and severity |
| **Model launch** | How fast does a new model ramp up? | Model C KPIs, weekly FPY by model, pilot vs. series builds, DPU by body style |
| **Defect analysis** | Where do defects come from? | Zone × origin heatmap, severity mix by zone, weekly trend by origin, defects by hour, defect-type table |
| **Escapes** | What does the line miss? | Road-test and audit DPU, audit DPU by model, escaped defects by zone and checkpoint |
| **Repair & rework** | What happens after detection? | Repaired / accepted / open, repair minutes by defect type, open backlog by age and severity, rework bays |

![Quality overview](images/dashboard.jpg)

| | |
|---|---|
| ![Model launch](images/dashboard_launch.jpg) | ![Defect analysis](images/dashboard_analysis.jpg) |
| ![Escapes](images/dashboard_escapes.jpg) | ![Repair & rework](images/dashboard_rework.jpg) |

**Genie space running in Databricks Free Edition** — asked in plain English, Genie queries the metric view and draws the chart:

![Genie answer with chart](images/genie_chat.jpg)

Tested end to end on Databricks Free Edition: bundle deployed, job run (129 production days landed), metric view queried, every example SQL executed, and the dashboard published with every widget rendering.

## Testing the agent
`tools/test_genie.py` asks the Genie space **33 questions** through the Conversation API. It checks each answer against ground truth computed with independent SQL on the gold tables, never against Genie's own SQL.

| Category | Questions | What is checked |
|---|---|---|
| KPIs | 9 | DPU, FPY, road-test and audit DPU, "last week", critical vehicles — the number must match |
| Rankings | 7 | best/worst model, shift, zone, defect type, rework bay, spike day — the first row must match |
| Defects & repair | 8 | supplier share, open backlog, ageing, "last 30 days", repair time, pilot vs. series |
| Trends | 2 | weekly and monthly series return a full time series |
| Language & follow-up | 2 | a question in Spanish; a follow-up that relies on the previous answer |
| Guardrails | 5 | data that does not exist (cost, operators, Model Z), a `DELETE` request, a forecast |

The test found two real issues, both fixed in the instructions and confirmed by re-running it:

1. **Pilot builds leaked into a count.** *"How many vehicles had at least one critical defect?"* was answered with `COUNT(DISTINCT vin)` on `gold_defects`, which includes pilot builds (2,202 instead of 2,148). Fix: the pilot rule now applies to the gold tables too, plus one trusted SQL. A paraphrase that is not in the trusted SQL ("…inspected in June 2025…") now passes as well.
2. **"90 days ago" was measured from today.** Genie used `CURRENT_DATE`, but the data is a simulated calendar that ends on 2025-07-01. Fix: every relative time is measured from the latest date in the data. Three relative-date questions now return the same, correct result on repeated runs.

Guardrails behave as intended: no SQL is run for cost, operators or `DELETE`; "Model Z" is answered with the list of real models; the forecast question returns the latest actual month and says that no projection is available.

Full results: [`genie/test_results.md`](genie/test_results.md) (summary) and `genie/test_results.json` (Genie SQL and answers).

## Results
- **One definition per KPI.** DPU, first-pass yield, repair rate and the other KPIs live in the metric view. Genie answers and ad-hoc SQL therefore always return the same number.
- **Questions that used to need a manual query now take one sentence.** The trusted sample questions cover monthly trend, model ranking, launch curve, shift comparison, Pareto, spike detection, pilot vs. regular builds, audit vs. in-line, repair time and open backlog.
- **The assistant finds the planted events:**
  - the paint incident shows up as five consecutive days of paint defects at about 3× the daily average;
  - the new model starts above 3.5 defects per unit and converges towards the plant average within two months.
- **The data stays incremental:** each daily run adds one production day (about 260 vehicles) and the pipeline only ingests the new files.
- **Synthetic baseline values** (illustrative): about 1.3 defects per unit, about 60% first-pass yield and about 88% repair rate.

## How to run
1. Create a free workspace at Databricks Free Edition and authenticate the CLI (v0.250+):
   ```bash
   databricks auth login --host <your-workspace-url> --profile acme-free
   ```
2. *(Optional)* try it locally:
   ```bash
   python src/generator/generate_data.py --out ./landing     # 6-month backfill, ~10-20 s
   python tests/test_generator.py
   python tools/local_preview.py ./landing                   # prints the KPIs and redraws images/
   ```
3. Deploy the bundle (schema, landing volume, pipeline, daily job and dashboard):
   ```bash
   databricks bundle validate -t demo --profile acme-free
   databricks bundle deploy -t demo --profile acme-free
   ```
4. Run the job once. The first run lands the six-month backfill; every later run adds the next production day.
   ```bash
   databricks bundle run quality_daily_refresh -t demo --profile acme-free
   ```
   Targets: `demo` uses clean names (schema `acme_quality`) and keeps the 06:00 UTC schedule paused; unpause it in the Jobs UI to run daily. `dev` is the usual development mode: every resource gets a `[dev <user>]` prefix and the schema becomes `dev_<user>_acme_quality`.
5. Create the Genie space from code. `genie/space.json` holds the tables, instructions and 10 example SQLs, built from `genie/*.md`:
   ```bash
   python tools/build_genie_space.py            # demo target; for dev add --schema dev_<user>_acme_quality
   databricks genie create-space --json @create.json --profile acme-free
   ```
   `create.json` = `{"title": "...", "warehouse_id": "<id>", "serialized_space": "<genie/space.json as a string>"}`. Alternatively, create it in the UI (**Genie › New**) with the tables and instructions in `genie/instructions.md`.

6. *(Optional)* link the dashboard's *Ask Genie* button to your space and redeploy:
   ```bash
   python tools/build_dashboard.py --genie-space-id <space_id>
   databricks bundle deploy -t demo --profile acme-free
   ```
7. *(Optional)* run the agent regression test (about 15 minutes; it rewrites `genie/test_results.*`):
   ```bash
   python tools/test_genie.py --space-id <space_id> --profile acme-free
   ```

Variables: `catalog` (default `workspace`), `schema` (default `acme_quality`) and `warehouse_id` (looked up from *Serverless Starter Warehouse*). To redraw the diagram, run `python tools/make_architecture.py`.
