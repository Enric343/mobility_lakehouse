"""Step 7 · Build the Gold tables of the floating population (BQ3), check them and commit.

    python scripts/floating_population.py [start] [end] [--lake-dir DIR]

BQ3: which zones have many more (or fewer) people sleeping in them than people
living there, and when? (ADR 014). Gold is built for an analysis window (the
sample week by default) at the three MITMA levels. Every row carries
period_start and period_end; rebuilding a window replaces its rows in one
transaction.

- MITMA dates a night by the morning after: the row of 2023-03-11 (a Saturday)
  is the night from Friday to Saturday. Weekend nights therefore have weekend
  dates, and the night before a holiday has the holiday's date.
- Residents are the MITMA residents of the zone that night, wherever they slept.
  MITMA counts residents of Spain only, so foreign tourists are not in the data.
- A visitor lives in another zone of the same level. Residents sleeping abroad
  count as away; nobody sleeps in a foreign zone of Gold (ADR 009).
- Daytime presence: the night's people plus the domestic trips that arrive
  minus those that leave the zone, hour by hour (trips inside the zone cancel).
"""

from common import connect, days, gold_rules, run_checks, window_arguments


TABLES = ("gold_floating_population", "gold_floating_patterns", "gold_floating_origins", "gold_daytime_presence")
WINDOW_DAYS = "BETWEEN getvariable('gold_start') AND getvariable('gold_end')"


def publish(con, table, query):
    """Insert the rows of a query into a Gold table, tagged with the analysis window."""
    con.execute(f"""
        INSERT INTO lake.main.{table} BY NAME
        SELECT getvariable('gold_start') AS period_start, getvariable('gold_end') AS period_end, result.*
        FROM ({query}) result
    """)


def zone_calendar(con):
    """Province, community and the calendar labels of every Spanish zone and night of the window."""
    # Every municipality and GAU lies in one province, so its districts share one province and community.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE zone_info AS
        SELECT zone_level, zone_id, max(province_code) AS province_code, max(ccaa_code) AS ccaa_code
        FROM zone_levels GROUP BY ALL
    """)
    # The zone's regional holidays count, as for the origins of BQ1.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE zone_calendar AS
        WITH window_days AS (
            SELECT unnest(generate_series(getvariable('gold_start'), getvariable('gold_end'), INTERVAL 1 DAY))::DATE AS date
        )
        SELECT z.zone_level, z.zone_id, d.date,
               calendar_type(d.date, h.ccaa_code IS NOT NULL) AS day_type, lower(dayname(d.date)) AS day_of_week,
               week_pattern(d.date, h.ccaa_code IS NOT NULL) AS week_pattern
        FROM zone_info z CROSS JOIN window_days d
        LEFT JOIN lake.main.silver_holidays h ON h.ccaa_code = z.ccaa_code AND h.date = d.date
    """)


