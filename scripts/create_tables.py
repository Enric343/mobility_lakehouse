"""Step 2 · Create the DuckLake catalog and every Bronze, Silver and Gold table.

    python scripts/create_tables.py [--lake-dir DIR]

Existing tables are kept (CREATE TABLE IF NOT EXISTS), so the step can be repeated.

Silver and Gold are written first as a *logical model* with ENUM types, primary
and foreign keys and NOT NULL. DuckLake cannot store ENUM types or enforce keys,
so each physical table is created from the logical one: ENUM columns become
VARCHAR and NOT NULL is kept. Keys and ENUM domains are checked by the load
steps before every commit (ADR 008).
"""

import argparse
from pathlib import Path

from common import ENUMS, LAKE, connect


# Bronze keeps the source columns as text, plus the file it came from and when it was loaded.
BRONZE = """
CREATE TABLE IF NOT EXISTS lake.main.bronze_mitma_od_daily (
    fecha VARCHAR, periodo VARCHAR, origen VARCHAR, destino VARCHAR, distancia VARCHAR,
    actividad_origen VARCHAR, actividad_destino VARCHAR,
    estudio_origen_posible VARCHAR, estudio_destino_posible VARCHAR,
    residencia VARCHAR, renta VARCHAR, edad VARCHAR, sexo VARCHAR, viajes VARCHAR, viajes_km VARCHAR,
    _source_file VARCHAR, _ingested_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS lake.main.bronze_mitma_overnight_daily (
    fecha VARCHAR, zona_residencia VARCHAR, zona_pernoctacion VARCHAR, personas VARCHAR,
    _source_file VARCHAR, _ingested_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS lake.main.bronze_mitma_zone_names (
    ID VARCHAR, name VARCHAR, zone_level VARCHAR, _source_file VARCHAR, _ingested_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS lake.main.bronze_mitma_zone_geometries (
    ID VARCHAR, geom GEOMETRY, geometry_type VARCHAR, zone_level VARCHAR,
    _source_file VARCHAR, _ingested_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS lake.main.bronze_mitma_zone_mapping (
    seccion_ine VARCHAR, distrito_ine VARCHAR, municipio_ine VARCHAR,
    distrito_mitma VARCHAR, municipio_mitma VARCHAR, gau_mitma VARCHAR,
    _source_file VARCHAR, _ingested_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS lake.main.bronze_ine_adrh (
    Municipios VARCHAR, Distritos VARCHAR, Secciones VARCHAR, indicador VARCHAR,
    Periodo VARCHAR, Total VARCHAR, table_id VARCHAR, _source_file VARCHAR, _ingested_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS lake.main.bronze_ine_dirce (
    "Totales Territoriales" VARCHAR, Provincias VARCHAR, Municipios VARCHAR, "Grupos CNAE" VARCHAR,
    Periodo VARCHAR, Total VARCHAR, _source_file VARCHAR, _ingested_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS lake.main.bronze_ine_provinces (
    CODAUTO VARCHAR, "Comunidad Autónoma" VARCHAR, CPRO VARCHAR, Provincia VARCHAR,
    _source_file VARCHAR, _ingested_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS lake.main.bronze_boe_holidays (
    year VARCHAR, mes VARCHAR, fiesta VARCHAR, ccaa VARCHAR, marca VARCHAR,
    _source_file VARCHAR, _ingested_at TIMESTAMPTZ
);
"""

