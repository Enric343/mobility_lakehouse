"""Shared settings for the pipeline steps: paths, source files, ENUM domains, Gold rules and the DuckDB connection."""

import argparse
from datetime import date, timedelta
from pathlib import Path

import duckdb
from duckdb_core_ext_ducklake import get_extensions_dir


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
LAKE = ROOT / "data/lakehouse"
REPORTS = ROOT / "data/reports"

# Sample week for fast local runs and the DAG.
SAMPLE_START = date(2023, 3, 6)
SAMPLE_END = date(2023, 3, 12)
REFERENCE_YEAR = 2023

# Source files, relative to data/raw.
LEVELS = {"distritos": "distritos", "municipios": "municipios", "GAU": "gaus"}  # MITMA level -> file name
DATASETS = {"viajes": "Viajes", "pernoctaciones": "Pernoctaciones"}
SHAPE_EXTENSIONS = ("shp", "shx", "dbf", "prj", "cpg")
ZONE_MAPPING = "mitma/zonificacion/relacion_ine_zonificacionMitma.csv"
BOE_HOLIDAYS = "boe/fiestas_laborales/2023_BOE-A-2022-16755.xml"
INE_PROVINCES = "ine/ccaa_provincias.csv"
INE_ADRH = {
    "30832": "ine/adrh/indicadores_demograficos_30832.csv",
    "30824": "ine/adrh/renta_media_mediana_30824.csv",
    "30825": "ine/adrh/renta_fuentes_ingreso_30825.csv",
    "37677": "ine/adrh/renta_gini_p80p20_37677.csv",
}
INE_DIRCE = "ine/dirce/empresas_municipio_4721.csv"


def mobility_file(dataset, day):
    """Daily MITMA district file. Only districts are loaded: municipalities and GAU are sums of them (ADR 005)."""
    return (f"mitma/estudios_basicos/por-distritos/{dataset}/ficheros-diarios/"
            f"{day:%Y-%m}/{day:%Y%m%d}_{DATASETS[dataset]}_distritos.csv.gz")


def zone_names_file(level):
    return f"mitma/zonificacion/zonificacion_{level}/nombres_{LEVELS[level]}.csv"


def zone_shape_file(level, extension="shp", centroid=False):
    suffix = "_centroides" if centroid else ""
    return f"mitma/zonificacion/zonificacion_{level}/zonificacion_{LEVELS[level]}{suffix}.{extension}"


# Finite domains of the logical model (ADR 008). They are DuckDB ENUM types in
# every connection; DuckLake stores these columns as VARCHAR and the checks
# compare them with enum_range(NULL::<type>).
ENUMS = {
    "trip_activity": ("casa", "trabajo_estudio", "frecuente", "no_frecuente"),
    # BQ1 and BQ2 use the three MITMA levels; BQ3 also provinces and communities (ADR 015).
    "zone_level": ("distritos", "municipios", "GAU", "provincias", "comunidades"),
    "pattern_basis": ("calendar", "day_of_week", "cluster"),
    "day_type": ("weekday", "weekend", "holiday"),
    "day_of_week": ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"),
    "time_band": ("night", "morning_peak", "interpeak", "midday_peak", "evening_peak"),
    # Meteorological seasons; 'year' is a whole calendar year (ADR 015).
    "season": ("winter", "spring", "summer", "autumn", "year"),
    "flow_direction": ("inbound", "outbound"),
    "flow_scope": ("same_province", "same_community", "other_community"),
}


def gold_rules(con):
    """Rules shared by the Gold steps: day types (ADR 010) and the Spanish zones of each level (ADR 009).

    zone_levels has each Spanish district once per level, with the ID of the
    zone that contains it. Foreign zones and 'externo' are left out, so a Gold
    result that joins it drops anything with a foreign end.
    """
    con.execute("""
        CREATE OR REPLACE TEMP MACRO calendar_type(day, is_holiday) AS
            CASE WHEN is_holiday THEN 'holiday' WHEN isodow(day) IN (6, 7) THEN 'weekend' ELSE 'weekday' END;
        -- A holiday is its own pattern, whatever weekday it falls on.
        CREATE OR REPLACE TEMP MACRO week_pattern(day, is_holiday) AS
            CASE WHEN is_holiday THEN 'holiday' ELSE lower(dayname(day)) END;
        CREATE OR REPLACE TEMP TABLE zone_levels AS
        SELECT l.zone_level, z.zone_id AS district_id, l.zone_id, z.province_code, z.ccaa_code
        FROM lake.main.silver_dim_zone z
        CROSS JOIN LATERAL (VALUES ('distritos', z.zone_id), ('municipios', z.municipality_id),
                                   ('GAU', z.gau_id)) l(zone_level, zone_id)
        WHERE NOT z.is_foreign
    """)


def days(start, end):
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def window_arguments(description, *extra):
    """Parse the optional start and end dates (the sample week by default) and --lake-dir."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("start", nargs="?", type=date.fromisoformat)
    parser.add_argument("end", nargs="?", type=date.fromisoformat, help="Inclusive end date")
    parser.add_argument("--lake-dir", type=Path, default=LAKE, help="Folder of the DuckLake catalog and Parquet files")
    for flag, help_text in extra:
        parser.add_argument(flag, action="store_true", help=help_text)
    args = parser.parse_args()
    if args.start is None:
        args.start, args.end = SAMPLE_START, SAMPLE_END
    args.end = args.end or args.start
    if args.end < args.start:
        parser.error("end must be on or after start")
    args.lake_dir = args.lake_dir.resolve()
    return args


def connect(lake_dir=LAKE, read_only=False):
    """DuckDB with the DuckLake catalog attached as `lake`.

    Threads and memory are capped (an uncapped query froze the computer); large
    aggregations spill to lake_dir/tmp instead of the small /tmp.
    """
    lake_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(config={
        "threads": 4,
        "memory_limit": "4GB",
        "preserve_insertion_order": False,
        "temp_directory": str(lake_dir / "tmp"),
        "extension_directory": get_extensions_dir(),
    })
    con.load_extension("ducklake")
    con.load_extension("spatial")
    con.execute("SET geometry_always_xy = true")
    options = f"DATA_PATH '{lake_dir / 'warehouse'}/', OVERRIDE_DATA_PATH true, DATA_INLINING_ROW_LIMIT 0"
    if read_only:
        options += ", READ_ONLY"
    con.execute(f"ATTACH 'ducklake:{lake_dir / 'catalog.ducklake'}' AS lake ({options})")
    for name, values in ENUMS.items():
        con.execute(f"CREATE TYPE {name} AS ENUM {values}")
    return con


def run_checks(con, title, sql, parameters=None):
    """Run a query that returns (check_name, issues) rows. Stop if any check has issues.

    Stopping the script before COMMIT rolls back the open transaction.
    """
    results = con.execute(sql, parameters).fetchall()
    for name, issues in results:
        print(f"  {'PASS' if issues == 0 else 'FAIL'} {name} ({issues} issues)", flush=True)
    if not results or any(issues != 0 for _, issues in results):
        raise SystemExit(f"{title}: quality checks failed, nothing was committed")