def nightly_presence(con):
    """Residents, people present, residents at home, visitors and residents away per zone and night."""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE floating AS
        WITH sides AS (
            -- Each overnight row counts once for the residence zone and once for the overnight zone.
            -- A foreign overnight zone has no match: those people are residents away.
            SELECT r.zone_level, n.date, r.zone_id AS residence_zone, o.zone_id AS overnight_zone, n.people
            FROM lake.main.silver_fact_overnight n
            JOIN zone_levels r ON r.district_id = n.residence_district_id
            LEFT JOIN zone_levels o ON o.district_id = n.overnight_zone_id AND o.zone_level = r.zone_level
            WHERE n.date {WINDOW_DAYS}
        ), totals AS (
            SELECT zone_level, date, s.zone_id,
                   coalesce(sum(people) FILTER (WHERE s.side = 'residence'), 0) AS residents,
                   coalesce(sum(people) FILTER (WHERE s.side = 'overnight'), 0) AS people_present,
                   coalesce(sum(people) FILTER (WHERE s.side = 'residence' AND residence_zone = overnight_zone), 0)
                       AS residents_home
            FROM sides CROSS JOIN LATERAL (VALUES ('residence', residence_zone), ('overnight', overnight_zone)) s(side, zone_id)
            WHERE s.zone_id IS NOT NULL
            GROUP BY ALL
        )
        SELECT t.zone_level, t.zone_id, t.date, c.day_type, c.day_of_week, c.week_pattern,
               residents, people_present, residents_home,
               people_present - residents_home AS visitors, residents - residents_home AS residents_away,
               people_present - residents AS net_floating_people,
               people_present / nullif(residents, 0) AS presence_ratio
        FROM totals t JOIN zone_calendar c USING (zone_level, zone_id, date)
    """)
    publish(con, "gold_floating_population", "SELECT * EXCLUDE (week_pattern) FROM floating")


def floating_patterns(con):
    """Averages per zone and night pattern. A night without a row counts as zero people."""
    publish(con, "gold_floating_patterns", """
        WITH labelled AS (
            SELECT c.zone_level, c.zone_id, c.date, b.pattern_basis, b.pattern, f.residents, f.people_present,
                   f.visitors, f.residents_away, f.presence_ratio
            FROM zone_calendar c
            SEMI JOIN floating z USING (zone_level, zone_id)
            LEFT JOIN floating f USING (zone_level, zone_id, date)
            CROSS JOIN LATERAL (VALUES ('calendar', c.day_type), ('day_of_week', c.week_pattern)) b(pattern_basis, pattern)
        )
        SELECT zone_level, zone_id, pattern_basis, pattern, count(*) AS nights,
               coalesce(sum(residents), 0) / count(*) AS avg_residents,
               coalesce(sum(people_present), 0) / count(*) AS avg_people_present,
               coalesce(sum(visitors), 0) / count(*) AS avg_visitors,
               coalesce(sum(residents_away), 0) / count(*) AS avg_residents_away,
               sum(people_present) / nullif(sum(residents), 0) AS presence_ratio,
               median(presence_ratio) AS median_presence_ratio,
               max(presence_ratio) AS max_presence_ratio,
               arg_max(date, presence_ratio) AS peak_date
        FROM labelled GROUP BY ALL
    """)


def visitor_origins(con):
    """Residence province of the visitors of each zone, per night type."""
    publish(con, "gold_floating_origins", f"""
        WITH residence AS MATERIALIZED (
            -- Joining the residence side first: with both sides at once, DuckDB paired
            -- every zone with every other zone of its level and ran out of memory.
            SELECT n.date, n.overnight_zone_id, r.zone_level, r.zone_id AS residence_zone,
                   r.province_code, r.ccaa_code, n.people
            FROM lake.main.silver_fact_overnight n
            JOIN zone_levels r ON r.district_id = n.residence_district_id
            WHERE n.date {WINDOW_DAYS}
        ), stays AS (
            SELECT o.zone_level, o.zone_id, n.date, n.province_code, n.ccaa_code, sum(n.people) AS people
            FROM residence n
            JOIN zone_levels o ON o.district_id = n.overnight_zone_id AND o.zone_level = n.zone_level
            WHERE n.residence_zone <> o.zone_id
            GROUP BY ALL
        ), visitors AS (
            SELECT s.zone_level, s.zone_id, c.day_type, s.province_code AS residence_province_code,
                   CASE WHEN s.province_code = z.province_code THEN 'same_province'
                        WHEN s.ccaa_code = z.ccaa_code THEN 'same_community'
                        ELSE 'other_community' END AS origin_scope,
                   sum(s.people) AS people
            FROM stays s
            JOIN zone_info z USING (zone_level, zone_id)
            JOIN zone_calendar c USING (zone_level, zone_id, date)
            GROUP BY ALL
        ), nights AS (
            SELECT zone_level, zone_id, day_type, count(*) AS nights FROM zone_calendar GROUP BY ALL
        )
        SELECT v.zone_level, v.zone_id, v.day_type, residence_province_code, origin_scope,
               people / nights AS avg_visitors,
               people / sum(people) OVER (PARTITION BY v.zone_level, v.zone_id, v.day_type) AS visitor_share
        FROM visitors v JOIN nights USING (zone_level, zone_id, day_type)
    """)


def daytime_presence(con, dates):
    """People in each zone at the end of every hour, from the night's people and the domestic trips of the day."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE hourly_flows (
            zone_level VARCHAR, zone_id VARCHAR, date DATE, hour_of_day BIGINT, arrivals DOUBLE, departures DOUBLE)
    """)
    # One day at a time keeps the join of the trips with the three levels small.
    for day in dates:
        con.execute("""
            INSERT INTO hourly_flows
            WITH day_trips AS MATERIALIZED (
                -- Origin side first, for the same reason as in visitor_origins.
                SELECT hour(t.trip_datetime) AS hour_of_day, o.zone_level, o.zone_id AS origin_zone,
                       t.destination_zone_id, t.trips
                FROM lake.main.silver_fact_trips t
                JOIN zone_levels o ON o.district_id = t.origin_zone_id
                WHERE t.trip_datetime >= ?::TIMESTAMP AND t.trip_datetime < ?::TIMESTAMP + INTERVAL 1 DAY
            ), crossing AS (
                SELECT t.zone_level, t.hour_of_day, t.origin_zone, d.zone_id AS destination_zone, sum(t.trips) AS trips
                FROM day_trips t
                JOIN zone_levels d ON d.district_id = t.destination_zone_id AND d.zone_level = t.zone_level
                WHERE t.origin_zone <> d.zone_id
                GROUP BY ALL
            )
            SELECT zone_level, s.zone_id, ?::DATE, hour_of_day,
                   coalesce(sum(trips) FILTER (WHERE s.side = 'arrival'), 0),
                   coalesce(sum(trips) FILTER (WHERE s.side = 'departure'), 0)
            FROM crossing
            CROSS JOIN LATERAL (VALUES ('arrival', destination_zone), ('departure', origin_zone)) s(side, zone_id)
            GROUP BY ALL
        """, [day, day, day])
    # Every zone and hour, also without trips (2023-03-26 has no 02:00, as in BQ1) or without people at night.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE daytime AS
        WITH grid AS (
            SELECT c.zone_level, c.zone_id, c.date, c.day_type, coalesce(f.people_present, 0) AS night_people,
                   h.hour_of_day
            FROM zone_calendar c LEFT JOIN floating f USING (zone_level, zone_id, date)
            CROSS JOIN (SELECT range AS hour_of_day FROM range(24)) h
        )
        SELECT g.*, coalesce(arrivals, 0) AS arrivals, coalesce(departures, 0) AS departures,
               night_people + sum(coalesce(arrivals, 0) - coalesce(departures, 0)) OVER (
                   PARTITION BY zone_level, zone_id, date ORDER BY hour_of_day) AS people_present
        FROM grid g LEFT JOIN hourly_flows USING (zone_level, zone_id, date, hour_of_day)
    """)
    publish(con, "gold_daytime_presence", """
        SELECT zone_level, zone_id, day_type, hour_of_day, count(*) AS days,
               avg(night_people) AS avg_night_people, avg(arrivals) AS avg_arrivals,
               avg(departures) AS avg_departures, avg(people_present) AS avg_people_present
        FROM daytime GROUP BY ALL
    """)


