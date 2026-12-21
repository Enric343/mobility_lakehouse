"""Step 7 · Build the Gold tables of the floating population (BQ3), check them and commit.

    python scripts/floating_population.py [start] [end] [--lake-dir DIR] [--allow-missing-days]

BQ3: which zones have many more (or fewer) people sleeping in them than people
living there, and when? (ADR 014, ADR 015). Gold is built for an analysis
window (the sample week by default) at the three MITMA levels plus provinces
and communities; the daytime estimate only at the three MITMA levels. Every
row carries period_start and period_end; rebuilding a window replaces its rows
in one transaction.

- MITMA dates a night by the morning after: the row of 2023-03-11 (a Saturday)
  is the night from Friday to Saturday. Weekend nights therefore have weekend
  dates, and the night before a holiday has the holiday's date.
- Seasons are meteorological and follow that date: winter is December to
  February (season_year '2022/2023'), spring March to May, summer June to
  August, autumn September to November.
- Residents are the MITMA residents of the zone that night, wherever they slept.
  MITMA counts residents of Spain only, so foreign tourists are not in the data.
- A visitor lives in another zone of the same level. Residents sleeping abroad
  count as away; nobody sleeps in a foreign zone of Gold (ADR 009).
- MITMA leaves out the residents-at-home row of some small districts on some
  nights; without it their ratio falls to almost 0. The ratio leaves those
  districts out of both sides, so a zone made only of them has no ratio.
- Daytime presence: the night's people plus the domestic trips that arrive
  minus those that leave the zone, hour by hour (trips inside the zone cancel).

With --allow-missing-days, nights not loaded in Silver (MITMA did not publish
26 October 2023, for example) are left out of every average.
"""

from common import connect, days, gold_rules, run_checks, window_arguments


TABLES = ("gold_floating_population", "gold_floating_patterns", "gold_floating_flows", "gold_daytime_presence")
LEVELS = ("distritos", "municipios", "GAU", "provincias", "comunidades")
MITMA_LEVELS = ("distritos", "municipios", "GAU")


def publish(con, table, query):
    """Insert the rows of a query into a Gold table, tagged with the analysis window."""
    con.execute(f"""
        INSERT INTO lake.main.{table} BY NAME
        SELECT getvariable('gold_start') AS period_start, getvariable('gold_end') AS period_end, result.*
        FROM ({query}) result
    """)


def months(dates):
    """(first, last) loaded night of every month of the window: the nightly steps go one month at a time."""
    chunks = {}
    for day in dates:
        first, last = chunks.get((day.year, day.month), (day, day))
        chunks[(day.year, day.month)] = (min(first, day), max(last, day))
    return list(chunks.values())


