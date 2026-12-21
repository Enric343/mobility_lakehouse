# Mobility Lakehouse

A 3-tier data lakehouse (Bronze → Silver → Gold) for mobility analysis in Spain,
built on **DuckLake** for ACID storage and versioning and **DuckDB** for SQL
analytics. It integrates MITMA mobility, INE demographics and economics, and BOE
holidays. Airflow loads **6–12 March 2023** and publishes Gold analyses of the
typical mobility day, gravity-model infrastructure gaps and the floating
population (who sleeps where). Bronze and Silver
also accept incremental loads for other date ranges.

## Documentation

This README is the index. Follow the goal that matches what you need.

| If you want to… | Start here |
|---|---|
| Understand the architecture, the schema and the design decisions | [Lakehouse map](docs/lakehouse.md) |
| Understand how the code is organized (one script per step) | [Code map](docs/code-map.md) |
| See how raw data becomes Silver and what is cleaned | [Bronze to Silver](docs/bronze-to-silver.md) |
| Look up one table: columns, source, grain, query | [Table catalog](docs/tables/README.md) |
| Know where each dataset comes from | [Source inventory](docs/data_sources.md) |
| Run the pipeline or query the lakehouse | [Runbook](docs/runbook.md) |
| Interpret the Gold results and maps | [Sprint 3 analysis](docs/sprint3.md) (BQ1, BQ2) · [Floating population](docs/floating-population.md) (BQ3) |

Secondary references: [Diagrams](docs/diagrams/README.md) ·
[Design decisions / ADRs](docs/decisions/) · [Project progress](docs/progress.md)

## Layout

| Path | Contents |
|---|---|
| `scripts/` | One Python script per pipeline step, with its SQL and checks inside, and `common.py` |
| `dags/` | Airflow DAG, which runs the steps in order |
| `notebooks/` | Exploration, and `01`–`08`: a simplified notebook version of Sprints 1–2 ([Runbook](docs/runbook.md#notebooks)) |
| `docs/` | All documentation (this index points into it) |
| `data/` | Local DuckLake catalog, Parquet warehouse and reports (git-ignored) |

The generated reports are at `data/reports/2023-03-06_2023-03-12/index.html` (BQ1, BQ2) and
`data/reports/2023-03-06_2023-03-12/floating_population/index.html` (BQ3) after the sample run.
The BQ3 report for the whole of 2023 is built as the [Runbook](docs/runbook.md) shows, at
`data/reports/2023-01-01_2023-12-31/floating_population/index.html`.

For what each step does, and how a run flows through the code, see the
[Code map](docs/code-map.md).