def enum_values(table, *columns):
    """(column, value) rows of the window, to compare with the ENUM domains."""
    window = "period_start = getvariable('gold_start') AND period_end = getvariable('gold_end')"
    return " UNION ALL ".join(f"SELECT '{column}', {column}::VARCHAR FROM lake.main.{table} WHERE {window}"
                              for column in columns)


def gold(table):
    return (f"(SELECT * FROM lake.main.{table} "
            "WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end'))")


# Two values differ if they are more than 1e-9 apart in relative terms.
CHECKS = f"""
WITH silver AS (
    -- People per night with a Spanish residence, and those sleeping in a Spanish district.
    SELECT n.date, sum(n.people) AS residents,
           coalesce(sum(n.people) FILTER (WHERE NOT o.is_foreign), 0) AS present
    FROM lake.main.silver_fact_overnight n
    JOIN lake.main.silver_dim_zone r ON r.zone_id = n.residence_district_id AND NOT r.is_foreign
    JOIN lake.main.silver_dim_zone o ON o.zone_id = n.overnight_zone_id
    WHERE n.date {WINDOW_DAYS}
    GROUP BY ALL
), levels(zone_level) AS (VALUES ('distritos'), ('municipios'), ('GAU')),
nightly AS (
    SELECT zone_level, date, sum(residents) AS residents, sum(people_present) AS present
    FROM {gold('gold_floating_population')} GROUP BY ALL
), pattern_totals AS (
    SELECT zone_level, pattern_basis, sum(avg_people_present * nights) AS present, sum(nights) AS nights
    FROM {gold('gold_floating_patterns')} GROUP BY ALL
), origin_totals AS (
    SELECT zone_level, zone_id, day_type, sum(avg_visitors) AS visitors, sum(visitor_share) AS shares
    FROM {gold('gold_floating_origins')} GROUP BY ALL
), hourly_totals AS (
    SELECT zone_level, date, hour_of_day, sum(people_present) AS present, sum(night_people) AS night
    FROM daytime GROUP BY ALL
), categories(domain, value) AS (
    {enum_values('gold_floating_population', 'zone_level', 'day_type', 'day_of_week')}
    UNION ALL {enum_values('gold_floating_patterns', 'zone_level', 'pattern_basis')}
    UNION ALL {enum_values('gold_floating_origins', 'zone_level', 'day_type', 'origin_scope')}
    UNION ALL {enum_values('gold_daytime_presence', 'zone_level', 'day_type')}
), domains(domain, value) AS (
    SELECT 'zone_level', unnest(enum_range(NULL::zone_level))::VARCHAR
    UNION ALL SELECT 'pattern_basis', unnest(enum_range(NULL::pattern_basis))::VARCHAR
    UNION ALL SELECT 'day_type', unnest(enum_range(NULL::day_type))::VARCHAR
    UNION ALL SELECT 'day_of_week', unnest(enum_range(NULL::day_of_week))::VARCHAR
    UNION ALL SELECT 'origin_scope', unnest(enum_range(NULL::origin_scope))::VARCHAR
)
SELECT 'Every level keeps the Silver residents and the people sleeping in Spain on every night' AS check_name,
       count(*) AS issues
FROM silver s CROSS JOIN levels l LEFT JOIN nightly n USING (date, zone_level)
WHERE n.date IS NULL OR abs(n.residents - s.residents) > s.residents * 1e-9 OR abs(n.present - s.present) > s.present * 1e-9
UNION ALL
SELECT 'One row per zone and night, with home + away = residents and home + visitors = present', count(*)
FROM (
    SELECT zone_level, zone_id, date, count(*) OVER (PARTITION BY zone_level, zone_id, date) AS copies, *
    FROM {gold('gold_floating_population')}
) WHERE copies > 1 OR least(residents_home, visitors, residents_away) < -1e-6
   OR abs(net_floating_people - (people_present - residents)) > 1e-6
   OR (residents > 0) <> (presence_ratio IS NOT NULL)
UNION ALL
SELECT 'Patterns cover every night of each zone and keep the people present', count(*)
FROM pattern_totals p
WHERE p.nights <> (SELECT count(DISTINCT zone_id) FROM {gold('gold_floating_population')} f
                   WHERE f.zone_level = p.zone_level) * (SELECT count(DISTINCT date) FROM silver)
   OR abs(p.present - (SELECT sum(present) FROM nightly n WHERE n.zone_level = p.zone_level)) > p.present * 1e-9
UNION ALL
SELECT 'Visitor origins add up to the visitors of each zone and night type', count(*)
FROM origin_totals o
LEFT JOIN {gold('gold_floating_patterns')} p ON p.zone_level = o.zone_level AND p.zone_id = o.zone_id
     AND p.pattern_basis = 'calendar' AND p.pattern = o.day_type::VARCHAR
WHERE p.zone_id IS NULL OR abs(o.visitors - p.avg_visitors) > greatest(1e-6, p.avg_visitors * 1e-9)
   OR abs(o.shares - 1) > 1e-9
UNION ALL
SELECT 'Domestic trips move people between zones without creating or losing anyone', count(*)
FROM hourly_totals WHERE abs(present - night) > greatest(1e-6, night * 1e-9)
UNION ALL
SELECT 'Categorical columns stay in their ENUM domains', count(*)
FROM (SELECT DISTINCT * FROM categories) ANTI JOIN domains USING (domain, value)
"""


