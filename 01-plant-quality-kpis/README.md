# Plant quality KPIs — from a legacy report to a validated lakehouse and AI assistant

Quality KPIs for a car assembly plant, followed through a whole project: an inherited daily report is put under version control, its numbers are reconciled with the official figure down to zero difference, made fast, migrated to a lakehouse whose source **deletes history**, validated against the old platform, and finally exposed through a governed metric view and a natural-language assistant.

Everything here runs on Databricks Free Edition with **synthetic data** for the fictitious company *Acme Motors, Plant A*. The replica rebuilds each technical problem of the original project with invented data, names and figures.

> [!IMPORTANT]
> **Everything in this project is anonymised.** No real company, plant, product, person, internal system, link or figure appears here. All data is synthetic and produced by the generators in this repo; names, model codes and numbers are invented. Where something comes from real work (the Power BI report), only the design and the logic are kept.

## The project in five acts

| Act | Problem | What was done | In this repo |
|---|---|---|---|
| **1. Report as code** | An inherited daily report nobody dared to touch: no history, no tests, every change a risk. | Definitions moved to text files under git, a changelog and a mock-up before each change, and a **KPI fingerprint**: the daily KPIs saved as a baseline and compared after every change. | `tests/test_kpi_fingerprint.py`, `tests/kpi_fingerprint.csv` |
| **2. KPI reconciliation** | The report's first-pass yield did not match the official figure, some days by several points. | Vehicle-by-vehicle comparison until every gap had a cause. Four bugs: numerator and denominator from different cohorts, `>` instead of `>=` at the checkpoint boundary, a hidden filter, and defects counted once per gate. Difference after the fixes: **0 on every day**, checked by the daily job. | `gold_kpi_reconciliation` (in `src/pipeline/gold.sql`), `src/checks/kpi_checks.py` |
| **3. Performance** | Pages that took minutes to open. | KPIs computed once at the right grain instead of at query time, row-by-row lookups replaced by set operations, aggregation pushed to the database. | `tools/benchmark.py`, `docs/benchmark.csv` |
| **4. Migration** | The new platform's staging layer is a **rolling window**: a vehicle's rows disappear once it leaves the plant, and naming, codes and time zones all changed. | One-off legacy export for history + the new source from the cutover, mapped column by column, accumulated with an **idempotent `MERGE`** (never `INSERT OVERWRITE`) and validated against the source of truth field by field. A first "99 % match" turned out to be a date-window mismatch in the comparison itself, not in the data. | `src/migration/` (`equivalences.csv`, `migrate.py`), job `quality_migration_replay` |
| **5. Governed KPIs & assistant** | Every analyst applied the rules slightly differently. | One metric view with the KPI definitions, a Genie space with written rules and trusted SQL, tested with a 33-question regression suite. | `src/metrics/`, `genie/`, `tools/test_genie.py` |

The AI/BI dashboard and the 33-question Genie test are additions made for this replica.

## Architecture
![Architecture](images/architecture.png)

- **Source (simulated):**
  - a Python generator, seeded per day, writes the plant's quality tables (vehicles, checkpoint passes, defects, repairs) into a Unity Catalog volume, one file per production day;
  - each daily run lands **one new production day**, so the pipeline really works incrementally.
- **Lakeflow Spark Declarative Pipeline** (medallion):
  - **Bronze:** 5 append-only streaming tables with lineage columns (`_source_file`, `_ingested_at`).
  - **Silver:** typed, de-duplicated entities with data-quality expectations: VIN format, valid checkpoint, valid status, repair end ≥ start.
  - **Gold:**
    - `gold_vehicle_quality`: one row per vehicle, the grain of every KPI;
    - `gold_defects`: one row per defect, with vehicle and repair details;
    - `gold_kpi_reconciliation`: the legacy calculation, each fix applied in turn, and the official figure, per day.
- A **Unity Catalog metric view** (`quality_metrics`) defines the 11 quality KPIs once.
- A **Genie space** answers questions in natural language on top of the metric view, with written instructions, 11 trusted example queries and a 33-question regression test.
- A five-page **AI/BI dashboard** with global filters and an *Ask Genie* button.
- **Lakeflow Jobs:**
  - `quality_daily_refresh`, every day: land the day → refresh the pipeline → recreate the metric view → **KPI checks**. The job fails if a reconciled KPI moves away from the official one;
  - `quality_migration_replay`, on demand: replays the migration and writes `migration_runs` and `migration_validation`.