# Logical Silver model. Mobility and INE data are stored per MITMA district;
# municipality, GAU, province and community results group districts through
# silver_dim_zone (ADR 005). Codes stay VARCHAR to keep leading zeros (ADR 004).
SILVER = """
CREATE TABLE silver_dim_ccaa (
    ccaa_code VARCHAR PRIMARY KEY,
    ccaa VARCHAR NOT NULL
);
CREATE TABLE silver_dim_province (
    province_code VARCHAR PRIMARY KEY,
    province_name VARCHAR NOT NULL
);
CREATE TABLE silver_dim_municipality (
    municipality_id VARCHAR PRIMARY KEY,
    municipality_name VARCHAR NOT NULL,
    is_foreign BOOLEAN NOT NULL,
    geom GEOMETRY,
    centroid GEOMETRY,
    businesses_total INTEGER,
    businesses_industry INTEGER,
    businesses_construction INTEGER,
    businesses_trade_transport_hospitality INTEGER,
    businesses_services INTEGER
);
CREATE TABLE silver_dim_gau (
    gau_id VARCHAR PRIMARY KEY,
    gau_name VARCHAR NOT NULL,
    is_foreign BOOLEAN NOT NULL,
    geom GEOMETRY,
    centroid GEOMETRY
);
CREATE TABLE silver_dim_zone (
    zone_id VARCHAR PRIMARY KEY,
    zone_name VARCHAR NOT NULL,
    municipality_id VARCHAR NOT NULL REFERENCES silver_dim_municipality (municipality_id),
    gau_id VARCHAR NOT NULL REFERENCES silver_dim_gau (gau_id),
    province_code VARCHAR REFERENCES silver_dim_province (province_code),
    ccaa_code VARCHAR REFERENCES silver_dim_ccaa (ccaa_code),
    is_foreign BOOLEAN NOT NULL,
    geom GEOMETRY,
    centroid GEOMETRY
);
CREATE TABLE silver_holidays (
    date DATE,
    ccaa_code VARCHAR REFERENCES silver_dim_ccaa (ccaa_code),
    holiday_name VARCHAR NOT NULL,
    PRIMARY KEY (date, ccaa_code)
);
CREATE TABLE silver_zone_metrics (
    zone_id VARCHAR PRIMARY KEY REFERENCES silver_dim_zone (zone_id),
    population DOUBLE,
    mean_income_per_person DOUBLE,
    median_income_per_consumption_unit DOUBLE,
    pct_income_wages DOUBLE,
    pct_income_pensions DOUBLE,
    pct_income_unemployment DOUBLE,
    gini DOUBLE,
    mean_age DOUBLE,
    pct_over_65 DOUBLE
);
CREATE TABLE silver_fact_trips (
    trip_datetime TIMESTAMP,
    origin_zone_id VARCHAR REFERENCES silver_dim_zone (zone_id),
    destination_zone_id VARCHAR REFERENCES silver_dim_zone (zone_id),
    origin_activity trip_activity,
    destination_activity trip_activity,
    trips DOUBLE NOT NULL,
    PRIMARY KEY (trip_datetime, origin_zone_id, destination_zone_id, origin_activity, destination_activity)
);
CREATE TABLE silver_fact_overnight (
    date DATE,
    residence_district_id VARCHAR REFERENCES silver_dim_zone (zone_id),
    overnight_zone_id VARCHAR REFERENCES silver_dim_zone (zone_id),
    people DOUBLE NOT NULL,
    PRIMARY KEY (date, residence_district_id, overnight_zone_id)
);
"""

