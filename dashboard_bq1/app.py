
"""Streamlit dashboard for Business Question 1."""

import sys
from pathlib import Path

import plotly.express as px
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard_bq1.database import get_available_periods
from dashboard_bq1.queries import (
    get_kpis,
    get_daily_trips,
    get_day_type_comparison,
    get_hourly_demand,
    get_time_band_demand,
    get_top_origins,
)


# --------------------------------------------------
# Page configuration
# --------------------------------------------------
st.set_page_config(
    page_title="BQ1 | Mobility Dashboard",
    page_icon="🚆",
    layout="wide",
)

st.title("Typical Day in Mobility")
st.caption(
    "Business Question 1 | Mobility patterns, hourly demand "
    "and peak periods"
)


# --------------------------------------------------
# Available reporting periods
# --------------------------------------------------
periods = get_available_periods()

if periods.empty:
    st.error("No Gold reporting periods are available.")
    st.stop()

period_options = [
    (row.period_start, row.period_end)
    for row in periods.itertuples(index=False)
]

selected_period = st.selectbox(
    "Reporting period",
    options=period_options,
    format_func=lambda p: f"{p[0]} to {p[1]}",
)

start, end = selected_period


# --------------------------------------------------
# Sidebar filters
# --------------------------------------------------
st.sidebar.header("Dashboard Filters")

zone_labels = {
    "distritos": "Districts",
    "municipios": "Municipalities",
    "GAU": "GAU",
}

zone_level = st.sidebar.selectbox(
    "Geographical level",
    options=list(zone_labels.keys()),
    format_func=lambda x: zone_labels[x],
    index=1,
)

day_type = st.sidebar.selectbox(
    "Day type",
    options=["weekday", "weekend"],
    format_func=lambda x: "Weekdays" if x == "weekday" else "Weekend",
)

st.sidebar.info(
    "This dashboard uses precomputed Gold data. "
    "Changing the reporting period requires rebuilding the Gold layer."
)


# --------------------------------------------------
# Load data
# --------------------------------------------------
kpis = get_kpis(start, end, zone_level).iloc[0]

daily = get_daily_trips(
    start, end, zone_level
)

comparison = get_day_type_comparison(
    start, end, zone_level
)

comparison_data = comparison.set_index("day_type")

weekday_avg = (
    comparison_data.loc["weekday", "avg_daily_trips"]
    if "weekday" in comparison_data.index
    else None
)

weekend_avg = (
    comparison_data.loc["weekend", "avg_daily_trips"]
    if "weekend" in comparison_data.index
    else None
)

if (
    weekday_avg is not None
    and weekend_avg is not None
    and weekend_avg != 0
):
    difference_pct = (
        (weekday_avg - weekend_avg) / weekend_avg
    ) * 100
else:
    difference_pct = None

hourly = get_hourly_demand(
    start, end, zone_level
)

time_bands = get_time_band_demand(
    start, end, zone_level, day_type
)

origins = get_top_origins(
    start, end, zone_level, day_type, 10
)


# --------------------------------------------------
# KPI cards
# --------------------------------------------------
st.subheader("Mobility Overview")

col1, col2, col3, col4 = st.columns(4)

col1.metric(
    "Total trips",
    f"{kpis['total_trips_in_period'] / 1_000_000:,.2f} M",
)

col2.metric(
    "Average daily trips",
    f"{kpis['avg_daily_trips'] / 1_000_000:,.2f} M",
)

col3.metric(
    "Highest daily trips",
    f"{kpis['max_daily_trips'] / 1_000_000:,.2f} M",
)

col4.metric(
    "Most common peak hour",
    (
        f"{int(kpis['most_common_peak_hour']):02d}:00"
        if kpis["most_common_peak_hour"] is not None
        else "N/A"
    ),
)


# --------------------------------------------------
# Weekday vs Weekend Comparison
# --------------------------------------------------
st.divider()

st.subheader("Weekdays vs Weekend Comparison")

if weekday_avg is not None and weekend_avg is not None:

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Weekday Average",
        f"{weekday_avg / 1_000_000:,.2f} M",
    )

    col2.metric(
        "Weekend Average",
        f"{weekend_avg / 1_000_000:,.2f} M",
    )

    col3.metric(
        "Weekday Increase",
        (
            f"{difference_pct:+.2f}%"
            if difference_pct is not None
            else "N/A"
        ),
        help=(
            "Percentage difference in average daily trips. "
            "Positive means weekdays have more trips."
        ),
    )

    comparison_chart = px.bar(
        comparison,
        x="day_type",
        y="avg_daily_trips",
        color="day_type",
        text_auto=".3s",
        labels={
            "day_type": "Day type",
            "avg_daily_trips": "Average daily trips",
        },
        category_orders={
            "day_type": ["weekday", "weekend"]
        },
    )

    comparison_chart.update_layout(
        xaxis_title="",
        yaxis_title="Average daily trips",
        showlegend=False,
    )

    st.plotly_chart(
        comparison_chart,
        use_container_width=True,
    )

else:
    st.warning(
        "Weekday and weekend comparison is unavailable "
        "for this reporting period."
    )


# --------------------------------------------------
# Hourly demand
# --------------------------------------------------
st.divider()

st.subheader("Hourly Mobility Demand")

st.caption(
    "Average network-wide trips by hour. "
    "Weekdays and weekends are compared separately."
)

hourly_chart = px.line(
    hourly,
    x="hour_of_day",
    y="avg_hourly_trips",
    color="pattern",
    markers=True,
    labels={
        "hour_of_day": "Hour of day",
        "avg_hourly_trips": "Average trips",
        "pattern": "Day type",
    },
    category_orders={
        "pattern": ["weekday", "weekend"]
    },
)

