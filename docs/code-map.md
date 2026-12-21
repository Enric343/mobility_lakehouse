# Code map

How the code is organized and how a run flows through it. For the tables and
the design decisions, see the [lakehouse map](lakehouse.md).

## One script per pipeline step

Each step of the Airflow DAG is one Python script in `scripts/`. The SQL is
written inside the script, in functions that call `con.execute("""...""")`, so
each step reads from top to bottom ([ADR 012](decisions/012-python-step-scripts.md)).

```text
scripts/
├─ common.py                  paths, source files, ENUM domains, gold_rules(), connect(), run_checks()
├─ download_data.py           1 · raw MITMA, INE and BOE files → data/raw/
├─ create_tables.py           2 · catalog + every Bronze, Silver and Gold table
├─ load_bronze.py             3 · raw files → Bronze, checks, commit
├─ bronze_to_silver.py        4 · Bronze → Silver star schema, checks, commit
├─ silver_to_gold.py          5 · Silver → Gold typical day (BQ1), checks, commit
├─ gravity_model.py           6 · gravity model fit (BQ2) → Gold, checks, commit
├─ floating_population.py     7 · Silver → Gold floating population (BQ3), checks, commit
├─ render_report.py           8 · Gold → HTML report of BQ1 and BQ2 with charts and maps
└─ render_floating_report.py  9 · Gold → interactive BQ3 report (own charts and maps)
dags/mobility_sprint3.py  runs the nine scripts in order
```

`common.py` is the only shared module. It holds what every step needs: the
data folders, the source file names, the default sample week, the `ENUM`
domains of the logical model and three functions:

- `connect()` opens DuckDB with 4 threads and 4 GB, attaches the DuckLake
  catalog as `lake` and creates the `ENUM` types.
- `gold_rules()` creates the rules shared by the Gold steps: the day-type
  macros (ADR 010) and the `zone_levels` table of Spanish districts per level.
- `run_checks()` runs a query that returns `(check_name, issues)` rows, prints
  `PASS`/`FAIL` and stops the script when a check fails. Stopping before
  `COMMIT` rolls the open transaction back, so nothing is written.

Every step except the download takes an optional window `[start] [end]` (the
sample week by default) and `--lake-dir`.

## What each step does

| Step | Reads | Writes | Transactions | Checks |
|---|---|---|---|---|
| `download_data.py` | MITMA, INE and BOE websites | `data/raw/` | — | 52 provinces in 19 communities; complete file size |
| `create_tables.py` | — | every table, partitions, load records | one | — |
| `load_bronze.py` | `data/raw/` | `bronze_*`, `reference_load`, `mobility_loads` | one for the reference files, one per daily file | zoning coverage and keys, INE and BOE contents; daily file date, hours, numbers, duplicate keys, source columns |
| `bronze_to_silver.py` | `bronze_*` | `silver_*`, `reference_load`, `mobility_loads` | one for the reference tables, one per daily file | keys, references, INE population and DIRCE totals; daily total equal to Bronze, zones and `ENUM` activities |
| `silver_to_gold.py` | `silver_*` | BQ1 Gold tables | one per window | totals kept at every level and pattern basis, quartile order, day labels, `ENUM` domains |
| `gravity_model.py` | `silver_*` | `gold_gravity_calibration`, `gold_infrastructure_gaps`, `gold_gravity_zone_ranking` | one per window | fit per level, estimates follow the fit, residual quantile, ranking totals |
| `floating_population.py` | `silver_*` | `gold_floating_population`, `gold_floating_patterns`, `gold_floating_flows`, `gold_daytime_presence` | one per window | residents and people present kept per night and level, row identities and the ratio rule, pattern totals per period, inbound = visitors and inbound = outbound, people kept every hour, `ENUM` domains |
| `render_report.py` | BQ1 and BQ2 Gold (read-only) | `data/reports/<start>_<end>/index.html` | — | Gold rows exist for the window |
| `render_floating_report.py` | BQ3 Gold (read-only) | `data/reports/<start>_<end>/floating_population/index.html` | — | Gold rows exist for the window |

## How a run flows

```text
download_data.py ──► data/raw/
       │
create_tables.py ──► empty tables (kept if they exist)
       │
load_bronze.py
  reference files loaded? ── no ──► 7 reference tables → checks → COMMIT + reference_load('bronze')
  for each day and dataset not in mobility_loads('bronze'):
       read the CSV → checks → COMMIT Bronze rows + mobility_loads('bronze')
       │
bronze_to_silver.py
  reference tables built? ── no ──► dimensions, holidays, metrics → checks → COMMIT + reference_load('silver')
  for each day in Bronze and not in mobility_loads('silver'):
       aggregate the Bronze day → checks (total = Bronze total) → COMMIT Silver rows + mobility_loads('silver')
       │
silver_to_gold.py  (needs every day of the window in Silver)
  BEGIN · delete the window · per level: network profile → k-means → OD patterns by origin bucket
  · checks · COMMIT
       │
gravity_model.py   (needs every day of the window in Silver)
  BEGIN · delete the window · per level: masses → pairs → least squares → estimates → ranking · checks · COMMIT
       │
floating_population.py   (needs trips and overnight stays for every day, or --allow-missing-days)
  BEGIN · delete the window · zone calendar and periods · nights per zone, one month at a time
  → patterns, one level at a time → inbound and outbound flows, one month at a time
  → hourly flows, one day at a time → daytime presence · checks · COMMIT
       │
render_report.py ──► BQ1 and BQ2 report (read-only)
render_floating_report.py ──► BQ3 report with its maps in one HTML file (read-only)
```

A failed check stops the script before `COMMIT`. Bronze and Silver commit
separately, so a Silver failure keeps the loaded Bronze file; the next run
skips work already recorded in `mobility_loads` and `reference_load`.

## Inside the Gold steps

- **Levels.** Silver stores districts. The temp table `zone_levels` lists each
  Spanish district once per level with the zone that contains it, so a join
  turns district trips into municipality or GAU trips. Foreign zones are left
  out there ([ADR 009](decisions/009-gold-spain-only.md)). `common.gold_rules()`
  builds it for both Gold steps that use it. `floating_population.py` adds
  provinces and communities to it in `floating_levels` ([ADR 015](decisions/015-floating-population-seasons-flows.md)).
- **Periods.** `floating_population.py` puts each night in four periods (its
  season of that year, its season over all years, its year, the whole window)
  in the temp table `night_periods`; patterns and flows group by it.
- **Origin buckets.** `silver_to_gold.py` aggregates the OD trips of one group
  of origins at a time (`hash(origin) % buckets`, one bucket per three days of
  the window). A long window never holds the full OD table in memory.
- **Non-SQL parts.** k-means (`cluster_days`) uses scikit-learn on the 24
  hourly shares of each day; the gravity fit (`fit`) uses `numpy.linalg.lstsq`.
  Both read their input with a query and write their result back to DuckDB.
- **BQ3 report.** `render_floating_report.py` turns zone polygons into small
  coordinate lists, the Gold values into arrays and each chart into a short
  description (series, axes, tooltip template). `PAGE_SCRIPT`, inside the same
  file, draws the maps on a canvas, the charts as SVG, runs the animations and
  the tabs; no chart or map library or internet is needed. The zone analysis
  (`zone_features`, `zone_analysis`) computes the `FEATURES` of every GAU-level
  zone and their percentiles in Python; the page only looks them up.

[Lakehouse map](lakehouse.md) · [Bronze to Silver](bronze-to-silver.md) · [Runbook](runbook.md) · [Table catalog](tables/README.md)
