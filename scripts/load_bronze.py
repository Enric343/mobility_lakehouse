"""Step 3 · Load the raw files into Bronze, check them and commit.

    python scripts/load_bronze.py [start] [end] [--allow-missing-days] [--lake-dir DIR]

Bronze is a faithful copy of each source file: source column names, every value
as text, plus `_source_file` and `_ingested_at` for lineage.
- The 2023 reference files (zoning, INE, BOE) are loaded once, in one transaction.
- Each daily MITMA file (trips or overnight stays of one day) is its own
  transaction with a row in mobility_loads, so a rerun skips loaded files.
"""

from xml.etree import ElementTree

from common import (BOE_HOLIDAYS, DATASETS, INE_ADRH, INE_DIRCE, INE_PROVINCES, LEVELS, RAW, REFERENCE_YEAR,
                    ZONE_MAPPING, connect, days, mobility_file, run_checks, window_arguments, zone_names_file,
                    zone_shape_file)


# ---------------------------------------------------------------------------
# Reference files
# ---------------------------------------------------------------------------

def boe_rows(path):
    """The BOE publishes the holidays as an XML table: one row per holiday, one column per region."""
    table = ElementTree.parse(path).getroot().find(".//table")
    rows = [[" ".join("".join(cell.itertext()).split()) for cell in row] for row in table.iter("tr")]
    regions = rows[1]
    if len(regions) != 19:
        raise SystemExit(f"Expected 19 region columns in {path}")
    month = None
    for label, *marks in rows[2:]:
        if not any(marks):
            month = label  # a row without marks is a month heading
        else:
            yield from ((str(REFERENCE_YEAR), month, label, region, mark) for region, mark in zip(regions, marks))


def load_references(con):
    names = [(RAW / zone_names_file(level)).as_posix() for level in LEVELS]
    con.execute(f"""
        INSERT INTO lake.main.bronze_mitma_zone_names BY NAME
        SELECT ID, name, regexp_extract(filename, '/zonificacion_(distritos|municipios|GAU)/', 1) AS zone_level,
               replace(filename, '{RAW.as_posix()}/', '') AS _source_file, current_timestamp AS _ingested_at
        FROM read_csv(?, delim='|', header=true, all_varchar=true, union_by_name=true, filename=true)
    """, [names])

    con.execute("""
        INSERT INTO lake.main.bronze_mitma_zone_mapping BY NAME
        SELECT *, ? AS _source_file, current_timestamp AS _ingested_at
        FROM read_csv(?, delim='|', header=true, all_varchar=true)
    """, [ZONE_MAPPING, (RAW / ZONE_MAPPING).as_posix()])

    # Polygons and centroids of the three levels. MITMA uses EPSG:3042 (ETRS89 / UTM 30N).
    for level in LEVELS:
        for kind in ("polygon", "centroid"):
            path = zone_shape_file(level, centroid=kind == "centroid")
            con.execute("""
                INSERT INTO lake.main.bronze_mitma_zone_geometries BY NAME
                SELECT ID, CASE WHEN ST_CRS(geom) = 'EPSG:3042' THEN geom::GEOMETRY
                                ELSE error('Expected MITMA CRS EPSG:3042') END AS geom,
                       ? AS geometry_type, ? AS zone_level, ? AS _source_file, current_timestamp AS _ingested_at
                FROM ST_Read(?)
            """, [kind, level, path, (RAW / path).as_posix()])

    # The four ADRH tables share one Bronze table; table_id says which one a row comes from.
    adrh = [(RAW / path).as_posix() for path in INE_ADRH.values()]
    con.execute(f"""
        INSERT INTO lake.main.bronze_ine_adrh BY NAME
        SELECT Municipios, Distritos, Secciones,
               coalesce("Indicadores demográficos", "Distribución por fuente de ingresos",
                        "Indicadores de renta media") AS indicador,
               Periodo, Total, regexp_extract(filename, '_([0-9]+)\\.csv$', 1) AS table_id,
               replace(filename, '{RAW.as_posix()}/', '') AS _source_file, current_timestamp AS _ingested_at
        FROM read_csv(?, delim=';', header=true, all_varchar=true, union_by_name=true, filename=true)
    """, [adrh])

    for table, path in (("bronze_ine_dirce", INE_DIRCE), ("bronze_ine_provinces", INE_PROVINCES)):
        con.execute(f"""
            INSERT INTO lake.main.{table} BY NAME
            SELECT *, ? AS _source_file, current_timestamp AS _ingested_at
            FROM read_csv(?, delim=';', header=true, all_varchar=true)
        """, [path, (RAW / path).as_posix()])

    con.executemany("""
        INSERT INTO lake.main.bronze_boe_holidays VALUES (?, ?, ?, ?, ?, ?, current_timestamp)
    """, [(*row, BOE_HOLIDAYS) for row in boe_rows(RAW / BOE_HOLIDAYS)])


