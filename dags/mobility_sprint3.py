"""Airflow DAG: run the nine pipeline steps in order for the sample week, from download to reports.

Each task runs one script of scripts/. A task fails if its script fails, for
example when a quality check does not pass, and the next steps do not run.
The steps run one after another: the local DuckLake catalog takes one writer at a time.
"""

import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from airflow.sdk import dag, task


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def run(script):
    subprocess.run([sys.executable, str(SCRIPTS / script)], cwd=SCRIPTS.parent, check=True)


@dag(
    dag_id="mobility_sprint3",
    schedule=None,
    start_date=datetime(2023, 3, 6, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    tags=["mobility", "ducklake"],
)
def mobility_sprint3():
    @task
    def download_data():
        run("download_data.py")

    @task
    def create_tables():
        run("create_tables.py")

    @task
    def load_bronze():
        run("load_bronze.py")

    @task
    def bronze_to_silver():
        run("bronze_to_silver.py")

    @task
    def silver_to_gold():
        run("silver_to_gold.py")

    @task
    def gravity_model():
        run("gravity_model.py")

    @task
    def floating_population():
        run("floating_population.py")

    @task
    def render_report():
        run("render_report.py")

    @task
    def render_floating_report():
        run("render_floating_report.py")

    (download_data() >> create_tables() >> load_bronze() >> bronze_to_silver()
     >> silver_to_gold() >> gravity_model() >> floating_population() >> render_report() >> render_floating_report())


dag = mobility_sprint3()
