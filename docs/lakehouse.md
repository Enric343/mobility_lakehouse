# Lakehouse map

This is the architecture overview for the Spanish mobility lakehouse. Follow
one file through the layers, then use the [table catalog](tables/README.md) to
look up any dataset. Gold is built for an analysis window: the sample week
(6–12 March 2023) by default; the local catalog also has March 2023.

## Where the data lives

![Storage architecture showing DuckDB reading original files and attaching DuckLake, which keeps catalog metadata and Parquet data separately.](diagrams/flows/lakehouse-storage.svg)

| Location | What it contains |
|---|---|
| `data/raw/` | Original MITMA, INE and BOE downloads used to reproduce Bronze. |
| `data/lakehouse/catalog.ducklake` | DuckLake metadata in a DuckDB file. It records table definitions, snapshots, and which Parquet files belong to each committed snapshot. |
| `data/lakehouse/warehouse/` | Parquet files for the persisted Bronze, Silver, Gold and load tracking tables. |
| `data/reports/<start>_<end>/` | The HTML report, with charts and maps, produced by querying Gold. |

DuckDB executes SQL. Once it attaches the catalog as `lake`, a name such as
`lake.main.silver_fact_trips` resolves to the committed files registered for
that table. Airflow runs one Python script per step; each script runs its SQL,
its checks and its commit. [Code map](code-map.md)

Partitioning follows the filters used in the pipeline. The Bronze mobility
tables split by source date. Silver trips split by calendar year, month and
day. Silver overnight stays split by date. Gold OD matrices (hourly and per time
band) split by reporting window, level and pattern basis.
The gravity pair table and the nightly, flow and hourly BQ3 tables split by reporting window and level. [Partition definitions](../scripts/create_tables.py)

The local catalog holds January–April 2023: 22 GB of daily source archives and
37 GB of Parquet, including reference data and the Gold windows for the sample
week and March 2023, and the BQ3 window for January–April 2023. Only the district files are loaded: the municipal and GAU
files are sums of districts. Bronze and Silver load by dataset and day, each
in its own transaction, so a longer load can resume after a failed file. [ADR 005](decisions/005-district-grain-silver.md)
Gold processes origins in hash buckets, so its memory does not grow with the
window; its OD tables store each window and pattern basis.

## Schema overview

Each source lands in one Bronze table, is cleaned and typed into Silver, and is
aggregated into Gold. For a visual map of every table grouped by layer, open the
[all-tables overview (draw.io)](diagrams/schemas/tables_overview.drawio). [Source inventory](data_sources.md) · [Bronze to Silver rules](bronze-to-silver.md) · [Editable diagrams](diagrams/README.md)

```mermaid
flowchart LR
    R1([MITMA trips]) --> B1[bronze_mitma_od_daily] --> F1[silver_fact_trips]
    R2([MITMA overnight]) --> B2[bronze_mitma_overnight_daily] --> F2[silver_fact_overnight]
    R5([BOE holidays]) --> B5[bronze_boe_holidays] --> D3[silver_holidays]
    R7([INE provinces]) --> B7[bronze_ine_provinces] --> D6[silver_dim_ccaa]
    B7 --> D5[silver_dim_province]
    D6 --> D3
    D5 --> D1[silver_dim_zone]
    D6 --> D1
    R3([MITMA zoning]) --> B3[bronze_mitma_zone_*] --> D1
    B3 --> D7[silver_dim_municipality] --> D1
    B3 --> D8[silver_dim_gau] --> D1
    B3 --> F3[silver_zone_metrics]
    R4([INE ADRH + DIRCE]) --> B4[bronze_ine_adrh / dirce] --> F3
    B4 --> D7
    F1 --> G1[gold_typical_day_patterns]
    D1 -.-> G1
    D3 -.-> G1
    F1 --> G2[gold_infrastructure_gaps]
    D1 --> G2
    D7 --> G2
    F3 --> G2
    F2 --> G3[gold_floating_population]
    D3 -.-> G3
    G3 --> G4[gold_floating_patterns]
    F2 --> G5[gold_floating_flows]
    F1 --> G6[gold_daytime_presence]
    G3 --> G6
```

Silver is a star schema at MITMA district level. Facts and metrics point to
`silver_dim_zone`, which has one row per district and points directly to its
municipality, GAU, province and community. The other dimensions don't point to
each other. A municipal or GAU result is a `GROUP BY` of districts. DuckLake does not enforce keys, so the PK/FK below are design keys checked with
validation queries. Per-column detail lives in each [table card](tables/README.md).

