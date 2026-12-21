# Project progress

For architecture and dataset lookup, start with the [lakehouse map](lakehouse.md)
or the [table catalog](tables/README.md). This page records verified milestones.

## Sprint 1 · Schema design and prototyping

Complete for the assignment's schema and SQL proof-of-concept scope.

- Bronze, Silver, and Gold contracts describe sources, grains, keys, and target
  partitioning. Gold covers all three business questions at design level.
- The seven-day proof of concept converts district trips and overnight records
  from CSV-backed Bronze views to typed Silver facts. It then groups districts
  into municipalities for the weekday/weekend OD-hour trip averages and creates
  daily district overnight balances. (Before the district-grain change it read
  the municipal trips file; the counts below are from that run.)
- The exploration notebook preserves the source, zoning, demographic, and
  holiday findings. The Silver schema notebook uses the shared DuckDB DDL.

### Verification

Ran `python scripts/run_sprint1.py` in DuckDB 1.5.6 with the local files for
2023-03-06 through 2023-03-12. All eight checks passed, covering dates, keys,
measures, row counts, zone references, and conservation of trips and people.

| Result | Rows |
|---|---:|
| `silver_fact_trips` | 33,257,157 |
| `silver_fact_overnight` | 2,744,005 |
| `gold_typical_day_patterns` | 5,571,796 |
| `gold_overnight_presence` | 26,201 |

The Sprint 1 command was rerun after sharing the fact SQL with Sprint 2. The
eight checks passed and all four row counts matched the original run.

## Sprint 2 · DuckLake implementation and ingestion

Complete for the local lakehouse, source ingestion, Bronze checks and initial
Silver tables. `scripts/run_sprint2.py` loads the MITMA, INE and BOE inputs and
reuses the reference snapshot across date ranges. The downloader now extracts the
INE province list from the official page. [Runbook](runbook.md) · [Source inventory](data_sources.md)

### Verification

Loaded all 42 daily files for 2023-03-06 through 2023-03-12 in DuckDB 1.5.6 with
DuckLake. The first day was committed separately, and the week run resumed with
the 36 remaining files. Verified that the persisted counts and published totals
matched every load record. A subsequent run reported 42 already loaded and zero
pending files.

| MITMA facts | Files | Bronze rows | Silver rows |
|---|---:|---:|---:|
| Trips | 21 | 256,082,044 | 115,561,162 |
| Overnight stays | 21 | 6,432,437 | 6,432,437 |

Silver contains 19 autonomous communities and cities, 52 provinces, 8,850 zones,
229 holiday records and 8,348 zone metric rows. All three zoning levels sum to
47,972,964 people. Municipality and GAU each sum to 3,205,679 published DIRCE
businesses. District-level business metrics remain null as designed.

Controlled fixtures verified rollback when the Silver write fails, retry after a
corrected input, missing-file reporting and separate partitions for the same day
number in different months. The local catalog contains the sample week. The full
2023 daily dataset remains to be loaded when needed.

## Sprint 3 · Airflow, Gold and maps

Complete for the two principal business questions on 6–12 March 2023.
`mobility_sprint3` runs download, Bronze/Silver load, validated Gold build,
and publication. The offline HTML report and four PNG figures are in
`data/reports/sprint3/`. [Runbook](runbook.md) · [Analysis guide](sprint3.md)

### Verification

Ran `airflow dags test mobility_sprint3 2023-03-12` twice in Ubuntu WSL2 with
Airflow 3.2.1. Both runs finished with all four tasks successful. The first
reused all 42 Bronze/Silver inputs, built Gold, and passed eight Gold checks.
The second reused the validated Gold snapshot and regenerated all figures.
The DAG took about 2 minutes 45 seconds on the first run and 12 seconds on the
repeat, excluding environment setup. The report embeds all four figures.

| Result | Sample |
|---|---:|
| OD-hour means across three levels and both pattern bases | 39,131,720 |
| Daily assignments | 21 |
| Eligible directed municipal gravity pairs | 6,597,192 |
| Eligible pairs with a published flow | 734,366 (11.1%) |
| Municipality origins with a comparable ratio | 2,563 |

At municipality level, mean daily trips were 139.4 million on weekdays and
115.3 million at the weekend. The weekday profile peaked at 14:00 and the
weekend profile at 13:00. K-means recovered that same five/two split at all
three levels. There were no holidays in the sample.

