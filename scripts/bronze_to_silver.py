"""Step 4 · Transform Bronze into the Silver star schema, check it and commit.

    python scripts/bronze_to_silver.py [start] [end] [--allow-missing-days] [--lake-dir DIR]

- Reference tables (zones, municipalities, GAU, provinces, communities,
  holidays and INE metrics per district) are built once, in one transaction.
- Each Bronze daily file becomes Silver facts in its own transaction, with a
  'silver' row in mobility_loads. It must keep the Bronze total exactly.
"""

from common import DATASETS, REFERENCE_YEAR, connect, days, run_checks, window_arguments


# ---------------------------------------------------------------------------
# Reference tables
# ---------------------------------------------------------------------------

def ine_values(con):
    """INE indicators per census section for 2023, and the MITMA district of each section."""
    # INE writes 1.234,5 for 1234.5. Empty fields and dots mean "not published".
    con.execute("""
        CREATE OR REPLACE TEMP MACRO ine_number(raw_value) AS (
            CASE WHEN raw_value IS NULL OR trim(raw_value) IN ('', '.', '..') THEN NULL
                 WHEN regexp_full_match(trim(raw_value), '[+-]?([0-9]+|[0-9]{1,3}(\\.[0-9]{3})+)(,[0-9]+)?')
                 THEN replace(replace(trim(raw_value), '.', ''), ',', '.')::DOUBLE
                 ELSE error('Unexpected INE number: ' || raw_value) END
        )
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE ine_section_indicators AS
        WITH indicators(table_id, indicador, metric) AS (VALUES
            ('30832', 'Población', 'population'),
            ('30824', 'Renta neta media por persona', 'income'),
            ('30824', 'Mediana de la renta por unidad de consumo', 'median_income'),
            ('30825', 'Fuente de ingreso: salario', 'wages'),
            ('30825', 'Fuente de ingreso: pensiones', 'pensions'),
            ('30825', 'Fuente de ingreso: prestaciones por desempleo', 'unemployment'),
            ('37677', 'Índice de Gini', 'gini'),
            ('30832', 'Edad media de la población', 'age'),
            ('30832', 'Porcentaje de población de 65 y más años', 'over_65')
        )
        SELECT left(Secciones, 10) AS section_id, metric, ine_number(Total) AS value
        FROM lake.main.bronze_ine_adrh JOIN indicators USING (table_id, indicador)
        WHERE Periodo = '2023' AND Secciones IS NOT NULL
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE ine_section_values AS
        PIVOT ine_section_indicators ON metric
        IN ('population', 'income', 'median_income', 'wages', 'pensions', 'unemployment', 'gini', 'age', 'over_65')
        USING max(value) GROUP BY section_id
    """)
    # INE sections are newer than some sections of the MITMA relation. A section
    # not in the relation takes the most common district of its INE district,
    # else of its municipality. Sections of 48916 (Ziérbena split) go to 48036.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE section_zones AS
        WITH mapped AS (
            SELECT * FROM lake.main.bronze_mitma_zone_mapping WHERE seccion_ine <> 'NA'
        ), by_district AS (
            SELECT distrito_ine, mode(distrito_mitma ORDER BY distrito_mitma) AS zone_id FROM mapped GROUP BY distrito_ine
        ), by_municipality AS (
            SELECT municipio_ine, mode(distrito_mitma ORDER BY distrito_mitma) AS zone_id FROM mapped GROUP BY municipio_ine
        )
        SELECT i.section_id,
               coalesce(exact.distrito_mitma, d.zone_id, m.zone_id,
                        CASE WHEN left(i.section_id, 5) = '48916' THEN '48036' END) AS zone_id
        FROM ine_section_values i
        LEFT JOIN mapped exact ON exact.seccion_ine = i.section_id
        LEFT JOIN by_district d ON d.distrito_ine = left(i.section_id, 7)
        LEFT JOIN by_municipality m ON m.municipio_ine = left(i.section_id, 5)
        WHERE i.population IS NOT NULL
    """)


def municipal_businesses(con):
    """DIRCE business counts exist only per INE municipality, so they go to the MITMA municipality."""
    # Los Montesinos (03903) stays in its own MITMA municipality instead of splitting its total.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE business_municipality_map AS
        SELECT DISTINCT municipio_ine, municipio_mitma FROM lake.main.bronze_mitma_zone_mapping
        WHERE seccion_ine <> 'NA' AND NOT (municipio_ine = '03903' AND municipio_mitma = '03015')
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE dirce_values AS
        SELECT left(Municipios, 5) AS municipality_ine, "Grupos CNAE" AS activity, ine_number(Total) AS businesses
        FROM lake.main.bronze_ine_dirce
        WHERE Periodo = '2023' AND Municipios IS NOT NULL AND "Grupos CNAE" IN (
            'Total', 'Industria', 'F Construcción', 'Comercio, transporte y hostelería', 'Total servicios')
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE municipality_businesses AS
        SELECT m.municipio_mitma AS municipality_id,
               sum(businesses) FILTER (WHERE activity = 'Total')::INTEGER AS businesses_total,
               sum(businesses) FILTER (WHERE activity = 'Industria')::INTEGER AS businesses_industry,
               sum(businesses) FILTER (WHERE activity = 'F Construcción')::INTEGER AS businesses_construction,
               sum(businesses) FILTER (WHERE activity = 'Comercio, transporte y hostelería')::INTEGER
                   AS businesses_trade_transport_hospitality,
               sum(businesses) FILTER (WHERE activity = 'Total servicios')::INTEGER AS businesses_services
        FROM dirce_values d JOIN business_municipality_map m ON m.municipio_ine = d.municipality_ine
        GROUP BY m.municipio_mitma
    """)


