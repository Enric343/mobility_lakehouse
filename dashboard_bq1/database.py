"""Read-only DuckLake access for the BQ1 Streamlit dashboard."""

import sys
from pathlib import Path

import streamlit as st

# Reuse the project's existing database connection.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = PROJECT_ROOT / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from common import connect


@st.cache_resource
def get_connection():
    """Create one cached, read-only DuckLake connection."""
    return connect(read_only=True)


@st.cache_data(ttl=600, show_spinner=False)
def query_df(sql: str, params: tuple = ()):
    """Execute a SQL query and return its result as a DataFrame."""
    con = get_connection()
    return con.execute(sql, params).fetchdf()


def get_available_periods():
    """Return reporting windows already available in Gold."""
    return query_df("""
        SELECT DISTINCT period_start, period_end
        FROM lake.main.gold_hourly_demand
        ORDER BY period_start, period_end
    """)