hourly_chart.update_layout(
    xaxis=dict(
        tickmode="linear",
        dtick=2,
        title="Hour of day",
    ),
    yaxis_title="Average trips",
    legend_title="",
    hovermode="x unified",
)

st.plotly_chart(
    hourly_chart,
    use_container_width=True,
)


# --------------------------------------------------
# Time-band demand
# --------------------------------------------------
st.divider()

st.subheader("Demand by Time of Day")

st.caption(
    f"Average network demand during "
    f"{day_type.replace('_', ' ')} days."
)

band_labels = {
    "night": "Night (21:00–06:00)",
    "morning_peak": "Morning peak (07:00–09:00)",
    "interpeak": "Interpeak (10:00–12:00)",
    "midday_peak": "Midday peak (13:00–15:00)",
    "evening_peak": "Evening peak (16:00–20:00)",
}

time_bands["time_band_label"] = time_bands["time_band"].map(
    band_labels
)

band_chart = px.bar(
    time_bands,
    x="time_band_label",
    y="average_network_trips",
    labels={
        "time_band_label": "Time band",
        "average_network_trips": "Average trips",
    },
    text_auto=".3s",
)

band_chart.update_layout(
    xaxis_title="",
    yaxis_title="Average trips",
    showlegend=False,
)

st.plotly_chart(
    band_chart,
    use_container_width=True,
)


# --------------------------------------------------
# Daily mobility
# --------------------------------------------------
st.divider()

st.subheader("Daily Mobility Patterns")

daily_chart = px.bar(
    daily,
    x="date",
    y="total_trips",
    color="day_type",
    text_auto=".3s",
    hover_data=[
        "day_of_week",
        "cluster_id",
        "peak_hour",
    ],
    labels={
        "date": "Date",
        "total_trips": "Total trips",
        "day_type": "Day type",
        "day_of_week": "Weekday",
        "cluster_id": "Cluster",
        "peak_hour": "Peak hour",
    },
)

daily_chart.update_layout(
    xaxis_title="Date",
    yaxis_title="Total trips",
    legend_title="",
)

st.plotly_chart(
    daily_chart,
    use_container_width=True,
)

# --------------------------------------------------
# Peak Hour per Day
# --------------------------------------------------
st.divider()

st.subheader("Peak Hour per Day")

st.caption(
    "Daily peak mobility hour across the selected reporting period."
)

peak_chart = px.line(
    daily.sort_values("date"),
    x="date",
    y="peak_hour",
    color="day_type",
    markers=True,
    text="peak_hour",
    hover_data={
        "day_of_week": True,
        "total_trips": ":,.0f",
        "peak_hour": False,
    },
    labels={
        "date": "Date",
        "peak_hour": "Peak hour",
        "day_type": "Day type",
        "day_of_week": "Weekday",
        "total_trips": "Total daily trips",
    },
)

peak_chart.update_traces(
    texttemplate="%{y}:00",
    textposition="top center",
)

peak_chart.update_layout(
    xaxis_title="Date",
    yaxis=dict(
        title="Peak hour",
        tickmode="linear",
        dtick=1,
        range=[0, 23],
        ticksuffix=":00",
    ),
    legend_title="",
    hovermode="x unified",
)

st.plotly_chart(
    peak_chart,
    use_container_width=True,
)

peak_hour_counts = (
    daily["peak_hour"]
    .value_counts()
    .sort_index()
)

most_frequent_hour = int(peak_hour_counts.idxmax())
most_frequent_count = int(peak_hour_counts.max())

st.info(
    f"The most frequent peak hour in this period was "
    f"{most_frequent_hour:02d}:00, "
    f"observed on {most_frequent_count} out of "
    f"{len(daily)} days."
)

display_daily = daily.copy()

display_daily["total_trips"] = (
    display_daily["total_trips"]
    .round(0)
    .astype("int64")
)

display_daily["peak_hour"] = (
    display_daily["peak_hour"]
    .map(lambda x: f"{int(x):02d}:00")
)

st.dataframe(
    display_daily,
    use_container_width=True,
    hide_index=True,
)


# --------------------------------------------------
# Top origin zones
# --------------------------------------------------
st.divider()

st.subheader("Top Origin Zones")

st.caption(
    f"Top 10 zones generating trips during "
    f"{day_type.replace('_', ' ')} days."
)

if not origins.empty:

    origin_chart = px.bar(
        origins.sort_values("avg_daily_trips"),
        x="avg_daily_trips",
        y="origin_name",
        orientation="h",
        hover_data={
            "origin_zone_id": True,
            "avg_daily_trips": ":,.0f",
            "observed_days": True,
        },
        labels={
            "origin_name": "Origin zone",
            "origin_zone_id": "Zone ID",
            "avg_daily_trips": "Average daily trips",
            "observed_days": "Observed days",
        },
        text_auto=".3s",
    )

    origin_chart.update_layout(
        xaxis_title="Average daily trips",
        yaxis_title="Origin zone",
        showlegend=False,
    )

    st.plotly_chart(
        origin_chart,
        use_container_width=True,
    )

    st.dataframe(
        origins,
        use_container_width=True,
        hide_index=True,
    )

else:
    st.warning("No origin zone data available for this selection.")


# --------------------------------------------------
# Footer
# --------------------------------------------------
st.divider()

st.caption(
    f"Data source: DuckLake Gold | "
    f"Reporting window: {start} – {end} | "
    f"Geographical level: {zone_labels[zone_level]}"
)

st.caption(
    "Mobility analysis based on precomputed MITMA data. "
    "Results describe the selected reporting window, not live traffic."
)