- Everything except the Genie space is deployed with one **Declarative Automation Bundle**; the Genie space is created from code (`genie/space.json`).

## Act 2 — KPI reconciliation
The legacy report and the official figure disagreed on first-pass yield (FPY), by up to 26 points on a single day. `gold_kpi_reconciliation` rebuilds the legacy calculation and removes its bugs one at a time. Every step of the gap is explained, and the last step lands exactly on the official figure.

![Reconciliation](images/reconciliation.png)

| Step | Bug in the legacy calculation | Effect on FPY (whole period) |
|---|---|---|
| Legacy report | — | 57.18 % |
| Same cohort | Numerator = vehicles with a defect *detected* that day; denominator = vehicles *inspected* that day. Two different populations. | +2.98 pp |
| `>=` at the boundary | Defects logged in the same second as the checkpoint pass were dropped by a strict `>`. | −0.64 pp |
| No hidden filter | A filter on one defect origin was left on at report level. | −0.47 pp |
| **Official** | | **59.06 %**, 0 difference on all 157 days |

A fourth bug affected defects per unit: joining each defect to every in-line pass of its vehicle counted it once per gate. That gave a DPU of 2.72 instead of 1.36.

The equality is not checked once and then forgotten. The `kpi_checks` task of the daily job fails if any day drifts, or if the metric view disagrees with the gold table it is built on. Locally, `tests/test_kpi_fingerprint.py` does the same for the generator and the KPI rules: the six-month backfill, 156 days × 4 KPIs, compared with a committed baseline, so a refactor cannot move a number silently.

## Act 3 — Performance
The original project cut a page from minutes to under two seconds with three changes: compute each KPI once at the right grain, replace row-by-row lookups with set operations, and aggregate in the database instead of the client. `tools/benchmark.py` measures the same three patterns on the replica's SQL warehouse. Each pattern runs 3 times with the result cache bypassed; the times are medians, measured client side.

![Benchmark](images/benchmark.png)

On 55k defects the measurement is honest rather than dramatic. The serverless warehouse rewrites the correlated subquery itself, and at this volume a few seconds of round trip dominate the first two pairs. The pattern that still costs a lot is **moving rows to the client**: 15.2 s to bring 55k rows instead of 4.5 s for an 8-row aggregate. The gold tables still pay off where it matters for users: every KPI in the dashboard and in Genie reads one row per vehicle instead of joining four fact tables.

## Act 4 — Migration from a source that deletes history
After the cutover, the new platform's staging layer only keeps vehicles that are still in the plant, a **14-day rolling window**. History before the cutover exists only in a one-off export from the legacy warehouse. That export uses different names, dates as text in local time, and one-letter codes. The mapping is written down column by column in [`src/migration/equivalences.csv`](src/migration/equivalences.csv), and `migrate.py` applies it to both sources.

The job `quality_migration_replay` replays the month after the cutover one day at a time. It writes each day's window to a target table in two ways, so the difference shows:

![Migration](images/migration.png)

- **`INSERT OVERWRITE` of the window** is wrong in a quiet way: each day the window replaces what was there, and every defect detected after the cutover whose vehicle has already left is lost. **4,719 defects** go missing by the end of the month.
- **An idempotent `MERGE`** inserts new keys and updates changed ones, such as a status that moves from *Open* to *Repaired*. It never deletes, so the target keeps everything the source has forgotten.

The result is validated against the source of truth and stored in `migration_validation`:

| Check | Result |
|---|---|
| Defects in the source of truth | 55,313 |
| Missing / unexpected / duplicate keys after `MERGE` | 0 / 0 / 0 |
| Field differences (VIN, checkpoint, timestamp, severity, origin, status) | 0 in each field |
| Second `MERGE` of the same window (inserted + updated) | 0: idempotent |
| Daily counts, both sides by detection date | 100 % |
| Daily counts, migrated side grouped by inspection date | 96.56 %: **a false alarm** |