The fitted gravity coefficient was approximately 0.0119085. Of the 2,563
ranked origins, 194 had fewer observed trips than estimated for the pairs with
a published flow. Pair coverage is included alongside each ratio. [Analysis guide](sprint3.md)

### Closure review · 24 November 2026

- Reran the DAG with Airflow 3.2.1 on Ubuntu WSL2. All four tasks succeeded
  using the cached inputs and the existing lakehouse. Gold passed all ten
  checks and the offline report regenerated with four embedded figures.
- Read the stored Bronze and Silver facts and reconciled row counts and
  published totals to all 42 mobility load records.
- Loaded the 2023 references and the six 6 March daily partitions into an empty
  test catalog. A retry for 6 March skipped all six loads.
- Rebuilt Gold from the complete week's Silver data in a separate catalog.
  All ten checks passed and the report published from the rebuilt snapshot.
- Checked that required HTTP errors fail the download and that invalid daily
  totals, duplicate gravity pairs, missing calibration values and invalid
  completion records are rejected.

The Sprint 3 results cover the original sample week. They demonstrate the ELT
and the two Gold analyses. The reference-year mobility load, the original
overnight analysis and the summary article are still pending for the full
project.

## Silver at district level · 26 November 2026

Silver now stores trips, overnight stays and INE metrics only per MITMA
district, and `silver_dim_zone` links each district to its municipality, GAU,
province and community. The municipal and GAU daily files are no longer
downloaded or loaded. [ADR 005](decisions/005-district-grain-silver.md)

### Verification

For 2023-03-06, the district trips and overnight files added up through the
relation file matched the municipal and GAU files with 0 different keys
(4,683,041 municipal and 2,724,094 GAU trip keys). Then, with DuckDB 1.5.6 and
DuckLake in a new catalog:

- `python scripts/run_sprint1.py`: all eight checks passed.
- `python scripts/run_sprint2.py`: all 12 Bronze and 17 Silver reference checks
  passed, and the 14 daily files of the sample week were committed.
- `python scripts/build_gold.py`: all ten Gold checks passed, with every level
  keeping the published daily total.
- `python scripts/render_sprint3.py`: the report and four figures were
  generated.

| Result | Rows |
|---|---:|
| Sprint 1 `silver_fact_trips` | 62,894,690 |
| Sprint 1 `gold_typical_day_patterns` (municipalities from districts) | 5,571,796 |
| Bronze trips / Silver trips (7 files) | 128,236,896 / 62,894,690 |
| Bronze / Silver overnight stays (7 files) | 2,744,005 / 2,744,005 |
| Districts / municipalities / GAU in Silver | 3,910 / 2,736 / 2,204 |
| District metric rows | 3,742 |
| Gold OD-hour means across three levels and both pattern bases | 39,131,720 |
| Eligible / published municipal gravity pairs | 6,597,192 / 734,366 |

The Sprint 1 typical-day table, the Gold OD means and the gravity pairs have the
same row counts as with the three files, and the gravity coefficient is still
about 0.0119085. Population is 47,972,964 and DIRCE businesses 3,205,679. The
sample uses 1.2 GB of daily archives and 2.4 GB of Parquet, from 2.72 GB and
5.61 GB. The Airflow DAG was not rerun after this change.

## Medians for skewed measures · 26 November 2026

Typical-day OD rows now count days without a published flow as zero and store
the mean, median and quartiles over all days of the pattern. District metrics
add the INE median income per consumption unit. [ADR 006](decisions/006-medians-for-skewed-measures.md)

### Verification

Rebuilt a new catalog with DuckDB 1.5.6: Sprint 1 passed all eight checks,
Sprint 2 all 12 Bronze and 17 Silver checks, and Gold all eleven checks,
including the new quartile check. The report was regenerated. Row counts are
unchanged (39,131,720 Gold OD rows). The Airflow DAG was not rerun.

| Weekday OD-hour rows, calendar basis | Districts | Municipalities | GAU |
|---|---:|---:|---:|
| Missing on at least one weekday | 77.4% | 77.2% | 75.8% |
| Median of zero (seen on fewer than half the weekdays) | 60.7% | 61.3% | 60.2% |

3,739 of the 3,742 districts have a median income; district medians range from
8,750 to 42,350 euros per consumption unit. The sample now uses 2.8 GB of
Parquet, from 2.4 GB.

## Activity dimension · 26 November 2026

Superseded on 2 December 2026 by the `trip_activity` `ENUM` (ADR 008, below).