def dimensions(con):
    con.execute("INSERT INTO lake.main.silver_dim_ccaa SELECT DISTINCT CODAUTO, \"Comunidad Autónoma\" FROM lake.main.bronze_ine_provinces")
    con.execute("INSERT INTO lake.main.silver_dim_province SELECT CPRO, Provincia FROM lake.main.bronze_ine_provinces")

    # Name, polygon, centroid and foreign flag of every zone at the three levels.
    # Foreign zones (French and Portuguese NUTS-3) are only in the shapefiles;
    # 'externo' (rest of the world) is in no file and is added by hand.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE zone_catalog AS
        WITH geometries AS (
            SELECT zone_level, ID AS zone_id,
                   any_value(geom) FILTER (WHERE geometry_type = 'polygon') AS geom,
                   any_value(geom) FILTER (WHERE geometry_type = 'centroid') AS centroid
            FROM lake.main.bronze_mitma_zone_geometries GROUP BY zone_level, ID
        ), zone_keys AS (
            SELECT zone_level, zone_id FROM geometries
            UNION ALL VALUES ('distritos', 'externo'), ('municipios', 'externo'), ('GAU', 'externo')
        )
        SELECT k.zone_level, k.zone_id, coalesce(n.name, k.zone_id) AS zone_name,
               k.zone_id LIKE 'FR%' OR k.zone_id LIKE 'PT%' OR k.zone_id = 'externo' AS is_foreign,
               g.geom, g.centroid
        FROM zone_keys k
        LEFT JOIN lake.main.bronze_mitma_zone_names n ON n.zone_level = k.zone_level AND n.ID = k.zone_id
        LEFT JOIN geometries g ON g.zone_level = k.zone_level AND g.zone_id = k.zone_id
    """)
    con.execute("""
        INSERT INTO lake.main.silver_dim_municipality BY NAME
        SELECT z.zone_id AS municipality_id, z.zone_name AS municipality_name, z.is_foreign, z.geom, z.centroid,
               b.* EXCLUDE (municipality_id)
        FROM zone_catalog z LEFT JOIN municipality_businesses b ON b.municipality_id = z.zone_id
        WHERE z.zone_level = 'municipios'
    """)
    con.execute("""
        INSERT INTO lake.main.silver_dim_gau BY NAME
        SELECT zone_id AS gau_id, zone_name AS gau_name, is_foreign, geom, centroid
        FROM zone_catalog WHERE zone_level = 'GAU'
    """)
    # Each district belongs to one municipality, GAU and province (checked in Bronze).
    # Foreign zones keep the same ID at every level, so they are their own
    # municipality and GAU. Foreign zones and the 49 unpopulated lands have no province.
    con.execute("""
        INSERT INTO lake.main.silver_dim_zone BY NAME
        WITH parents AS (
            SELECT distrito_mitma AS zone_id, any_value(municipio_mitma) AS municipality_id,
                   any_value(gau_mitma) AS gau_id,
                   min(left(municipio_ine, 2)) FILTER (WHERE seccion_ine <> 'NA') AS province_code
            FROM lake.main.bronze_mitma_zone_mapping GROUP BY distrito_mitma
        )
        SELECT z.zone_id, z.zone_name, coalesce(p.municipality_id, z.zone_id) AS municipality_id,
               coalesce(p.gau_id, z.zone_id) AS gau_id, p.province_code, pr.CODAUTO AS ccaa_code,
               z.is_foreign, z.geom, z.centroid
        FROM zone_catalog z
        LEFT JOIN parents p USING (zone_id)
        LEFT JOIN lake.main.bronze_ine_provinces pr ON pr.CPRO = p.province_code
        WHERE z.zone_level = 'distritos'
    """)


def holidays(con):
    # The BOE gives region names, not codes, so they are mapped by hand.
    con.execute("""
        INSERT INTO lake.main.silver_holidays BY NAME
        WITH months(mes, month_number) AS (VALUES
            ('ENERO', 1), ('FEBRERO', 2), ('MARZO', 3), ('ABRIL', 4), ('MAYO', 5), ('JUNIO', 6),
            ('JULIO', 7), ('AGOSTO', 8), ('SEPTIEMBRE', 9), ('OCTUBRE', 10), ('NOVIEMBRE', 11), ('DICIEMBRE', 12)
        ), regions(boe_name, ccaa_code) AS (VALUES
            ('Andalucía', '01'), ('Aragón', '02'), ('Asturias', '03'), ('Illes Balears', '04'),
            ('Canarias', '05'), ('Cantabria', '06'), ('Castilla y León', '07'), ('Castilla-La Mancha', '08'),
            ('Cataluña', '09'), ('Comunitat Valenciana', '10'), ('Extremadura', '11'), ('Galicia', '12'),
            ('Com. Madrid', '13'), ('Región Murcia', '14'), ('C. Foral Navarra', '15'), ('País Vasco', '16'),
            ('La Rioja', '17'), ('Ciudad de Ceuta', '18'), ('Ciudad de Melilla', '19')
        )
        SELECT make_date(year::INT, month_number, regexp_extract(fiesta, '^[0-9]+')::INT) AS date,
               ccaa_code, trim(regexp_replace(fiesta, '^[0-9]+', '')) AS holiday_name
        FROM lake.main.bronze_boe_holidays b
        LEFT JOIN months USING (mes)
        LEFT JOIN regions ON boe_name = trim(regexp_replace(b.ccaa, '\\([0-9]+\\)', ''))
        WHERE marca <> ''
    """)


def zone_metrics(con):
    """Population, income and age per district, from the INE census sections it contains."""
    # A median can't be added up: the district value is the section median below
    # which half of the district's population lives (ADR 006).
    con.execute("""
        CREATE OR REPLACE TEMP TABLE district_median_income AS
        WITH sections AS (
            SELECT zone_id, median_income,
                   sum(population) OVER (PARTITION BY zone_id ORDER BY median_income, section_id) AS cumulative,
                   sum(population) OVER (PARTITION BY zone_id) AS district_population
            FROM section_zones JOIN ine_section_values USING (section_id)
            WHERE median_income IS NOT NULL
        )
        SELECT zone_id, min(median_income) FILTER (WHERE cumulative >= district_population / 2) AS median_income
        FROM sections GROUP BY zone_id
    """)
    # Other indicators: population-weighted mean of the sections with a published value.
    con.execute("""
        CREATE OR REPLACE TEMP MACRO weighted_mean(value, population) AS (
            sum(value * population) / nullif(sum(population) FILTER (WHERE value IS NOT NULL), 0)
        )
    """)
    con.execute("""
        INSERT INTO lake.main.silver_zone_metrics BY NAME
        SELECT zone_id, sum(population) AS population,
               weighted_mean(income, population) AS mean_income_per_person,
               any_value(m.median_income) AS median_income_per_consumption_unit,
               weighted_mean(wages, population) AS pct_income_wages,
               weighted_mean(pensions, population) AS pct_income_pensions,
               weighted_mean(unemployment, population) AS pct_income_unemployment,
               weighted_mean(gini, population) AS gini,
               weighted_mean(age, population) AS mean_age,
               weighted_mean(over_65, population) AS pct_over_65
        FROM section_zones JOIN ine_section_values USING (section_id)
        LEFT JOIN district_median_income m USING (zone_id)
        GROUP BY zone_id
    """)


REFERENCE_CHECKS = """
WITH dirce_source AS (SELECT activity, sum(businesses) AS total FROM dirce_values GROUP BY activity),
businesses_in_silver AS (
    SELECT activity, sum(businesses) AS total
    FROM lake.main.silver_dim_municipality m
    CROSS JOIN LATERAL (VALUES ('Total', m.businesses_total), ('Industria', m.businesses_industry),
        ('F Construcción', m.businesses_construction),
        ('Comercio, transporte y hostelería', m.businesses_trade_transport_hospitality),
        ('Total servicios', m.businesses_services)) b(activity, businesses)
    GROUP BY activity
)
SELECT 'Communities and provinces have unique keys' AS check_name,
       (SELECT count(*) - count(DISTINCT ccaa_code) FROM lake.main.silver_dim_ccaa)
       + count(*) - count(DISTINCT province_code) AS issues