# Logical Gold model. Every row belongs to an analysis window (period_start …
# period_end). The pattern column (day_type, or pattern in gold_hourly_demand)
# is a day_type value for the calendar basis, a day_of_week value or 'holiday'
# for the day_of_week basis, and cluster_<id> for the cluster basis (ADR 010).
GOLD = """
CREATE TABLE gold_typical_day_patterns (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL,
    pattern_basis pattern_basis NOT NULL, day_type VARCHAR NOT NULL, hour_of_day BIGINT NOT NULL,
    origin_zone_id VARCHAR NOT NULL, destination_zone_id VARCHAR NOT NULL,
    avg_hourly_trips DOUBLE NOT NULL, median_hourly_trips DOUBLE NOT NULL,
    p25_hourly_trips DOUBLE NOT NULL, p75_hourly_trips DOUBLE NOT NULL,
    observed_days BIGINT NOT NULL, pattern_days BIGINT NOT NULL
);
CREATE TABLE gold_time_band_patterns (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL,
    pattern_basis pattern_basis NOT NULL, day_type VARCHAR NOT NULL, time_band time_band NOT NULL,
    origin_zone_id VARCHAR NOT NULL, destination_zone_id VARCHAR NOT NULL,
    avg_trips DOUBLE NOT NULL, median_trips DOUBLE NOT NULL, p25_trips DOUBLE NOT NULL, p75_trips DOUBLE NOT NULL,
    observed_days BIGINT NOT NULL, pattern_days BIGINT NOT NULL
);
CREATE TABLE gold_day_assignments (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL, date DATE NOT NULL,
    day_type day_type NOT NULL, day_of_week day_of_week NOT NULL, cluster_id INTEGER NOT NULL,
    total_trips DOUBLE NOT NULL, peak_hour BIGINT NOT NULL
);
CREATE TABLE gold_hourly_demand (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL,
    pattern_basis pattern_basis NOT NULL, pattern VARCHAR NOT NULL,
    hour_of_day BIGINT NOT NULL, avg_hourly_trips DOUBLE NOT NULL, observed_days BIGINT NOT NULL
);
CREATE TABLE gold_origin_demand (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL,
    origin_zone_id VARCHAR NOT NULL, day_type day_type NOT NULL,
    avg_daily_trips DOUBLE NOT NULL, observed_days BIGINT NOT NULL
);
-- BQ3 floating population (ADR 014, ADR 015) at the three MITMA levels plus
-- provinces and communities. The night of `date` is the night that ends that
-- morning. residents = residents_home + residents_away and people_present =
-- residents_home + visitors. MITMA leaves out the residents-at-home row of some
-- small districts on some nights (missing_home_share: their share of the zone's
-- INE population). presence_ratio = people_present / residents without the rows
-- that touch those districts; null if no resident is left.
CREATE TABLE gold_floating_population (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL,
    zone_id VARCHAR NOT NULL, date DATE NOT NULL, day_type day_type NOT NULL, day_of_week day_of_week NOT NULL,
    season season NOT NULL, season_year VARCHAR NOT NULL,
    residents DOUBLE NOT NULL, people_present DOUBLE NOT NULL, residents_home DOUBLE NOT NULL,
    visitors DOUBLE NOT NULL, residents_away DOUBLE NOT NULL, net_floating_people DOUBLE NOT NULL,
    missing_home_share DOUBLE NOT NULL, presence_ratio DOUBLE
);
-- One row per zone, period and pattern. A period is a season of one year
-- (season_year '2023', or '2022/2023' for a winter), a season over all years
-- (season_year 'all'), a calendar year (season 'year') or the whole window
-- (season 'year', season_year 'all'). Pattern is a day_type value (calendar
-- basis) or a day_of_week value or 'holiday' (day_of_week basis).
CREATE TABLE gold_floating_patterns (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL,
    zone_id VARCHAR NOT NULL, season season NOT NULL, season_year VARCHAR NOT NULL,
    pattern_basis pattern_basis NOT NULL, pattern VARCHAR NOT NULL, nights BIGINT NOT NULL, ratio_nights BIGINT NOT NULL,
    avg_residents DOUBLE NOT NULL, avg_people_present DOUBLE NOT NULL, avg_visitors DOUBLE NOT NULL,
    avg_residents_away DOUBLE NOT NULL, presence_ratio DOUBLE, median_presence_ratio DOUBLE,
    max_presence_ratio DOUBLE, peak_date DATE
);
-- inbound: visitors of the zone by province of residence. outbound: residents
-- sleeping in another Spanish zone of the level, by province where they slept.
CREATE TABLE gold_floating_flows (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL,
    zone_id VARCHAR NOT NULL, season season NOT NULL, season_year VARCHAR NOT NULL, day_type day_type NOT NULL,
    direction flow_direction NOT NULL, province_code VARCHAR NOT NULL, flow_scope flow_scope NOT NULL,
    avg_people DOUBLE NOT NULL, people_share DOUBLE NOT NULL
);
-- People in the zone at the end of each hour: the night's people_present plus
-- the domestic arrivals minus departures since 00:00, averaged per day type.
CREATE TABLE gold_daytime_presence (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL,
    zone_id VARCHAR NOT NULL, day_type day_type NOT NULL, hour_of_day BIGINT NOT NULL, days BIGINT NOT NULL,
    avg_night_people DOUBLE NOT NULL, avg_arrivals DOUBLE NOT NULL, avg_departures DOUBLE NOT NULL,
    avg_people_present DOUBLE NOT NULL
);
-- Daily means over the window. actual_daily_trips and the ratio are null for a
-- pair without a published flow (ADR 011, ADR 013).
CREATE TABLE gold_infrastructure_gaps (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL,
    origin_zone_id VARCHAR NOT NULL, destination_zone_id VARCHAR NOT NULL,
    origin_population DOUBLE NOT NULL, origin_income_per_person DOUBLE NOT NULL,
    destination_businesses DOUBLE NOT NULL, distance_km DOUBLE NOT NULL,
    actual_daily_trips DOUBLE, estimated_daily_trips DOUBLE NOT NULL, actual_to_estimated_ratio DOUBLE
);
-- Volumes, ratio and rank are null for an origin without any published pair.
CREATE TABLE gold_gravity_zone_ranking (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL,
    origin_zone_id VARCHAR NOT NULL, origin_population DOUBLE NOT NULL,
    eligible_pairs BIGINT NOT NULL, observed_pairs BIGINT NOT NULL, pair_coverage DOUBLE NOT NULL,
    actual_daily_trips DOUBLE, estimated_daily_trips DOUBLE, service_ratio DOUBLE, gap_rank BIGINT
);
-- ln T = log_k + alpha ln P_o + delta ln Y_o + beta ln E_d - gamma ln d. ols_log_k
-- is the least-squares constant; log_k moves it to calibration_quantile of the residuals.
CREATE TABLE gold_gravity_calibration (
    period_start DATE NOT NULL, period_end DATE NOT NULL, zone_level zone_level NOT NULL,
    log_k DOUBLE NOT NULL, alpha_population DOUBLE NOT NULL, delta_income DOUBLE NOT NULL,
    beta_businesses DOUBLE NOT NULL, gamma_distance DOUBLE NOT NULL, ols_log_k DOUBLE NOT NULL,
    calibration_quantile DOUBLE NOT NULL, r_squared DOUBLE NOT NULL,
    eligible_pairs BIGINT NOT NULL, observed_pairs BIGINT NOT NULL, observed_daily_trips DOUBLE NOT NULL
);
"""