The last row is the lesson of the original project. A first validation reported "99 %" and looked like data loss. The data was fine: the two sides of the comparison were grouped by different dates. A validation has to be validated too.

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
- Power BI: PBIP/PBIR, TMDL semantic model, DAX, Power Query (M).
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

Tested end to end on Databricks Free Edition: bundle deployed, job run (130 production days landed, KPI checks passing), metric view queried, every example SQL executed, and the dashboard published with every widget rendering.

## Power BI report — Quality Tracker

> [!NOTE]
> **Anonymised report.** The layout, model and DAX come from the real report. Brand, plant, model codes, people, links, logos and data sources were removed or replaced, and every value on screen comes from `generate_data.py`.

[`powerbi/`](powerbi/) holds a real plant quality report, published as a **Power BI project (PBIP)** so it can be read and diffed as text: report pages in PBIR JSON, semantic model in **TMDL**. It is a subset of the original report, with every name, code, link and person removed and the data sources replaced by synthetic CSV files.

- **Semantic model:** 48 tables, 45 relationships, 212 DAX measures, 20 calculated tables (calendar, field parameters, comparison axes, Pareto views).
- **KPIs:**
  - **DPU**: defects per unit at two gates, end of line (DPUM) and final check (DPUT), with an "extended" mode that adds the last-check circuits;
  - **RFT**: right first time, cars that pass the gate with no defect;
  - **AUD**: customer-audit defects per audited car.
- **Pages kept:** menu, DPU, RFT, KPI summary, defect follow-up with breakpoints (post-its), defect and comment search, plus four tooltip pages.
- **What the report does:** daily, weekly and monthly views with "last 6 days / weeks / months" charts; a Pareto of defects by location × nature; change windows (engineering changes) that split vehicles into before and after; post-it cards and alerts linked to recurring defects; repair-time filter; drill to the defect sheet.
- **Data:** every Power Query source reads `DataFolder & "<table>.csv"`. `powerbi/generate_data.py` writes those CSVs (standard library only, seeded): about 28k vehicles, 57k gate passes, 25k defects and 520 post-its over the last 120 days (working days only), ending yesterday, because the calendar and the "yesterday" button are relative to today.

| | |
|---|---|
| ![Menu](images/pbi-menu.png) | ![DPU](images/pbi-dpu.png) |
| ![RFT](images/pbi-rft.png) | ![KPI summary](images/pbi-resumen-kpis.png) |
| ![Defect follow-up](images/pbi-seguimiento.png) | ![Comment search](images/pbi-buscador.png) |

To open it in Power BI Desktop (PBIP preview features on):
```bash
python powerbi/generate_data.py            # writes powerbi/data/*.csv
```
Open `powerbi/QualityTracker.pbip`, set the `DataFolder` parameter to the absolute path of `powerbi/data/` (with the trailing backslash) and refresh.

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
- **Reconciled KPIs:** the legacy FPY and the official one now agree on every day, and the daily job fails if they drift apart.
- **Migration without loss:** 55,313 defects migrated from two differently shaped sources with 0 key and 0 field differences. A plain overwrite would have lost 4,719 of them.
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
   python tests/test_kpi_fingerprint.py                      # KPI regression vs tests/kpi_fingerprint.csv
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
5. Create the Genie space from code. `genie/space.json` holds the tables, instructions and 11 example SQLs, built from `genie/*.md`:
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
7. *(Optional)* replay the migration and redraw the act 2–4 charts:
   ```bash
   databricks bundle run quality_migration_replay -t demo --profile acme-free   # ~15 min
   python tools/plot_story.py --profile acme-free
   python tools/benchmark.py --profile acme-free
   ```
8. *(Optional)* run the agent regression test (about 15 minutes; it rewrites `genie/test_results.*`):
   ```bash
   python tools/test_genie.py --space-id <space_id> --profile acme-free
   ```

Variables: `catalog` (default `workspace`), `schema` (default `acme_quality`) and `warehouse_id` (looked up from *Serverless Starter Warehouse*). To redraw the diagram, run `python tools/make_architecture.py`.