FROM lake.main.silver_dim_province
UNION ALL
SELECT 'Municipality keys are unique and have geometries', count(*) - count(DISTINCT municipality_id)
       + count(*) FILTER (WHERE municipality_id <> 'externo' AND (geom IS NULL OR centroid IS NULL))
FROM lake.main.silver_dim_municipality
UNION ALL
SELECT 'GAU keys are unique and have geometries', count(*) - count(DISTINCT gau_id)
       + count(*) FILTER (WHERE gau_id <> 'externo' AND (geom IS NULL OR centroid IS NULL))
FROM lake.main.silver_dim_gau
UNION ALL
SELECT 'District keys are unique and have geometries', count(*) - count(DISTINCT zone_id)
       + count(*) FILTER (WHERE zone_id <> 'externo' AND (geom IS NULL OR centroid IS NULL))
FROM lake.main.silver_dim_zone
UNION ALL
SELECT 'Districts link to a valid municipality, GAU, province and community', count(*)
FROM lake.main.silver_dim_zone z
LEFT JOIN lake.main.silver_dim_municipality m USING (municipality_id)
LEFT JOIN lake.main.silver_dim_gau g USING (gau_id)
LEFT JOIN lake.main.silver_dim_province p USING (province_code)
LEFT JOIN lake.main.silver_dim_ccaa c USING (ccaa_code)
WHERE m.municipality_id IS NULL OR g.gau_id IS NULL
   OR (z.province_code IS NOT NULL AND p.province_code IS NULL)
   OR (z.ccaa_code IS NOT NULL AND c.ccaa_code IS NULL)
   OR (z.province_code IS NULL) <> (z.ccaa_code IS NULL)