REFERENCE_CHECKS = """
WITH levels(zone_level) AS (VALUES ('distritos'), ('municipios'), ('GAU')),
zone_links AS (
    SELECT zone_level, zone_id, m.seccion_ine, left(m.municipio_ine, 2) AS province_code
    FROM lake.main.bronze_mitma_zone_mapping m
    CROSS JOIN LATERAL (VALUES ('distritos', m.distrito_mitma), ('municipios', m.municipio_mitma),
                               ('GAU', m.gau_mitma)) z(zone_level, zone_id)
), geometry_kinds AS (
    SELECT zone_level, ID, count(DISTINCT geometry_type) AS kinds
    FROM lake.main.bronze_mitma_zone_geometries GROUP BY zone_level, ID
)
SELECT 'Zone names cover the three MITMA levels' AS check_name, count(*) AS issues
FROM levels ANTI JOIN lake.main.bronze_mitma_zone_names USING (zone_level)
UNION ALL
SELECT 'Zone names are present and unique per level',
       count(*) - count(DISTINCT (zone_level, ID))
       + count(*) FILTER (WHERE coalesce(trim(ID), '') = '' OR coalesce(trim(name), '') = '')
FROM lake.main.bronze_mitma_zone_names
UNION ALL
SELECT 'Zone geometries are present and unique',
       count(*) - count(DISTINCT (zone_level, ID, geometry_type)) + count(*) FILTER (WHERE geom IS NULL)
FROM lake.main.bronze_mitma_zone_geometries
UNION ALL
SELECT 'Every named zone has a polygon and a centroid', count(*)
FROM lake.main.bronze_mitma_zone_names n LEFT JOIN geometry_kinds g USING (zone_level, ID)
WHERE g.kinds IS DISTINCT FROM 2
UNION ALL
SELECT 'Census section IDs in the MITMA relation are valid and unique',
       count(*) FILTER (WHERE seccion_ine <> 'NA') - count(DISTINCT seccion_ine) FILTER (WHERE seccion_ine <> 'NA')
       + count(*) FILTER (WHERE seccion_ine <> 'NA' AND (NOT regexp_full_match(seccion_ine, '[0-9]{10}')
           OR distrito_ine IS DISTINCT FROM left(seccion_ine, 7) OR municipio_ine IS DISTINCT FROM left(seccion_ine, 5)))
FROM lake.main.bronze_mitma_zone_mapping
UNION ALL
SELECT 'The MITMA relation covers exactly the named zones of each level', count(*)
FROM (SELECT DISTINCT zone_level, zone_id FROM zone_links) m
FULL JOIN lake.main.bronze_mitma_zone_names n ON m.zone_level = n.zone_level AND m.zone_id = n.ID
WHERE m.zone_id IS NULL OR n.ID IS NULL
UNION ALL
SELECT 'Each district has one municipality and GAU, each municipality one GAU', count(*)
FROM (
    SELECT distrito_mitma FROM lake.main.bronze_mitma_zone_mapping GROUP BY distrito_mitma
    HAVING count(DISTINCT (municipio_mitma, gau_mitma)) <> 1
    UNION ALL
    SELECT municipio_mitma FROM lake.main.bronze_mitma_zone_mapping GROUP BY municipio_mitma
    HAVING count(DISTINCT gau_mitma) <> 1
)
UNION ALL
SELECT 'Each populated zone lies in one known province', count(*)
FROM (
    SELECT zone_level, zone_id FROM zone_links z
    LEFT JOIN lake.main.bronze_ine_provinces p ON p.CPRO = z.province_code
    WHERE seccion_ine <> 'NA' GROUP BY zone_level, zone_id
    HAVING count(DISTINCT z.province_code) <> 1 OR count(*) FILTER (WHERE p.CPRO IS NULL) > 0
)
UNION ALL
SELECT 'INE lists 52 provinces in 19 communities and cities',
       abs(count(*) - 52) + abs(count(DISTINCT CPRO) - 52) + abs(count(DISTINCT CODAUTO) - 19)
       + count(*) FILTER (WHERE NOT regexp_full_match(CPRO, '[0-9]{2}') OR NOT regexp_full_match(CODAUTO, '[0-9]{2}'))
FROM lake.main.bronze_ine_provinces
UNION ALL
SELECT 'Each ADRH table has rows for the reference year', count(*)
FROM (VALUES ('30832'), ('30824'), ('30825'), ('37677')) expected(table_id)
ANTI JOIN (SELECT DISTINCT table_id FROM lake.main.bronze_ine_adrh WHERE Periodo = '2023') USING (table_id)
UNION ALL
SELECT 'DIRCE has the national total of the reference year', abs(count(*) - 1)
FROM lake.main.bronze_ine_dirce
WHERE Periodo = '2023' AND Provincias IS NULL AND Municipios IS NULL AND "Grupos CNAE" = 'Total' AND Total IS NOT NULL
UNION ALL
SELECT 'BOE has the 19 regions and unique holiday marks',
       abs(count(DISTINCT ccaa) - 19) + count(*) - count(DISTINCT (year, mes, fiesta, ccaa))
       + count(*) FILTER (WHERE marca IS NULL OR marca NOT IN ('', '*', '**', '***'))
FROM lake.main.bronze_boe_holidays
"""


