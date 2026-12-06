"""SQL queries for the BQ1 mobility dashboard."""

from dashboard_bq1.database import query_df


def get_kpis(start, end, zone_level):
    return query_df("""
        SELECT
            SUM(total_trips) AS total_trips_in_period,
            AVG(total_trips) AS avg_daily_trips,
            MAX(total_trips) AS max_daily_trips,
            MIN(total_trips) AS min_daily_trips,
            COUNT(*) AS number_of_days,
            MODE(peak_hour) AS most_common_peak_hour
        FROM lake.main.gold_day_assignments
        WHERE period_start = ?
          AND period_end = ?
          AND zone_level = ?
    """, (start, end, zone_level))


def get_daily_trips(start, end, zone_level):
    return query_df("""
        SELECT
            date,
            day_of_week,
            day_type,
            cluster_id,
            total_trips,
            peak_hour
        FROM lake.main.gold_day_assignments
        WHERE period_start = ?
          AND period_end = ?
          AND zone_level = ?
        ORDER BY date
    """, (start, end, zone_level))

def get_day_type_comparison(start, end, zone_level):
    return query_df("""
        SELECT
            day_type,
            AVG(total_trips) AS avg_daily_trips,
            MAX(total_trips) AS max_daily_trips,
            MIN(total_trips) AS min_daily_trips,
            COUNT(*) AS number_of_days
        FROM lake.main.gold_day_assignments
        WHERE period_start = ?
          AND period_end = ?
          AND zone_level = ?
        GROUP BY day_type
        ORDER BY day_type
    """, (start, end, zone_level))
def get_hourly_demand(start, end, zone_level, pattern_basis="calendar"):
    return query_df("""
        SELECT
            pattern,
            hour_of_day,
            avg_hourly_trips,
            observed_days
        FROM lake.main.gold_hourly_demand
        WHERE period_start = ?
          AND period_end = ?
          AND zone_level = ?
          AND pattern_basis = ?
        ORDER BY pattern, hour_of_day
    """, (start, end, zone_level, pattern_basis))

def get_time_band_demand(
    start, end, zone_level, day_type="weekday"
):
    return query_df("""
        SELECT
            CASE
                WHEN hour_of_day >= 21 OR hour_of_day <= 6
                    THEN 'night'
                WHEN hour_of_day BETWEEN 7 AND 9
                    THEN 'morning_peak'
                WHEN hour_of_day BETWEEN 10 AND 12
                    THEN 'interpeak'
                WHEN hour_of_day BETWEEN 13 AND 15
                    THEN 'midday_peak'
                WHEN hour_of_day BETWEEN 16 AND 20
                    THEN 'evening_peak'
            END AS time_band,
            SUM(avg_hourly_trips) AS average_network_trips
        FROM lake.main.gold_hourly_demand
        WHERE period_start = ?
          AND period_end = ?
          AND zone_level = ?
          AND pattern_basis = 'calendar'
          AND pattern = ?
        GROUP BY time_band
        ORDER BY
            CASE time_band
                WHEN 'night' THEN 1
                WHEN 'morning_peak' THEN 2
                WHEN 'interpeak' THEN 3
                WHEN 'midday_peak' THEN 4
                WHEN 'evening_peak' THEN 5
            END
    """, (start, end, zone_level, day_type))

def get_top_origins(start, end, zone_level, day_type="weekday", limit=10):
    dimension_tables = {
        "distritos": ("silver_dim_zone", "zone_id", "zone_name"),
        "municipios": (
            "silver_dim_municipality",
            "municipality_id",
            "municipality_name",
        ),
        "GAU": ("silver_dim_gau", "gau_id", "gau_name"),
    }

    table, key_column, name_column = dimension_tables[zone_level]

    return query_df(f"""
        SELECT
            o.origin_zone_id,
            d.{name_column} AS origin_name,
            o.avg_daily_trips,
            o.observed_days
        FROM lake.main.gold_origin_demand o
        LEFT JOIN lake.main.{table} d
          ON o.origin_zone_id = d.{key_column}
        WHERE o.period_start = ?
          AND o.period_end = ?
          AND o.zone_level = ?
          AND o.day_type = ?
        ORDER BY o.avg_daily_trips DESC
        LIMIT ?
    """, (start, end, zone_level, day_type, limit))