```mermaid
erDiagram
    silver_dim_ccaa {
        string ccaa_code PK
        string ccaa
    }
    silver_dim_province {
        string province_code PK
        string province_name
    }
    silver_dim_municipality {
        string municipality_id PK
        string municipality_name
        boolean is_foreign
        geometry centroid
        int businesses_total
    }
    silver_dim_gau {
        string gau_id PK
        string gau_name
        boolean is_foreign
        geometry centroid
    }
    silver_dim_zone {
        string zone_id PK
        string zone_name
        string municipality_id FK
        string gau_id FK
        string province_code FK
        string ccaa_code FK
        boolean is_foreign
        geometry geom
        geometry centroid
    }
    silver_holidays {
        date date PK
        string ccaa_code "PK, FK"
        string holiday_name
    }
    silver_fact_trips {
        timestamp trip_datetime PK
        string origin_zone_id "PK, FK"
        string destination_zone_id "PK, FK"
        trip_activity origin_activity PK
        trip_activity destination_activity PK
        double trips
    }
    silver_fact_overnight {
        date date PK
        string residence_district_id "PK, FK"
        string overnight_zone_id "PK, FK"
        double people
    }
    silver_zone_metrics {
        string zone_id "PK, FK"
        double population
        double mean_income_per_person
        double median_income_per_consumption_unit
        double gini
    }

    silver_dim_municipality ||--o{ silver_dim_zone : "municipality_id"
    silver_dim_gau ||--o{ silver_dim_zone : "gau_id"
    silver_dim_province |o--o{ silver_dim_zone : "province_code"
    silver_dim_ccaa |o--o{ silver_dim_zone : "ccaa_code"
    silver_dim_ccaa ||--o{ silver_holidays : "ccaa_code"
    silver_dim_zone ||--o{ silver_fact_trips : "origin / destination"
    silver_dim_zone ||--o{ silver_fact_overnight : "residence / overnight"
    silver_dim_zone ||--o| silver_zone_metrics : "zone_id"
```

The `silver_zone_metrics` and `silver_dim_municipality` boxes show only some
columns; their cards list the full income, demographic and business sets.
`trip_activity` is an `ENUM` of the four MITMA activities (`casa`,
`trabajo_estudio`, `frecuente`, `no_frecuente`).

## Follow a daily trips file

![Trip lineage from the MITMA daily CSV, through Bronze row preservation and Silver aggregation, to Gold hourly OD summaries.](diagrams/flows/trip-lineage.svg)

1. **Bronze records the source.** The district trips file for 6 March 2023
   contributed 18,267,798 rows to `bronze_mitma_od_daily`. The loader attaches
   the source path and ingestion time. [Bronze trips](tables/bronze_mitma_od_daily.md)