# ---------------------------------------------------------------------------
# Daily MITMA files
# ---------------------------------------------------------------------------

BRONZE_TABLE = {"viajes": "bronze_mitma_od_daily", "pernoctaciones": "bronze_mitma_overnight_daily"}


def number_is_valid(column):
    return f"coalesce(isfinite(try_cast({column} AS DOUBLE)) AND try_cast({column} AS DOUBLE) >= 0, false)"


def trips_checks(day):
    # MITMA repeats some keys when one end is foreign or 'externo', with different
    # values (e.g. 1 January 2023). They are separate published records that
    # Silver adds up, so only keys between Spanish zones must be unique.
    return f"""
    WITH rows AS (
        SELECT *, origen LIKE 'FR%' OR origen LIKE 'PT%' OR origen = 'externo'
                  OR destino LIKE 'FR%' OR destino LIKE 'PT%' OR destino = 'externo' AS foreign_end
        FROM daily_file
    )
    SELECT 'The file has rows' AS check_name, (count(*) = 0)::INT AS issues FROM rows
    UNION ALL
    SELECT 'Every row has the file date, an hour 00-23 and valid trip numbers', count(*) FILTER (WHERE
        fecha IS DISTINCT FROM '{day:%Y%m%d}'
        OR NOT coalesce(regexp_full_match(periodo, '[01][0-9]|2[0-3]'), false)
        OR NOT {number_is_valid('viajes')} OR NOT {number_is_valid('viajes_km')})
    FROM rows
    UNION ALL
    SELECT 'Source keys between Spanish zones are unique',
        count(*) FILTER (WHERE NOT foreign_end)
        - count(DISTINCT (periodo, origen, destino, distancia, actividad_origen, actividad_destino,
                          estudio_origen_posible, estudio_destino_posible, residencia, renta, edad, sexo))
          FILTER (WHERE NOT foreign_end)
    FROM rows
    """


