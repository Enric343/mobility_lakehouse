# Local runbook

Run commands from the repository root. For storage, lineage and where each table
is built, see the [lakehouse map](lakehouse.md) and the [Bronze to Silver guide](bronze-to-silver.md).

## Run Sprint 3

Use Linux or Ubuntu in WSL2 with Python 3.12 and `venv` for Airflow. On Ubuntu,
install the matching `python3.12-venv` package if `venv` cannot bootstrap pip.
Run these commands from the repository root inside that environment.

```bash
python3 -m venv .venv/airflow
source .venv/airflow/bin/activate
python -m pip install apache-airflow==3.2.1 \
  --constraint https://raw.githubusercontent.com/apache/airflow/constraints-3.2.1/constraints-3.12.txt
python -m pip install -r requirements.txt
export AIRFLOW_HOME="$HOME/.local/share/mobility-airflow"
export AIRFLOW__CORE__DAGS_FOLDER="$PWD/dags"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
airflow db migrate
airflow dags test mobility_sprint3 2023-03-12
```

The DAG runs the nine steps of `scripts/` in order for the sample week
(6–12 March 2023): download, create tables, load Bronze, Bronze to Silver,
Silver to Gold, gravity model, floating population, report and floating
population report. The Airflow argument is the logical
run date. The DAG is manual and allows one active run for the local catalog.
Load records let repeated runs skip loaded files; the three Gold steps rebuild
their window each time. The Airflow database and logs stay under
`AIRFLOW_HOME`. [Airflow installation and Windows support](https://airflow.apache.org/docs/apache-airflow/3.2.1/installation/prerequisites.html)

## Run the steps without Airflow

From the repository root, in a Python environment on Windows or Linux:

```shell
python -m pip install -r requirements.txt
python scripts/download_data.py
python scripts/create_tables.py
python scripts/load_bronze.py
python scripts/bronze_to_silver.py
python scripts/silver_to_gold.py
python scripts/gravity_model.py
python scripts/floating_population.py
python scripts/render_report.py
python scripts/render_floating_report.py
```

Every step except `create_tables.py` takes an inclusive window, the sample week
by default; a single date is a one-day window. Steps 3–9 also take
`--lake-dir` (default `data/lakehouse/`) to use another catalog. For example,
for March 2023:

```shell
python scripts/download_data.py 2023-03-01 2023-03-31
python scripts/load_bronze.py 2023-03-01 2023-03-31
python scripts/bronze_to_silver.py 2023-03-01 2023-03-31
python scripts/silver_to_gold.py 2023-03-01 2023-03-31
python scripts/gravity_model.py 2023-03-01 2023-03-31
python scripts/floating_population.py 2023-03-01 2023-03-31
python scripts/render_report.py 2023-03-01 2023-03-31
python scripts/render_floating_report.py 2023-03-01 2023-03-31
```

The BQ3 steps only need trips and overnight stays in Silver, not the BQ1 and
BQ2 Gold tables, so they can run alone on a longer window. The published BQ3
report covers the whole of 2023. MITMA did not publish some days, so the
year needs `--allow-missing-days` from download to the BQ3 Gold step:

```shell
python scripts/download_data.py 2023-01-01 2023-12-31 --allow-missing-days
python scripts/load_bronze.py 2023-01-01 2023-12-31 --allow-missing-days
python scripts/bronze_to_silver.py 2023-01-01 2023-12-31 --allow-missing-days
python scripts/floating_population.py 2023-01-01 2023-12-31 --allow-missing-days
python scripts/render_floating_report.py 2023-01-01 2023-12-31
```

- Downloads are cached in `data/raw/`; only district daily files are downloaded,
  zone names and geometries for the three levels.
- For ranges with days MITMA did not publish, pass `--allow-missing-days` to
  the download, Bronze and Silver steps, and to `floating_population.py`,
  which leaves those nights out. The BQ1 and BQ2 Gold steps need every day of
  their window.
- The report is written to `data/reports/<start>_<end>/index.html`.
  [Gold metrics and interpretation](sprint3.md)
- The BQ3 report is one file, `data/reports/<start>_<end>/floating_population/index.html`,
  with its charts and maps inside; it works offline. [BQ3 analysis](floating-population.md)
- DuckDB uses at most 4 threads and 4 GB and spills to `<lake-dir>/tmp/`, so a
  long Gold window needs free disk space there. For 2023: Bronze about 46 s
  and Silver about 3 s per day; the BQ3 Gold step 31 min, with up to 5.5 GB of
  memory and 22 GB of spill; the report 45 s. The year takes 64 GB of raw
  files and about 90 GB in Bronze and Silver; keep 30 GB free for the spill.
- `create_tables.py` only creates missing tables. After changing a column list
  or a `NOT NULL` constraint, use a new `--lake-dir` (or delete
  `data/lakehouse/`) instead of reusing the old catalog. A Gold table can
  instead be dropped and recreated, since its step rebuilds it from Silver
  (done for the four BQ3 tables in ADR 015).

## Query the local lakehouse

To inspect the local catalog from a Python session in the repository root:

```python
from pathlib import Path
import duckdb
from duckdb_core_ext_ducklake import get_extension_load_path

with duckdb.connect() as conn:
    conn.load_extension(get_extension_load_path())
    catalog = Path("data/lakehouse/catalog.ducklake").resolve().as_posix().replace("'", "''")
    warehouse = Path("data/lakehouse/warehouse").resolve().as_posix().replace("'", "''")
    conn.execute(f"ATTACH 'ducklake:{catalog}' AS lake (DATA_PATH '{warehouse}/', OVERRIDE_DATA_PATH true, READ_ONLY)")
    conn.sql("SELECT * FROM lake.main.mobility_loads ORDER BY observation_date, dataset, layer LIMIT 10").show()
```

The same connection can run the SQL examples in the [table catalog](tables/README.md).

## Notebooks

Run notebooks with `notebooks/` as the working directory. The exploration needs
Jupyter, pandas, DuckDB's `spatial` extension and the downloaded INE
province list described in the source inventory. It retains the source analysis,
zone matching, socioeconomic metrics, and holiday experiments.

The Silver schema notebook resets the ten Silver tables in
`data/lakehouse.duckdb`. Use it with a disposable local database.

Notebooks `01` to `08` are a simplified, standalone version of Sprints 1 and 2:
explore the raw files, create Bronze, Silver and Gold, load and transform the
sample week, and answer BQ1 and BQ2. Run them in order after downloading the
data. They write their own DuckLake catalog to `data/notebook_lake/` (about
3.6 GB) and need `scikit-learn` for the k-means in `08`. Notebooks `02`–`04`
drop and recreate their tables, so rerun them before `05`–`07`.