# Load records: one row per layer and loaded file, so a rerun skips finished work.
CONTROL = """
CREATE TABLE IF NOT EXISTS lake.main.reference_load (
    layer VARCHAR, reference_year INTEGER, loaded_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS lake.main.mobility_loads (
    layer VARCHAR, dataset VARCHAR, observation_date DATE, source_file VARCHAR,
    row_count BIGINT, total DOUBLE, loaded_at TIMESTAMPTZ
);
"""

# Partitions follow the filters of the pipeline and the report.
PARTITIONS = """
ALTER TABLE lake.main.bronze_mitma_od_daily SET PARTITIONED BY (fecha);
ALTER TABLE lake.main.bronze_mitma_overnight_daily SET PARTITIONED BY (fecha);
ALTER TABLE lake.main.bronze_ine_adrh SET PARTITIONED BY (table_id);
ALTER TABLE lake.main.silver_fact_trips SET PARTITIONED BY (year(trip_datetime), month(trip_datetime), day(trip_datetime));
ALTER TABLE lake.main.silver_fact_overnight SET PARTITIONED BY (date);
ALTER TABLE lake.main.gold_typical_day_patterns SET PARTITIONED BY (period_start, period_end, zone_level, pattern_basis);
ALTER TABLE lake.main.gold_time_band_patterns SET PARTITIONED BY (period_start, period_end, zone_level, pattern_basis);
ALTER TABLE lake.main.gold_infrastructure_gaps SET PARTITIONED BY (period_start, period_end, zone_level);
ALTER TABLE lake.main.gold_floating_population SET PARTITIONED BY (period_start, period_end, zone_level);
ALTER TABLE lake.main.gold_floating_flows SET PARTITIONED BY (period_start, period_end, zone_level);
ALTER TABLE lake.main.gold_daytime_presence SET PARTITIONED BY (period_start, period_end, zone_level);
"""


def create_physical_tables(con):
    """Create a DuckLake table for every table of the logical model (in the in-memory database)."""
    columns = con.execute("""
        SELECT table_name, column_name, data_type, is_nullable
        FROM duckdb_columns() WHERE database_name = 'memory'
        ORDER BY table_name, column_index
    """).fetchall()
    tables = {}
    for table, column, data_type, nullable in columns:
        physical_type = "VARCHAR" if data_type.startswith("ENUM(") or data_type in ENUMS else data_type
        tables.setdefault(table, []).append(f'"{column}" {physical_type}{"" if nullable else " NOT NULL"}')
    for table, definitions in tables.items():
        con.execute(f"CREATE TABLE IF NOT EXISTS lake.main.{table} ({', '.join(definitions)})")
        print("  table", table, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lake-dir", type=Path, default=LAKE, help="Folder of the DuckLake catalog and Parquet files")
    args = parser.parse_args()

    lake_dir = args.lake_dir.resolve()
    con = connect(lake_dir)
    # The logical model lives in the in-memory database of this connection.
    con.execute(SILVER)
    con.execute(GOLD)
    con.begin()
    con.execute(BRONZE)
    create_physical_tables(con)
    con.execute(CONTROL)
    con.execute(PARTITIONS)
    con.commit()
    print(f"DuckLake tables ready in {lake_dir}")


if __name__ == "__main__":
    main()