def zone_calendar(con, dates):
    """The five levels, and the calendar labels and periods of every Spanish zone and night of the window."""
    # zone_levels (common.gold_rules) has the three MITMA levels. Provinces and
    # communities group the same districts; 49 uninhabited communal lands have
    # no province and nobody living or sleeping there, so they are left out.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE floating_levels AS
        SELECT * FROM zone_levels
        UNION ALL
        SELECT l.zone_level, z.district_id, l.zone_id, z.province_code, z.ccaa_code
        FROM zone_levels z
        CROSS JOIN LATERAL (VALUES ('provincias', z.province_code), ('comunidades', z.ccaa_code)) l(zone_level, zone_id)
        WHERE z.zone_level = 'distritos' AND z.province_code IS NOT NULL
    """)
    # Every municipality, GAU and province lies in one province and community.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE zone_info AS
        SELECT l.zone_level, l.zone_id, max(l.province_code) AS province_code, max(l.ccaa_code) AS ccaa_code,
               sum(coalesce(m.population, 0)) AS ine_population
        FROM floating_levels l LEFT JOIN lake.main.silver_zone_metrics m ON m.zone_id = l.district_id
        GROUP BY ALL
    """)
    con.execute("CREATE OR REPLACE TEMP TABLE window_nights (date DATE)")
    con.executemany("INSERT INTO window_nights VALUES (?)", [[day] for day in dates])
    # Each night belongs to four periods: its season of that year, its season
    # over all years, its calendar year and the whole window.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE night_periods AS
        WITH labelled AS (
            SELECT date,
                   CASE WHEN month(date) IN (12, 1, 2) THEN 'winter' WHEN month(date) IN (3, 4, 5) THEN 'spring'
                        WHEN month(date) IN (6, 7, 8) THEN 'summer' ELSE 'autumn' END AS season,
                   CASE WHEN month(date) = 12 THEN format('{}/{}', year(date), year(date) + 1)
                        WHEN month(date) IN (1, 2) THEN format('{}/{}', year(date) - 1, year(date))
                        ELSE year(date)::VARCHAR END AS season_year
            FROM window_nights
        )
        SELECT date, p.season, p.season_year, l.season AS night_season, l.season_year AS night_season_year
        FROM labelled l
        CROSS JOIN LATERAL (VALUES (l.season, l.season_year), (l.season, 'all'),
                                   ('year', year(l.date)::VARCHAR), ('year', 'all')) p(season, season_year)
    """)
    # The zone's regional holidays count, as for the origins of BQ1.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE zone_calendar AS
        SELECT z.zone_level, z.zone_id, d.date,
               calendar_type(d.date, h.ccaa_code IS NOT NULL) AS day_type, lower(dayname(d.date)) AS day_of_week,
               week_pattern(d.date, h.ccaa_code IS NOT NULL) AS week_pattern
        FROM zone_info z CROSS JOIN window_nights d
        LEFT JOIN lake.main.silver_holidays h ON h.ccaa_code = z.ccaa_code AND h.date = d.date
    """)