UNION ALL
SELECT 'Every municipality and GAU contains at least one district', count(*)
FROM (
    SELECT municipality_id FROM lake.main.silver_dim_municipality ANTI JOIN lake.main.silver_dim_zone USING (municipality_id)
    UNION ALL
    SELECT gau_id FROM lake.main.silver_dim_gau ANTI JOIN lake.main.silver_dim_zone USING (gau_id)
)
UNION ALL
SELECT 'Holidays have unique keys, a known community and keep every BOE mark',
       count(*) - count(DISTINCT (date, ccaa_code))
       + count(*) FILTER (WHERE date IS NULL OR c.ccaa_code IS NULL)
       + abs(count(*) - (SELECT count(*) FROM lake.main.bronze_boe_holidays WHERE marca <> ''))
FROM lake.main.silver_holidays h LEFT JOIN lake.main.silver_dim_ccaa c USING (ccaa_code)
UNION ALL
SELECT 'INE publishes the nine selected indicators with valid section IDs',
       abs(count(DISTINCT metric) FILTER (WHERE value IS NOT NULL) - 9)
       + count(*) - count(DISTINCT (section_id, metric))
       + count(*) FILTER (WHERE NOT regexp_full_match(section_id, '[0-9]{10}'))
FROM ine_section_indicators
UNION ALL
SELECT 'Every populated section maps to one district', count(*)
FROM section_zones s LEFT JOIN lake.main.silver_dim_zone z USING (zone_id)
WHERE z.zone_id IS NULL
UNION ALL
SELECT 'Populated districts are Spanish, unique and have a province', count(*) - count(DISTINCT m.zone_id)
       + count(*) FILTER (WHERE z.zone_id IS NULL OR z.is_foreign OR z.province_code IS NULL OR m.population IS NULL)