def overnight_checks(day):
    return f"""
    SELECT 'The file has rows' AS check_name, (count(*) = 0)::INT AS issues FROM daily_file
    UNION ALL
    SELECT 'Every row has the file date and a valid number of people', count(*) FILTER (WHERE
        fecha IS DISTINCT FROM '{day:%Y%m%d}' OR NOT {number_is_valid('personas')})
    FROM daily_file
    UNION ALL
    SELECT 'Residence and overnight zone pairs are unique',
        count(*) - count(DISTINCT (zona_residencia, zona_pernoctacion))
    FROM daily_file
    """


def load_daily_file(con, dataset, day):
    path = mobility_file(dataset, day)
    table = BRONZE_TABLE[dataset]
    print(f"{day} {dataset}: {path}", flush=True)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE daily_file AS
        SELECT *, ? AS _source_file, current_timestamp AS _ingested_at
        FROM read_csv(?, delim='|', header=true, all_varchar=true)
    """, [path, (RAW / path).as_posix()])

    # A change in the source columns must stop the load, not change the table.
    file_columns = {row[0] for row in con.execute("DESCRIBE daily_file").fetchall()}
    table_columns = {row[0] for row in con.execute(f"DESCRIBE lake.main.{table}").fetchall()}
    if file_columns != table_columns:
        raise SystemExit(f"Unexpected columns in {path}: missing {table_columns - file_columns}, "
                         f"extra {file_columns - table_columns}")
    run_checks(con, path, trips_checks(day) if dataset == "viajes" else overnight_checks(day))

    measure = "viajes" if dataset == "viajes" else "personas"
    rows, total = con.execute(f"SELECT count(*), sum({measure}::DOUBLE) FROM daily_file").fetchone()
    con.begin()
    con.execute(f"INSERT INTO lake.main.{table} BY NAME SELECT * FROM daily_file")
    con.execute("""
        INSERT INTO lake.main.mobility_loads VALUES ('bronze', ?, ?, ?, ?, ?, current_timestamp)
    """, [dataset, day, path, rows, total])
    con.commit()
    print(f"  committed {rows:,} rows, total {total:,.3f}", flush=True)


def main():
    args = window_arguments(__doc__, ("--allow-missing-days", "Skip daily files that were not published"))
    con = connect(args.lake_dir)

    if con.execute("SELECT count(*) FROM lake.main.reference_load WHERE layer = 'bronze'").fetchone()[0]:
        print("Bronze reference tables already loaded")
    else:
        print("Loading the Bronze reference tables (MITMA zoning, INE, BOE)", flush=True)
        con.begin()
        load_references(con)
        run_checks(con, "Bronze reference tables", REFERENCE_CHECKS)
        con.execute("INSERT INTO lake.main.reference_load VALUES ('bronze', ?, current_timestamp)", [REFERENCE_YEAR])
        con.commit()

    loaded = set(con.execute("""
        SELECT dataset, observation_date FROM lake.main.mobility_loads WHERE layer = 'bronze'
    """).fetchall())
    for day in days(args.start, args.end):
        for dataset in DATASETS:
            if (dataset, day) in loaded:
                continue
            if not (RAW / mobility_file(dataset, day)).exists():
                if args.allow_missing_days:
                    print(f"{day} {dataset}: file not published, skipped")
                    continue
                raise SystemExit(f"Missing {mobility_file(dataset, day)}. Run scripts/download_data.py first.")
            load_daily_file(con, dataset, day)
    print("Bronze is up to date for", args.start, "to", args.end)


if __name__ == "__main__":
    main()