2. **Silver gives trips a consistent grain.** `bronze_to_silver.py` turns the date
   and hour into a timestamp and sums across traveller profiles within each
   origin, destination and activity pair. The same file produced 8,901,953
   Silver rows. Both layers represent about 135,595,000 published trips for
   that batch. [Silver trips](tables/silver_fact_trips.md) · [Bronze to Silver rules](bronze-to-silver.md#daily-mitma-facts)
3. **Gold answers a question over a window.** For the typical day, `silver_to_gold.py`
   groups Spanish districts into the requested level (district, municipality or
   GAU), rolls up activity combinations and summarises the daily OD-hour and
   OD-band totals by calendar type, day of the week or cluster with the mean,
   median and quartiles. Days without a published flow count as zero;
   `observed_days` and `pattern_days` show how many days had a flow out of how
   many. `gravity_model.py` fits, at each level, a log-linear model of mean daily
   trips on population, income, business counts and centroid distances. [Typical-day table](tables/gold_typical_day_patterns.md) · [Gravity table](tables/gold_infrastructure_gaps.md)

Silver zone IDs are always districts. To work at another level, join the
fact to `silver_dim_zone` and group by `municipality_id`, `gau_id`,
`province_code` or `ccaa_code`. In Gold, results are per level and the pair
(`zone_level`, zone id) identifies a zone. [Silver fact relationships](bronze-to-silver.md#daily-mitma-facts)

## What becomes visible after a load

| Load | What commits together | How a retry finds existing work |
|---|---|---|
| Bronze reference files | The seven Bronze reference tables. | `reference_load` row with layer `bronze`. |
| Silver reference tables | The seven Silver reference tables: five dimensions, holidays and district metrics. | `reference_load` row with layer `silver`. |
| Bronze daily file | The rows of one daily file. | `mobility_loads` row (`bronze`, dataset, date) with rows and total. |
| Silver daily facts | The Silver facts of one Bronze day, with the same total. | `mobility_loads` row (`silver`, dataset, date). |
| Gold typical day | The five BQ1 tables for the window. | None: the step replaces the window's rows each run. |
| Gold gravity model | The three BQ2 tables for the window, all levels. | None: the step replaces the window's rows each run. |
| Gold floating population | The four BQ3 tables for the window, all levels. | None: the step replaces the window's rows each run. |

The two reports read Gold read-only and publish HTML with their figures and maps.
Reusable code paths are linked from the [transformation guide](bronze-to-silver.md)
and the [Gold analysis guide](sprint3.md).

## Design decisions

The choices that shape the model. Larger ones have an [ADR](decisions/).

1. **Silver only at district level.** MITMA's municipal and GAU files are exact sums of the district file, so only districts are loaded and `silver_dim_zone` links each district to its municipality, GAU, province and community. [ADR 005](decisions/005-district-grain-silver.md)
2. **Column names in English and real types from Silver on.** Bronze keeps the source names and values as text (e.g. MITMA `fecha` as `20230306`); Silver uses `snake_case` and proper types (e.g. `trip_datetime` of type `TIMESTAMP`).
3. **Star schema in Silver**: facts keyed by district, joined to small dimensions that don't point to each other. No date dimension, because every calendar attribute derives from the date and `silver_holidays`.
4. **Foreign zones** (French and Portuguese NUTS-3, `externo`) are kept in Silver flagged with `is_foreign`. Gold leaves out every trip with a foreign end. [ADR 009](decisions/009-gold-spain-only.md)
5. **Reference year 2023**: INE tables are filtered to `Periodo = 2023` entering Silver. Bronze keeps all years, so others can be added later.
6. **INE reaches MITMA through census sections**, not municipality codes: a direct code join loses about 11% of the population, and sections map to MITMA districts. [Mapping rules](bronze-to-silver.md#population-income-and-businesses-by-zone)
7. **BQ2 at the three levels**, with one fit per level. Business counts (`E`) are only published per municipality and stored in `silver_dim_municipality`: a GAU sums its municipalities and a district gets its municipality's count split by population. [ADR 013](decisions/013-gravity-three-levels.md)
8. **Distances are computed in Gold**: BQ2 uses great-circle distances between centroids and excludes same-zone pairs.
9. **Logical model, physical tables**: the Silver and Gold DDL in [`create_tables.py`](../scripts/create_tables.py) declares `ENUM` types, keys and `NOT NULL`. The DuckLake tables are created from them: `ENUM` columns become `VARCHAR` and `NOT NULL` is enforced. DuckLake does not enforce keys or domains, so duplicate, orphan and domain checks run before each commit. [ADR 008](decisions/008-logical-enums-physical-types.md)
10. **Daily files committed per layer, dataset and date** with a load record, Bronze and Silver in separate transactions, so retries skip completed work. [ADR 002](decisions/002-local-ducklake-batches.md) · [ADR 012](decisions/012-python-step-scripts.md)
11. **Categorical and code columns are stored as `VARCHAR`**: DuckLake rejects `ENUM` and ignores `VARCHAR(n)` length, Parquet already dictionary-encodes low-cardinality strings, and codes keep leading zeros. [ADR 004](decisions/004-silver-column-types.md)
12. **Medians next to means for skewed measures**: typical-day OD rows store the median and quartiles over all days of the pattern, counting days without a flow as zero, and district metrics add the INE median income per consumption unit. [ADR 006](decisions/006-medians-for-skewed-measures.md)
13. **Typical day by calendar type, day of week and cluster, per hour and per time band**: holidays are their own pattern, and the bands follow the weekday profile, including the Spanish lunch peak. [ADR 010](decisions/010-typical-day-definition.md)
14. **Log-linear gravity model calibrated on well-connected pairs**: elasticities fitted in logarithms on published pairs, with `k` at the 75th percentile of the residuals; unpublished pairs stay out of the fit. [ADR 011](decisions/011-log-linear-gravity-model.md)
15. **Floating population against MITMA residents**: BQ3 divides the people sleeping in a zone by its MITMA residents that night, dates a night by the morning after, and estimates daytime presence from the night's people and the domestic trips. MITMA counts residents of Spain only. [ADR 014](decisions/014-floating-population.md)
16. **BQ3 by meteorological season, at five levels**: the nightly BQ3 tables add provinces and communities, patterns and flows are kept per season, year and the whole window, and flows go both ways (visitors in, residents out). Districts whose residents-at-home row MITMA did not publish that night are left out of the ratio, so they show no data instead of a false 0. [ADR 015](decisions/015-floating-population-seasons-flows.md)

## Inspect the lakehouse

Attach the catalog read-only as shown in the [runbook](runbook.md#query-the-local-lakehouse).
This query shows which original file produced the sample partition and its rows
and total trips in Bronze and in Silver.

```sql
SELECT layer, source_file, row_count, total
FROM lake.main.mobility_loads
WHERE dataset = 'viajes'
  AND observation_date = DATE '2023-03-06';
```

To see how table rows map to files, inspect DuckLake's file metadata for a
partitioned fact.

```sql
SELECT data_file
FROM ducklake_list_files('lake', 'silver_fact_trips')
LIMIT 5;
```

[Table catalog](tables/README.md) · [Bronze to Silver guide](bronze-to-silver.md) · [Diagram sources](diagrams/README.md) · [Verification results](progress.md)