FROM lake.main.silver_zone_metrics m LEFT JOIN lake.main.silver_dim_zone z USING (zone_id)
UNION ALL
SELECT 'Silver keeps the INE 2023 population (47,972,964)', count(*)
FROM (SELECT sum(population) AS total FROM ine_section_values) s
WHERE s.total IS DISTINCT FROM 47972964
   OR s.total IS DISTINCT FROM (SELECT sum(population) FROM lake.main.silver_zone_metrics)
UNION ALL
SELECT 'DIRCE counts are non-negative integers for the five activities',
       abs(count(DISTINCT activity) FILTER (WHERE businesses IS NOT NULL) - 5)
       + count(*) - count(DISTINCT (municipality_ine, activity))
       + count(*) FILTER (WHERE businesses < 0 OR businesses <> trunc(businesses))
FROM dirce_values
UNION ALL
SELECT 'Each published DIRCE municipality maps to one MITMA municipality', count(*)
FROM (
    SELECT d.municipality_ine
    FROM (SELECT DISTINCT municipality_ine FROM dirce_values WHERE businesses IS NOT NULL) d
    LEFT JOIN business_municipality_map b ON b.municipio_ine = d.municipality_ine
    GROUP BY d.municipality_ine HAVING count(b.municipio_ine) <> 1
)
UNION ALL
SELECT 'Municipalities keep the published business counts by activity', count(*)
FROM dirce_source d LEFT JOIN businesses_in_silver b USING (activity)
WHERE b.total IS DISTINCT FROM d.total
"""


# ---------------------------------------------------------------------------
# Daily facts
# ---------------------------------------------------------------------------

def trips_query(day):
    # Trips are summed over the traveller profile (distance, residence, income,
    # age, sex and study flags stay in Bronze). An OD-hour MITMA did not publish
    # stays absent: Silver does not invent zeros.
    return f"""
        SELECT strptime(fecha || periodo, '%Y%m%d%H') AS trip_datetime,
               origen AS origin_zone_id, destino AS destination_zone_id,
               actividad_origen AS origin_activity, actividad_destino AS destination_activity,
               sum(viajes::DOUBLE) AS trips
        FROM lake.main.bronze_mitma_od_daily
        WHERE fecha = '{day:%Y%m%d}'
        GROUP BY ALL
    """


def overnight_query(day):
    # One source row stays one Silver row.
    return f"""
        SELECT strptime(fecha, '%Y%m%d')::DATE AS date, zona_residencia AS residence_district_id,
               zona_pernoctacion AS overnight_zone_id, personas::DOUBLE AS people
        FROM lake.main.bronze_mitma_overnight_daily
        WHERE fecha = '{day:%Y%m%d}'
    """


FACTS = {
    # dataset: (Silver table, measure, zone columns, ENUM columns)
    "viajes": ("silver_fact_trips", "trips", ("origin_zone_id", "destination_zone_id"),
               ("origin_activity", "destination_activity")),
    "pernoctaciones": ("silver_fact_overnight", "people", ("residence_district_id", "overnight_zone_id"), ()),
}


def daily_checks(dataset, bronze_rows, bronze_total):
    _, measure, zones, activities = FACTS[dataset]
    unknown_zones = " UNION ALL ".join(
        f"SELECT count(*) FROM daily_facts ANTI JOIN lake.main.silver_dim_zone z ON z.zone_id = daily_facts.{column}"
        for column in zones)
    row_rule = "count(*) > ?" if dataset == "viajes" else "count(*) <> ?"
    checks = f"""
    SELECT 'Silver keeps the Bronze total of the day' AS check_name,
           (abs(coalesce(sum({measure}), -1) - ?) > greatest(0.001, ? * 1e-10))::INT AS issues
    FROM daily_facts
    UNION ALL
    SELECT 'Silver has rows and no more rows than Bronze', (count(*) = 0 OR {row_rule})::INT FROM daily_facts
    UNION ALL
    SELECT 'Zones exist in silver_dim_zone', (SELECT sum(c) FROM ({unknown_zones}) t(c))::INT
    """
    for column in activities:
        checks += f"""
    UNION ALL
    SELECT '{column} is in the trip_activity ENUM',
           count(*) FILTER (WHERE {column} NOT IN (SELECT unnest(enum_range(NULL::trip_activity))::VARCHAR))
    FROM daily_facts
    """
    return checks, [bronze_total, bronze_total, bronze_rows]


def transform_day(con, dataset, day, bronze_rows, bronze_total):
    table, measure, _, _ = FACTS[dataset]
    print(f"{day} {dataset} -> {table}", flush=True)
    query = trips_query(day) if dataset == "viajes" else overnight_query(day)
    con.execute(f"CREATE OR REPLACE TEMP TABLE daily_facts AS {query}")
    checks, parameters = daily_checks(dataset, bronze_rows, bronze_total)
    run_checks(con, f"{day} {dataset}", checks, parameters)

    rows, total = con.execute(f"SELECT count(*), sum({measure}) FROM daily_facts").fetchone()
    con.begin()
    con.execute(f"INSERT INTO lake.main.{table} BY NAME SELECT * FROM daily_facts")
    con.execute("""
        INSERT INTO lake.main.mobility_loads
        SELECT 'silver', dataset, observation_date, source_file, ?, ?, current_timestamp
        FROM lake.main.mobility_loads WHERE layer = 'bronze' AND dataset = ? AND observation_date = ?
    """, [rows, total, dataset, day])
    con.commit()
    print(f"  committed {rows:,} rows, total {total:,.3f}", flush=True)


def main():
    args = window_arguments(__doc__, ("--allow-missing-days", "Skip days that are not in Bronze"))
    con = connect(args.lake_dir)

    if con.execute("SELECT count(*) FROM lake.main.reference_load WHERE layer = 'silver'").fetchone()[0]:
        print("Silver reference tables already built")
    else:
        if not con.execute("SELECT count(*) FROM lake.main.reference_load WHERE layer = 'bronze'").fetchone()[0]:
            raise SystemExit("Bronze reference tables are missing. Run scripts/load_bronze.py first.")
        print("Building the Silver dimensions, holidays and district metrics", flush=True)
        con.begin()
        ine_values(con)
        municipal_businesses(con)
        dimensions(con)
        holidays(con)
        zone_metrics(con)
        run_checks(con, "Silver reference tables", REFERENCE_CHECKS)
        con.execute("INSERT INTO lake.main.reference_load VALUES ('silver', ?, current_timestamp)", [REFERENCE_YEAR])
        con.commit()

    loads = {}
    for layer, dataset, day, rows, total in con.execute("""
        SELECT layer, dataset, observation_date, row_count, total FROM lake.main.mobility_loads
    """).fetchall():
        loads[(layer, dataset, day)] = (rows, total)
    for day in days(args.start, args.end):
        for dataset in DATASETS:
            if ("silver", dataset, day) in loads:
                continue
            if ("bronze", dataset, day) not in loads:
                if args.allow_missing_days:
                    print(f"{day} {dataset}: not in Bronze, skipped")
                    continue
                raise SystemExit(f"{day} {dataset} is not in Bronze. Run scripts/load_bronze.py first.")
            transform_day(con, dataset, day, *loads[("bronze", dataset, day)])
    print("Silver is up to date for", args.start, "to", args.end)


if __name__ == "__main__":
    main()