def nightly_presence(con, chunks):
    """Residents, people present, residents at home, visitors and residents away per zone and night."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE nightly_totals (
            zone_level VARCHAR, zone_id VARCHAR, date DATE, residents DOUBLE, people_present DOUBLE,
            residents_home DOUBLE, published_residents DOUBLE, published_present DOUBLE, missing_home_share DOUBLE)
    """)
    for first, last in chunks:
        con.execute("""
            INSERT INTO nightly_totals
            WITH missing_home AS (
                -- Districts with residents that night but no residents-at-home row.
                SELECT date, residence_district_id AS district_id
                FROM lake.main.silver_fact_overnight
                WHERE date BETWEEN ? AND ? AND date IN (SELECT date FROM window_nights)
                GROUP BY ALL HAVING count(*) FILTER (WHERE residence_district_id = overnight_zone_id) = 0
            ), sides AS (
                -- Each overnight row counts once for the residence zone and once for the overnight zone.
                -- A foreign overnight zone has no match: those people are residents away.
                -- published: both districts of the row have their at-home row that night.
                SELECT r.zone_level, n.date, r.zone_id AS residence_zone, o.zone_id AS overnight_zone, n.people,
                       mr.district_id IS NULL AND mo.district_id IS NULL AS published
                FROM lake.main.silver_fact_overnight n
                JOIN floating_levels r ON r.district_id = n.residence_district_id
                LEFT JOIN floating_levels o ON o.district_id = n.overnight_zone_id AND o.zone_level = r.zone_level
                LEFT JOIN missing_home mr ON mr.date = n.date AND mr.district_id = n.residence_district_id
                LEFT JOIN missing_home mo ON mo.date = n.date AND mo.district_id = n.overnight_zone_id
                WHERE n.date BETWEEN ? AND ? AND n.date IN (SELECT date FROM window_nights)
            ), totals AS (
                SELECT zone_level, date, s.zone_id,
                       coalesce(sum(people) FILTER (WHERE s.side = 'residence'), 0) AS residents,
                       coalesce(sum(people) FILTER (WHERE s.side = 'overnight'), 0) AS people_present,
                       coalesce(sum(people) FILTER (WHERE s.side = 'residence' AND residence_zone = overnight_zone), 0)
                           AS residents_home,
                       coalesce(sum(people) FILTER (WHERE s.side = 'residence' AND published), 0) AS published_residents,
                       coalesce(sum(people) FILTER (WHERE s.side = 'overnight' AND published), 0) AS published_present
                FROM sides
                CROSS JOIN LATERAL (VALUES ('residence', residence_zone), ('overnight', overnight_zone)) s(side, zone_id)
                WHERE s.zone_id IS NOT NULL
                GROUP BY ALL
            ), missing_share AS (
                -- Share of the zone's INE population in those districts; 1 for a zone without INE population.
                SELECT l.zone_level, l.zone_id, m.date,
                       CASE WHEN any_value(z.ine_population) > 0
                            THEN coalesce(sum(p.population), 0) / any_value(z.ine_population) ELSE 1 END
                           AS missing_home_share
                FROM missing_home m
                JOIN floating_levels l USING (district_id)
                JOIN zone_info z USING (zone_level, zone_id)
                LEFT JOIN lake.main.silver_zone_metrics p ON p.zone_id = m.district_id
                GROUP BY ALL
            )
            SELECT zone_level, zone_id, date, t.residents, t.people_present, t.residents_home,
                   t.published_residents, t.published_present, coalesce(m.missing_home_share, 0)
            FROM totals t LEFT JOIN missing_share m USING (zone_level, zone_id, date)
        """, [first, last, first, last])
    # The ratio leaves out the districts without their at-home row, on both sides: a
    # zone made only of such districts has no ratio, a province barely changes.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE floating AS
        SELECT t.zone_level, t.zone_id, t.date, c.day_type, c.day_of_week, c.week_pattern,
               p.night_season AS season, p.night_season_year AS season_year,
               residents, people_present, residents_home,
               people_present - residents_home AS visitors, residents - residents_home AS residents_away,
               people_present - residents AS net_floating_people, missing_home_share,
               published_present / nullif(published_residents, 0) AS presence_ratio,
               published_residents, published_present
        FROM nightly_totals t
        JOIN zone_calendar c USING (zone_level, zone_id, date)
        JOIN (SELECT DISTINCT date, night_season, night_season_year FROM night_periods) p USING (date)
    """)
    publish(con, "gold_floating_population",
            "SELECT * EXCLUDE (week_pattern, published_residents, published_present) FROM floating")


def floating_patterns(con):
    """Averages per zone, period and night pattern. A night without a row counts as zero people."""
    # One level at a time: the median keeps every nightly ratio in memory.
    for level in LEVELS:
        publish(con, "gold_floating_patterns", f"""
            WITH labelled AS (
                SELECT c.zone_level, c.zone_id, c.date, p.season, p.season_year, b.pattern_basis, b.pattern,
                       f.residents, f.people_present, f.visitors, f.residents_away, f.presence_ratio,
                       f.published_residents, f.published_present
                FROM zone_calendar c
                SEMI JOIN floating z USING (zone_level, zone_id)
                JOIN night_periods p USING (date)
                LEFT JOIN floating f USING (zone_level, zone_id, date)
                CROSS JOIN LATERAL (VALUES ('calendar', c.day_type), ('day_of_week', c.week_pattern)) b(pattern_basis, pattern)
                WHERE c.zone_level = '{level}'
            )
            SELECT zone_level, zone_id, season, season_year, pattern_basis, pattern,
                   count(*) AS nights, count(presence_ratio) AS ratio_nights,
                   coalesce(sum(residents), 0) / count(*) AS avg_residents,
                   coalesce(sum(people_present), 0) / count(*) AS avg_people_present,
                   coalesce(sum(visitors), 0) / count(*) AS avg_visitors,
                   coalesce(sum(residents_away), 0) / count(*) AS avg_residents_away,
                   -- As the nightly ratio: only districts with their at-home row.
                   sum(published_present) / nullif(sum(published_residents), 0) AS presence_ratio,
                   median(presence_ratio) AS median_presence_ratio,
                   max(presence_ratio) AS max_presence_ratio,
                   arg_max(date, presence_ratio) AS peak_date
            FROM labelled GROUP BY ALL
        """)


def people_flows(con, chunks):
    """Visitors of each zone by province of residence, and residents away by province where they slept."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE flow_sums (
            zone_level VARCHAR, zone_id VARCHAR, day_type VARCHAR, night_season VARCHAR, night_season_year VARCHAR,
            year INTEGER, direction VARCHAR, province_code VARCHAR, ccaa_code VARCHAR, people DOUBLE)
    """)
    # One month and level at a time: a month of stays at all levels spilled 13 GB to disk.
    for (first, last), level in [(chunk, level) for chunk in chunks for level in LEVELS]:
        con.execute("""
            INSERT INTO flow_sums
            WITH residence AS MATERIALIZED (
                -- Joining the residence side first: with both sides at once, DuckDB paired
                -- every zone with every other zone of its level and ran out of memory.
                SELECT n.date, n.overnight_zone_id, r.zone_level, r.zone_id AS residence_zone,
                       r.province_code, r.ccaa_code, n.people
                FROM lake.main.silver_fact_overnight n
                JOIN floating_levels r ON r.district_id = n.residence_district_id AND r.zone_level = ?
                WHERE n.date BETWEEN ? AND ? AND n.date IN (SELECT date FROM window_nights)
            ), stays AS (
                -- Each stay away from the residence zone is inbound for the zone where people
                -- slept (by province of residence) and outbound for the residence zone.
                SELECT n.zone_level, n.date, s.zone_id, s.direction, s.province_code, s.ccaa_code, sum(n.people) AS people
                FROM residence n
                JOIN floating_levels o ON o.district_id = n.overnight_zone_id AND o.zone_level = n.zone_level
                CROSS JOIN LATERAL (VALUES ('inbound', o.zone_id, n.province_code, n.ccaa_code),
                                           ('outbound', n.residence_zone, o.province_code, o.ccaa_code))
                    s(direction, zone_id, province_code, ccaa_code)
                WHERE n.residence_zone <> o.zone_id
                GROUP BY ALL
            )
            SELECT s.zone_level, s.zone_id, c.day_type, p.night_season, p.night_season_year, year(s.date),
                   s.direction, s.province_code, s.ccaa_code, sum(s.people)
            FROM stays s
            JOIN zone_calendar c USING (zone_level, zone_id, date)
            JOIN (SELECT DISTINCT date, night_season, night_season_year FROM night_periods) p USING (date)
            GROUP BY ALL
        """, [level, first, last])
    publish(con, "gold_floating_flows", """
        WITH periods AS (
            -- The four periods of each season and year, as in night_periods.
            SELECT f.zone_level, f.zone_id, f.day_type, p.season, p.season_year, f.direction,
                   f.province_code, f.ccaa_code, sum(f.people) AS people
            FROM flow_sums f
            CROSS JOIN LATERAL (VALUES (f.night_season, f.night_season_year), (f.night_season, 'all'),
                                       ('year', f.year::VARCHAR), ('year', 'all')) p(season, season_year)
            GROUP BY ALL
        ), nights AS (
            SELECT c.zone_level, c.zone_id, c.day_type, p.season, p.season_year, count(*) AS nights
            FROM zone_calendar c JOIN night_periods p USING (date) GROUP BY ALL
        )
        SELECT f.zone_level, f.zone_id, f.season, f.season_year, f.day_type, f.direction, f.province_code,
               CASE WHEN f.province_code = z.province_code THEN 'same_province'
                    WHEN f.ccaa_code = z.ccaa_code THEN 'same_community'
                    ELSE 'other_community' END AS flow_scope,
               f.people / n.nights AS avg_people,
               f.people / sum(f.people) OVER (PARTITION BY f.zone_level, f.zone_id, f.season, f.season_year,
                                                           f.day_type, f.direction) AS people_share
        FROM periods f
        JOIN zone_info z USING (zone_level, zone_id)
        JOIN nights n USING (zone_level, zone_id, day_type, season, season_year)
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
                -- Origin side first, for the same reason as in people_flows.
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
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE daytime AS
        WITH grid AS (
            SELECT c.zone_level, c.zone_id, c.date, c.day_type, coalesce(f.people_present, 0) AS night_people,
                   h.hour_of_day
            FROM zone_calendar c LEFT JOIN floating f USING (zone_level, zone_id, date)
            CROSS JOIN (SELECT range AS hour_of_day FROM range(24)) h
            WHERE c.zone_level IN {MITMA_LEVELS}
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
    WHERE n.date IN (SELECT date FROM window_nights)
    GROUP BY ALL
), levels(zone_level) AS (SELECT unnest({list(LEVELS)})),
nightly AS (
    SELECT zone_level, date, sum(residents) AS residents, sum(people_present) AS present
    FROM {gold('gold_floating_population')} GROUP BY ALL
), period_nights AS (
    SELECT season, season_year, count(*) AS nights FROM night_periods GROUP BY ALL
), period_present AS (
    SELECT n.zone_level, p.season, p.season_year, sum(n.present) AS present
    FROM nightly n JOIN night_periods p USING (date) GROUP BY ALL
), pattern_totals AS (
    SELECT zone_level, season, season_year, pattern_basis,
           sum(avg_people_present * nights) AS present, sum(nights) AS nights
    FROM {gold('gold_floating_patterns')} GROUP BY ALL
), flow_totals AS (
    SELECT zone_level, zone_id, season, season_year, day_type, direction,
           sum(avg_people) AS people, sum(people_share) AS shares
    FROM {gold('gold_floating_flows')} GROUP BY ALL
), hourly_totals AS (
    SELECT zone_level, date, hour_of_day, sum(people_present) AS present, sum(night_people) AS night
    FROM daytime GROUP BY ALL
), categories(domain, value) AS (
    {enum_values('gold_floating_population', 'zone_level', 'day_type', 'day_of_week', 'season')}
    UNION ALL {enum_values('gold_floating_patterns', 'zone_level', 'season', 'pattern_basis')}
    UNION ALL {enum_values('gold_floating_flows', 'zone_level', 'season', 'day_type', 'direction', 'flow_scope')}
    UNION ALL {enum_values('gold_daytime_presence', 'zone_level', 'day_type')}
), domains(domain, value) AS (
    SELECT 'zone_level', unnest(enum_range(NULL::zone_level))::VARCHAR
    UNION ALL SELECT 'season', unnest(enum_range(NULL::season))::VARCHAR
    UNION ALL SELECT 'pattern_basis', unnest(enum_range(NULL::pattern_basis))::VARCHAR
    UNION ALL SELECT 'day_type', unnest(enum_range(NULL::day_type))::VARCHAR
    UNION ALL SELECT 'day_of_week', unnest(enum_range(NULL::day_of_week))::VARCHAR
    UNION ALL SELECT 'direction', unnest(enum_range(NULL::flow_direction))::VARCHAR
    UNION ALL SELECT 'flow_scope', unnest(enum_range(NULL::flow_scope))::VARCHAR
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
   OR presence_ratio < 0 OR missing_home_share NOT BETWEEN 0 AND 1 + 1e-9
UNION ALL
SELECT 'The ratio leaves out under 1 % of the residents of a level on every night', count(*)
FROM (
    SELECT zone_level, date, sum(published_residents) AS published, sum(residents) AS residents,
           bool_and(published_residents <= residents + 1e-6 AND published_present <= people_present + 1e-6) AS within
    FROM floating GROUP BY ALL
) WHERE published < 0.99 * residents OR NOT within
UNION ALL
SELECT 'Patterns cover every night of each zone and period and keep the people present', count(*)
FROM pattern_totals t
JOIN period_nights n USING (season, season_year)
LEFT JOIN period_present p USING (zone_level, season, season_year)
WHERE t.nights <> n.nights * (SELECT count(DISTINCT zone_id) FROM {gold('gold_floating_population')} f
                              WHERE f.zone_level = t.zone_level)
   OR abs(t.present - p.present) > p.present * 1e-9
UNION ALL
SELECT 'Inbound flows add up to the visitors of each zone, period and night type, and shares to 1', count(*)
FROM flow_totals f
LEFT JOIN {gold('gold_floating_patterns')} p ON p.zone_level = f.zone_level AND p.zone_id = f.zone_id
     AND p.season = f.season AND p.season_year = f.season_year
     AND p.pattern_basis = 'calendar' AND p.pattern = f.day_type::VARCHAR
WHERE p.zone_id IS NULL OR abs(f.shares - 1) > 1e-9
   OR (f.direction = 'inbound' AND abs(f.people - p.avg_visitors) > greatest(1e-6, p.avg_visitors * 1e-9))
   OR (f.direction = 'outbound' AND f.people > p.avg_residents_away + greatest(1e-6, p.avg_residents_away * 1e-9))
UNION ALL
SELECT 'Every stay away is inbound for one zone and outbound for another', count(*)
FROM (
    -- Per period, not per night type: each end of a stay uses its own zone's holidays.
    SELECT f.zone_level, f.season, f.season_year,
           sum(f.people * p.nights) FILTER (WHERE f.direction = 'inbound') AS inbound,
           sum(f.people * p.nights) FILTER (WHERE f.direction = 'outbound') AS outbound
    FROM flow_totals f
    JOIN {gold('gold_floating_patterns')} p ON p.zone_level = f.zone_level AND p.zone_id = f.zone_id
         AND p.season = f.season AND p.season_year = f.season_year
         AND p.pattern_basis = 'calendar' AND p.pattern = f.day_type::VARCHAR
    GROUP BY ALL
) WHERE abs(inbound - outbound) > inbound * 1e-9
UNION ALL
SELECT 'Domestic trips move people between zones without creating or losing anyone', count(*)
FROM hourly_totals WHERE abs(present - night) > greatest(1e-6, night * 1e-9)
UNION ALL
SELECT 'Categorical columns stay in their ENUM domains', count(*)
FROM (SELECT DISTINCT * FROM categories) ANTI JOIN domains USING (domain, value)
"""


def main():
    args = window_arguments(__doc__, ("--allow-missing-days", "Leave out the nights that are not loaded in Silver"))
    window = days(args.start, args.end)
    con = connect(args.lake_dir)
    con.execute("SET VARIABLE gold_start = ?::DATE", [args.start])
    con.execute("SET VARIABLE gold_end = ?::DATE", [args.end])

    # A night needs its overnight stays and the trips of that day in Silver.
    loaded = [row[0] for row in con.execute("""
        SELECT observation_date FROM lake.main.mobility_loads
        WHERE layer = 'silver' AND observation_date BETWEEN ? AND ?
        GROUP BY ALL HAVING count(DISTINCT dataset) = 2 ORDER BY 1
    """, [args.start, args.end]).fetchall()]
    missing = sorted(set(window) - set(loaded))
    if missing and not args.allow_missing_days:
        raise SystemExit(f"Gold needs trips and overnight stays for every day of the window in Silver; "
                         f"{len(missing)} of {len(window)} days are missing ({', '.join(map(str, missing[:5]))}). "
                         "Run scripts/bronze_to_silver.py first, or pass --allow-missing-days.")
    if not loaded:
        raise SystemExit("No day of the window is loaded in Silver.")
    for day in missing:
        print(f"  MISSING {day}: left out of the averages", flush=True)
    dates = loaded

    con.begin()
    for table in TABLES:
        con.execute(f"DELETE FROM lake.main.{table} WHERE period_start = ? AND period_end = ?", [args.start, args.end])
    gold_rules(con)
    zone_calendar(con, dates)
    chunks = months(dates)
    print(f"Floating population per zone and night, {len(dates)} nights in {len(chunks)} months", flush=True)
    nightly_presence(con, chunks)
    floating_patterns(con)
    print("Flows of visitors and residents away", flush=True)
    people_flows(con, chunks)
    print(f"Daytime presence from the trips of {len(dates)} days", flush=True)
    daytime_presence(con, dates)
    run_checks(con, "Gold floating population", CHECKS)
    con.commit()
    print(f"Gold floating population committed for {args.start} to {args.end}")


if __name__ == "__main__":
    main()