`silver_dim_activity` holds the four MITMA trip activities, and both activity
columns of `silver_fact_trips` are foreign keys to it. A daily trips file with
any other activity is rejected. It replaces an `ENUM`, which DuckLake does not
support. [ADR 007](decisions/007-activity-dimension.md)

### Verification

Loaded the 2023 references and 2023-03-06 into a new catalog with DuckDB 1.5.6:
all 12 Bronze and 18 Silver reference checks passed, and the day's trips gave
the same 8,901,953 Silver rows as before, with no activity outside the
dimension. A staged file with an unknown activity was counted as invalid.
Catalogs loaded before this change have an empty `silver_dim_activity` and must
be rebuilt before loading new days.

## Simplified notebooks · 26 November 2026

Notebooks `01`–`08` redo Sprints 1–2 in the simplest form: raw-file
exploration, Bronze/Silver/Gold creation, ingestion, both transformations and
the BQ1/BQ2 answers, with their own DuckLake catalog. Added the Silver→Gold
lineage diagram and redrew the Gold schema in the Silver style. [Runbook](runbook.md#notebooks)

### Verification

Ran all eight in order with DuckDB 2.0.0 on the sample week. Bronze holds
128,236,896 trip rows and Silver 62,370,864. Silver leaves out 0.17–0.30% of
the daily trips (foreign zones and `externo`) and 659,234 people (1.4%) in
census sections missing from the MITMA mapping. Gold keeps the Silver trip
total. k-means separates the five weekdays from the weekend, and the gravity
model fits k ≈ 0.00174 on 734,366 municipality pairs.

## Professor review: ENUMs, NOT NULL and Spain-only Gold · 2 December 2026

Applied three corrections from the design review.

- `silver.sql` and `gold.sql` are now logical contracts with `ENUM` types
  (`trip_activity`, `zone_level`, `pattern_basis`, `day_type`), keys and
  `NOT NULL`. `trip_activity` replaces `silver_dim_activity`. [ADR 008](decisions/008-logical-enums-physical-types.md)
- The DuckLake tables are created from those contracts and now enforce
  `NOT NULL`. Before, copying the schema with `AS FROM … LIMIT 0` dropped it.
- Gold leaves out trips with a foreign zone or `externo` at either end, and its
  checks reconcile to the domestic Silver total. [ADR 009](decisions/009-gold-spain-only.md)

### Verification

With DuckDB 1.5.6 and a new catalog:

- `python scripts/run_sprint1.py`: all eight checks passed.
- `python scripts/run_sprint2.py`: all 12 Bronze and 17 Silver reference
  checks passed, and the 14 daily files of the sample week were committed.
- `python scripts/build_gold.py`: all 12 Gold checks passed, including the new
  ENUM-domain check. A second run reused the validated snapshot.
- `python scripts/render_sprint3.py`: the report and four figures were generated.

Negative tests: inserting a null `trips` into `silver_fact_trips` was rejected,
and a staged trips file with an unknown activity was counted as invalid.

| Result | Rows |
|---|---:|
| Sprint 1 `gold_typical_day_patterns` (municipalities, domestic) | 5,316,911 |
| Gold OD-hour rows across three levels and both pattern bases | 37,594,560 |
| Eligible / published municipal gravity pairs | 6,597,192 / 734,366 |

Gold OD rows fell from 39,131,720 because pairs with a foreign end are gone.
Gold daily totals are 99.70–99.83% of the published MITMA totals. The gravity
model is unchanged (k ≈ 0.0119085), since it already excluded foreign zones.
Catalogs created before this change must be rebuilt. The Airflow DAG was not rerun.

## Professor review: BQ1 and BQ2 rework, January–April load · 2 December 2026

- **Load.** January–April 2023 is in the catalog: 120 days of trips and
  overnight stays. MITMA repeats some source keys with an `externo` end (e.g.
  1 January); the Bronze duplicate check now ignores keys with a foreign end,
  and Silver sums them.
- **BQ1.** A `day_of_week` pattern basis (holidays apart), an OD matrix per
  time band (`gold_time_band_patterns`) and day-of-week labels per day.
  [ADR 010](decisions/010-typical-day-definition.md)
- **BQ2.** A log-linear gravity model with origin population and income per
  person, destination businesses and distance. `k` is set at the 75th
  percentile of the residuals (a well-connected pair). Origins are ranked by
  their median pair ratio. The report adds the Cantabrian test case.
  [ADR 011](decisions/011-log-linear-gravity-model.md)
- **Scale.** `build_gold.py` and `render_sprint3.py` take a date window. Gold
  aggregates each hash bucket of origins from Silver, and clustering accepts the
  23-hour spring daylight-saving day (no 02:00 on 26 March).

### Verification

With DuckDB 1.5.6:

- `run_sprint2.py 2023-01-01 2023-04-30`: all 240 daily files committed
  (2,199,032,232 Bronze and 1,073,002,317 Silver trip rows; 50,792,472
  overnight rows).
- `build_gold.py` for the sample week and for 1–31 March: all 14 Gold checks
  passed for both windows. The bucketed build gave the same sample-week
  results as a single pass. March took 19 minutes.
- `run_sprint1.py`: all eight checks passed. The report was rendered for both
  windows (`data/reports/sprint3/`, `data/reports/2023-03/`).

| March 2023, municipalities | Result |
|---|---|
| Weekday / weekend days | 23 / 8 (no national holiday) |
| Mean daily trips, Monday → Friday | 136.3 → 143.5 million |
| Mean daily trips, Saturday / Sunday | 121.4 / 106.4 million |
| K-means clusters | Monday–Friday vs Saturday–Sunday |
| Gravity fit (α population, δ income, β businesses, γ distance) | 0.555, 0.085, 0.527, 1.682 |
| R² / published pairs in the fit | 0.651 / 1,390,374 |
| Origins with a median pair ratio below 1 | 2,461 of 2,563 |

Cantabrian test (Bilbao, March): the ratios fall from Vitoria-Gasteiz (14.1)
and Santander (5.8) through Pamplona (5.6) to Gijón (4.2) and Oviedo (3.9).
All five links are above the well-connected reference, so the coast does not
appear as a gap at this scale. The sample week gives a negative income
elasticity (−0.144), March a positive one (0.085). The income effect is weak
and should not be over-read.

Not done: the Gold build for all four months (too slow for this session), the
Airflow DAG rerun, and the BQ1/BQ2 changes in notebooks `01`–`08`, which keep
their simplified version.

## One script per step, separate Bronze and Silver commits, three-level report · 3 December 2026

- **Code.** The pipeline is now one Python script per DAG task, with the SQL
  inside: `download_data.py`, `create_tables.py`, `load_bronze.py`,
  `bronze_to_silver.py`, `silver_to_gold.py`, `gravity_model.py`,
  `render_report.py`, plus `common.py`. `sql/`, `scripts/lakehouse/`,
  `scripts/reporting/`, the Sprint 1 runner and `gold_runs` were removed.
  [ADR 012](decisions/012-python-step-scripts.md) · [Code map](code-map.md)
- **Transactions.** Bronze and Silver commit separately; `mobility_loads` and
  `reference_load` have a `layer` column. The local catalog's load records were
  migrated (240 files per layer) and its Gold tables recreated.
- **Three levels.** The gravity model is fitted for districts, municipalities
  and GAU; district businesses are the municipality's count split by
  population. The report shows BQ1 and BQ2 for the three levels.
  [ADR 013](decisions/013-gravity-three-levels.md)
- **BQ3 prototype.** `gold_overnight_presence` is built by `silver_to_gold.py`
  for each window.

### Verification

With DuckDB 1.5.6, on a new catalog for the sample week and on the main catalog:

- New catalog, sample week: all Bronze (12 reference, 3 per file), Silver
  (14 reference, 3–5 per file), Gold typical-day (5) and gravity (5) checks
  passed. Silver totals equal the Bronze totals of every file. A rerun skipped
  every loaded file. A day with an unknown activity, an unknown zone and a
  wrong total failed its checks.
- The BQ1 tables and the municipal gravity model are identical to the previous
  build for the sample week (row counts and sums of every Gold table).
- Main catalog: the sample week and March 2023 were rebuilt and reported
  (`data/reports/2023-03-06_2023-03-12/`, `data/reports/2023-03-01_2023-03-31/`).

| Sample week | Districts | Municipalities | GAU |
|---|---:|---:|---:|
| Share of weekday trips inside the origin zone | 26.3% | 58.4% | 79.1% |
| Gravity α population / β businesses / γ distance | 0.45 / 0.42 / 1.39 | 0.49 / 0.46 / 1.51 | 0.51 / 0.49 / 1.63 |
| R² / published of eligible pairs | 0.62 / 1.45 M of 14.0 M | 0.61 / 0.73 M of 6.6 M | 0.59 / 0.40 M of 4.1 M |
| Origins with a median pair ratio below 1 | 3,559 of 3,734 | 2,454 of 2,562 | 1,958 of 2,031 |

The Airflow DAG was updated to the seven steps but not run: Airflow is not
installed in this environment.

## BQ3 floating population · 9 December 2026

- **Questions.** Main: which zones have many more or fewer people sleeping
  there than residents, and when. Secondary: origins of the visitors, weekday
  vs weekend, emptying zones, day vs night, size and income. The link with
  BQ2 is left for later. [BQ3 analysis](floating-population.md)
- **Gold.** New step `floating_population.py` with four tables at the three
  levels (`gold_floating_population`, `gold_floating_patterns`,
  `gold_floating_origins`, `gold_daytime_presence`). It replaces
  `gold_overnight_presence`, which `silver_to_gold.py` no longer builds.
  The day-type macros and `zone_levels` moved to `common.gold_rules()`.
  [ADR 014](decisions/014-floating-population.md)
- **Report.** New step `render_floating_report.py`: Plotly charts and four
  Kepler.gl maps (ratio polygons, night-by-night playback, origin arcs, day vs
  night). The DAG runs nine steps.

### Verification

With DuckDB 1.5.6 on the main catalog (January–April 2023 in Silver):

- `floating_population.py` passed its six checks for the sample week (26 s)
  and for 1 January–30 April 2023 (8 min 18 s). They cover residents and people
  sleeping in Spain kept per night and level, the row identities, pattern and
  origin totals, people kept every hour, and `ENUM` domains.
- The January–April report was generated and checked in a headless browser,
  including the Kepler.gl maps.
- `silver_to_gold.py` was rerun for the sample week after the move to
  `common.gold_rules()`: its four checks passed.

| January–April 2023 | Districts | Municipalities | GAU |
|---|---:|---:|---:|
| Mean share of residents sleeping outside their zone | 6.6% | 6.3% | 5.3% |

The Airflow DAG was updated to nine steps but not run: Airflow is not
installed in this environment.

## BQ3 for the whole of 2023, own report and zone analysis · 21 December 2026

- **Gold.** BQ3 at five levels (adds provinces and communities), with
  patterns and flows per meteorological season, year and whole window.
  `gold_floating_flows` (visitors by province of residence, residents away by
  province where they slept) replaces `gold_floating_origins`. Districts
  missing MITMA's at-home row are left out of the ratio instead of showing a
  false 0. `floating_population.py` takes `--allow-missing-days`.
  [ADR 015](decisions/015-floating-population-seasons-flows.md)
- **Report.** One offline page with its own SVG charts and canvas maps, dark
  theme, no Plotly or Kepler.gl: GAU map per season and night type,
  night-by-night and hour-by-hour animations, flows, emptying map, and an
  analysis of any GAU-level zone against Spain, its neighbours and its
  districts. [BQ3 analysis](floating-population.md)
- **Data.** 2023 loaded to Bronze and Silver: 358 days. MITMA did not publish
  26, 27, 30, 31 October and 1–3 November. `download_data.py` no longer
  rejects every complete file (it read the response size after the download).

### Verification

- `floating_population.py` passed its eight checks for the sample week,
  January–April and 1 January–31 December 2023 (31 min, 5.5 GB peak memory,
  22 GB peak spill). Each check was also made to fail on purpose (ratio rows
  left out, lost inbound and outbound flows, a lost pattern night, a season
  outside its domain) and caught it.
- Bronze and Silver loads of May–December passed every per-day check.
- The sample-week, January–April and 2023 reports were opened in headless
  Chromium: every tab and select switched (2,173 controls in 2023) with no
  script error, animation speeds measured, tooltips and zone selection by
  map, list and typed name checked.

| 2023 | Value |
|---|---:|
| Mean share of residents sleeping outside their GAU | 7.0% |
| Busiest night (13 August) | 19.4% |
| GAU-level zones compared in the zone analysis (1,000+ residents) | 2,033 |

## Next · Sprint 4

- Move the validated DAG tasks to AWS Batch and review the resulting cloud run.
- Address feedback on the Gold analyses, and relate BQ3 to the BQ2 gaps.
- Answer any query polygon (not only GAU-level zones) from the district tables.