def main():
    args = window_arguments(__doc__)
    dates = days(args.start, args.end)
    con = connect(args.lake_dir)
    con.execute("SET VARIABLE gold_start = ?::DATE", [args.start])
    con.execute("SET VARIABLE gold_end = ?::DATE", [args.end])

    loaded = con.execute("""
        SELECT count(DISTINCT observation_date) FILTER (WHERE dataset = 'viajes'),
               count(DISTINCT observation_date) FILTER (WHERE dataset = 'pernoctaciones')
        FROM lake.main.mobility_loads WHERE layer = 'silver' AND observation_date BETWEEN ? AND ?
    """, [args.start, args.end]).fetchall()[0]
    if loaded != (len(dates), len(dates)):
        raise SystemExit(f"Gold needs trips and overnight stays for every day of the window in Silver; found "
                         f"{loaded} of {len(dates)} days. Run scripts/bronze_to_silver.py first.")

    con.begin()
    for table in TABLES:
        con.execute(f"DELETE FROM lake.main.{table} WHERE period_start = ? AND period_end = ?", [args.start, args.end])
    gold_rules(con)
    zone_calendar(con)
    print("Floating population per zone and night", flush=True)
    nightly_presence(con)
    floating_patterns(con)
    print("Origins of the visitors", flush=True)
    visitor_origins(con)
    print(f"Daytime presence from the trips of {len(dates)} days", flush=True)
    daytime_presence(con, dates)
    run_checks(con, "Gold floating population", CHECKS)
    con.commit()
    print(f"Gold floating population committed for {args.start} to {args.end}")


if __name__ == "__main__":
    main()
