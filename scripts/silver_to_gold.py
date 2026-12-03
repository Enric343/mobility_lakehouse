"""Step 5 · Build the Gold tables of the typical day (BQ1) and overnight presence, check them and commit.

    python scripts/silver_to_gold.py [start] [end] [--lake-dir DIR]

Gold is built for an analysis window (the sample week by default) at the three
MITMA levels: districts, municipalities and GAU. Every row carries
period_start and period_end; rebuilding a window replaces its rows in one
transaction. Gold covers trips within Spain only (ADR 009).

Typical day (ADR 010). Days are grouped three ways ("pattern bases"):
- calendar: weekday, weekend or holiday (regional holiday of the origin);
- day_of_week: monday … sunday, with holidays as their own pattern;
- cluster: two k-means groups of days with a similar hourly profile.
For each basis Gold stores the OD matrix per hour and per time band (mean,
median and quartiles over the days of the pattern; a day without a published
flow counts as zero, ADR 006), the network hourly profile, the daily
labels and the average daily trips per origin.
"""

import numpy as np
from sklearn.cluster import KMeans
from threadpoolctl import threadpool_limits

from common import connect, days, run_checks, window_arguments


TABLES = ("gold_typical_day_patterns", "gold_time_band_patterns", "gold_day_assignments", "gold_hourly_demand",
          "gold_origin_demand", "gold_overnight_presence")


def publish(con, table, query):
    """Insert the rows of a query into a Gold table, tagged with the analysis window."""
    con.execute(f"""
        INSERT INTO lake.main.{table} BY NAME
        SELECT getvariable('gold_start') AS period_start, getvariable('gold_end') AS period_end, result.*
        FROM ({query}) result
    """)


def calendar_rules(con):
    """Day types, day-of-week patterns, time bands and the zones of each level."""
    con.execute("""
        CREATE OR REPLACE TEMP MACRO calendar_type(day, is_holiday) AS
            CASE WHEN is_holiday THEN 'holiday' WHEN isodow(day) IN (6, 7) THEN 'weekend' ELSE 'weekday' END;
        -- A holiday is its own pattern, whatever weekday it falls on.
        CREATE OR REPLACE TEMP MACRO week_pattern(day, is_holiday) AS
            CASE WHEN is_holiday THEN 'holiday' ELSE lower(dayname(day)) END;
        -- Bands taken from the weekday network profile, with the Spanish lunch peak.
        CREATE OR REPLACE TEMP MACRO hour_band(hour) AS
            CASE WHEN hour BETWEEN 7 AND 9 THEN 'morning_peak'
                 WHEN hour BETWEEN 10 AND 12 THEN 'interpeak'
                 WHEN hour BETWEEN 13 AND 15 THEN 'midday_peak'
                 WHEN hour BETWEEN 16 AND 20 THEN 'evening_peak'
                 ELSE 'night' END;
    """)
    # Each Spanish district once per level, with the ID of the zone that contains
    # it. Foreign zones and 'externo' are left out here, so every Gold result
    # drops trips with a foreign end (ADR 009).
    con.execute("""
        CREATE OR REPLACE TEMP TABLE zone_levels AS
        SELECT l.zone_level, z.zone_id AS district_id, l.zone_id, z.ccaa_code
        FROM lake.main.silver_dim_zone z
        CROSS JOIN LATERAL (VALUES ('distritos', z.zone_id), ('municipios', z.municipality_id),
                                   ('GAU', z.gau_id)) l(zone_level, zone_id)
        WHERE NOT z.is_foreign
    """)


# ---------------------------------------------------------------------------
# Network profile and day labels (one row per day)
# ---------------------------------------------------------------------------

def network_days(con, level):
    """Domestic trips per day and hour, and each day's calendar labels.

    Every level groups the same domestic trips, so the network profile is the
    same at the three levels; it is labelled with the level for the clustering.
    """
    con.execute("""
        CREATE OR REPLACE TEMP TABLE daily_profiles AS
        SELECT ? AS zone_level, t.trip_datetime::DATE AS date, hour(t.trip_datetime) AS hour_of_day,
               sum(t.trips) AS trips
        FROM lake.main.silver_fact_trips t
        JOIN zone_levels o ON o.zone_level = 'distritos' AND o.district_id = t.origin_zone_id
        JOIN zone_levels d ON d.zone_level = 'distritos' AND d.district_id = t.destination_zone_id
        WHERE t.trip_datetime >= getvariable('gold_start')::TIMESTAMP
          AND t.trip_datetime < getvariable('gold_end')::TIMESTAMP + INTERVAL 1 DAY
        GROUP BY ALL
    """, [level])
    # The network uses national holidays: dates observed by all 19 communities.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE daily_demand AS
        WITH national_holidays AS (
            SELECT date FROM lake.main.silver_holidays GROUP BY date
            HAVING count(DISTINCT ccaa_code) = (SELECT count(*) FROM lake.main.silver_dim_ccaa)
        )
        SELECT zone_level, p.date, calendar_type(p.date, h.date IS NOT NULL) AS day_type,
               lower(dayname(p.date)) AS day_of_week, sum(trips) AS total_trips,
               first(hour_of_day ORDER BY trips DESC, hour_of_day) AS peak_hour
        FROM daily_profiles p LEFT JOIN national_holidays h USING (date)
        GROUP BY ALL
    """)


def cluster_days(con, dates):
    """K-means with two groups on each day's 24 hourly shares of trips -> temp table daily_labels."""
    profiles = con.execute("SELECT date, hour_of_day, trips FROM daily_profiles").fetchall()
    if sorted({day for day, _, _ in profiles}) != dates:
        raise SystemExit("Clustering needs published trips for every day of the window")
    position = {day: number for number, day in enumerate(dates)}
    hourly = np.zeros((len(dates), 24))
    for day, hour, trips in profiles:
        hourly[position[day], hour] = trips
    # MITMA publishes 23 hours on the spring daylight-saving day (no 02:00 on
    # 2023-03-26): that hour counts as zero. Any other missing hour stops the build.
    hours_per_day = np.bincount([position[day] for day, _, _ in profiles], minlength=len(dates))
    if (hours_per_day < 23).any() or (hourly.sum(axis=1) <= 0).any():
        raise SystemExit("Clustering needs at least 23 published hours with trips for every day")
    totals = hourly.sum(axis=1)
    shares = hourly / totals[:, None]
    with threadpool_limits(limits=1):
        labels = KMeans(n_clusters=2, random_state=0, n_init=20).fit_predict(shares)
    if len(set(labels)) != 2:
        raise SystemExit("The window does not contain two distinct hourly patterns")
    # Cluster 1 is the group with the lower mean daily volume.
    order = sorted(set(labels), key=lambda label: totals[labels == label].mean())
    cluster_id = {label: number for number, label in enumerate(order, start=1)}

    demand = con.execute("""
        SELECT zone_level, date, day_type, day_of_week, total_trips, peak_hour FROM daily_demand ORDER BY date
    """).fetchdf()
    demand["cluster_id"] = [cluster_id[label] for label in labels]
    con.execute("CREATE OR REPLACE TEMP TABLE daily_labels AS SELECT * REPLACE (date::DATE AS date) FROM demand")


# ---------------------------------------------------------------------------
# OD matrices (one row per pattern, OD pair and hour or band)
# ---------------------------------------------------------------------------

def origin_calendar(con, level):
    """Calendar labels of every origin and day: the origin's regional holidays count."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE origin_calendar AS
        WITH window_days AS (
            SELECT unnest(generate_series(getvariable('gold_start'), getvariable('gold_end'), INTERVAL 1 DAY))::DATE AS date
        ), origins AS (
            -- Every municipality and GAU lies in one province, so its districts share one community.
            SELECT zone_level, zone_id AS origin_zone_id, max(ccaa_code) AS ccaa_code
            FROM zone_levels WHERE zone_level = ? GROUP BY ALL
        ), labelled AS (
            SELECT o.zone_level, o.origin_zone_id, d.date,
                   calendar_type(d.date, h.ccaa_code IS NOT NULL) AS day_type,
                   week_pattern(d.date, h.ccaa_code IS NOT NULL) AS week_pattern
            FROM origins o CROSS JOIN window_days d
            LEFT JOIN lake.main.silver_holidays h ON h.ccaa_code = o.ccaa_code AND h.date = d.date
        )
        -- Days of each pattern in the window, with or without a published flow.
        SELECT *, count(*) OVER (PARTITION BY origin_zone_id, day_type) AS pattern_days,
                  count(*) OVER (PARTITION BY origin_zone_id, week_pattern) AS week_pattern_days
        FROM labelled
    """, [level])


def bucket_od(con, level, bucket, buckets):
    """Daily OD-hour trips of one group (hash bucket) of origins.

    The full OD table of a long window at district level does not fit in 4 GB
    and spilled tens of GB to disk. Every result below depends on its origin
    only, so processing the origins in buckets gives the same rows.
    """
    con.execute("""
        CREATE OR REPLACE TEMP TABLE bucket_od AS
        SELECT o.zone_level, t.trip_datetime::DATE AS date, hour(t.trip_datetime) AS hour_of_day,
               o.zone_id AS origin_zone_id, d.zone_id AS destination_zone_id, sum(t.trips) AS trips
        FROM lake.main.silver_fact_trips t
        JOIN zone_levels o ON o.zone_level = $level AND o.district_id = t.origin_zone_id
        JOIN zone_levels d ON d.zone_level = $level AND d.district_id = t.destination_zone_id
        WHERE t.trip_datetime >= getvariable('gold_start')::TIMESTAMP
          AND t.trip_datetime < getvariable('gold_end')::TIMESTAMP + INTERVAL 1 DAY
          AND hash(o.zone_id) % $buckets = $bucket
        GROUP BY ALL
    """, {"level": level, "bucket": bucket, "buckets": buckets})


# Mean, median and quartiles over all pattern_days of each OD pair and slot.
# A day without a published flow counts as zero (ADR 006), but it has no row,
# so quantile_cont over the rows would skip it. The values are ranked and the
# missing days are counted as zeros at the start of the sorted list; each
# quartile interpolates between sorted positions floor(q * (pattern_days - 1))
# and the next one, like quantile_cont.
TYPICAL_DAY = """
WITH ranked AS (
    SELECT *,
           row_number() OVER (PARTITION BY zone_level, pattern_basis, day_type, slot, origin_zone_id,
                              destination_zone_id ORDER BY trips) AS day_rank,
           count(*) OVER (PARTITION BY zone_level, pattern_basis, day_type, slot, origin_zone_id,
                          destination_zone_id) AS observed_days
    FROM pattern_slots
), positions AS (
    SELECT *, 0.25 * (pattern_days - 1) AS pos25, 0.5 * (pattern_days - 1) AS pos50,
              0.75 * (pattern_days - 1) AS pos75,
              1 - pattern_days + observed_days AS rank_offset  -- rank of a value = position - zero days + 1
    FROM ranked
), bounds AS (
    SELECT zone_level, pattern_basis, day_type, slot, origin_zone_id, destination_zone_id,
           sum(trips) AS total_trips, any_value(observed_days) AS observed_days, any_value(pattern_days) AS pattern_days,
           any_value(pos25 - floor(pos25)) AS f25, any_value(pos50 - floor(pos50)) AS f50,
           any_value(pos75 - floor(pos75)) AS f75,
           coalesce(max(trips) FILTER (WHERE day_rank = floor(pos25) + rank_offset), 0) AS low25,
           coalesce(max(trips) FILTER (WHERE day_rank = floor(pos25) + rank_offset + 1), 0) AS high25,
           coalesce(max(trips) FILTER (WHERE day_rank = floor(pos50) + rank_offset), 0) AS low50,
           coalesce(max(trips) FILTER (WHERE day_rank = floor(pos50) + rank_offset + 1), 0) AS high50,
           coalesce(max(trips) FILTER (WHERE day_rank = floor(pos75) + rank_offset), 0) AS low75,
           coalesce(max(trips) FILTER (WHERE day_rank = floor(pos75) + rank_offset + 1), 0) AS high75
    FROM positions
    GROUP BY zone_level, pattern_basis, day_type, slot, origin_zone_id, destination_zone_id
)
SELECT zone_level, pattern_basis, day_type, slot, origin_zone_id, destination_zone_id,
       total_trips / pattern_days AS avg_trips,
       low50 + f50 * (high50 - low50) AS median_trips,
       low25 + f25 * (high25 - low25) AS p25_trips,
       low75 + f75 * (high75 - low75) AS p75_trips,
       observed_days, pattern_days
FROM bounds
"""


def publish_patterns(con):
    """Typical day of the rows in the view patterned_od, per hour and per time band."""
    con.execute("CREATE OR REPLACE TEMP VIEW pattern_slots AS SELECT * EXCLUDE (hour_of_day), hour_of_day AS slot FROM patterned_od")
    publish(con, "gold_typical_day_patterns", f"""
        SELECT * RENAME (slot AS hour_of_day, avg_trips AS avg_hourly_trips, median_trips AS median_hourly_trips,
                         p25_trips AS p25_hourly_trips, p75_trips AS p75_hourly_trips)
        FROM ({TYPICAL_DAY})
    """)
    # The band totals are stored first: feeding one aggregation into the
    # next in a single statement ran out of memory at district level.
    con.execute("DROP VIEW pattern_slots")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE pattern_slots AS
        SELECT zone_level, pattern_basis, day_type, pattern_days, date, origin_zone_id, destination_zone_id,
               hour_band(hour_of_day) AS slot, sum(trips) AS trips
        FROM patterned_od GROUP BY ALL
    """)
    publish(con, "gold_time_band_patterns", f"SELECT * RENAME (slot AS time_band) FROM ({TYPICAL_DAY})")
    con.execute("DROP TABLE pattern_slots")


def od_patterns(con, level, buckets):
    origin_calendar(con, level)
    for bucket in range(buckets):
        bucket_od(con, level, bucket, buckets)
        con.execute("""
            CREATE OR REPLACE TEMP VIEW classified_od AS
            SELECT od.*, c.day_type, c.pattern_days, c.week_pattern, c.week_pattern_days
            FROM bucket_od od JOIN origin_calendar c USING (zone_level, origin_zone_id, date)
        """)
        for basis, pattern, pattern_days in (("calendar", "day_type", "pattern_days"),
                                             ("day_of_week", "week_pattern", "week_pattern_days")):
            con.execute(f"""
                CREATE OR REPLACE TEMP VIEW patterned_od AS
                SELECT zone_level, date, hour_of_day, origin_zone_id, destination_zone_id, trips,
                       '{basis}' AS pattern_basis, {pattern} AS day_type, {pattern_days} AS pattern_days
                FROM classified_od
            """)
            publish_patterns(con)
        con.execute("""
            CREATE OR REPLACE TEMP VIEW patterned_od AS
            WITH clusters AS (
                SELECT zone_level, date, 'cluster_' || cluster_id AS day_type,
                       count(*) OVER (PARTITION BY cluster_id) AS pattern_days
                FROM daily_labels
            )
            SELECT od.*, 'cluster' AS pattern_basis, c.day_type, c.pattern_days
            FROM bucket_od od JOIN clusters c USING (zone_level, date)
        """)
        publish_patterns(con)
        # Average daily trips of each origin by calendar type.
        publish(con, "gold_origin_demand", """
            WITH origin_days AS (
                SELECT zone_level, origin_zone_id, date, day_type, sum(trips) AS trips
                FROM classified_od GROUP BY ALL
            )
            SELECT zone_level, origin_zone_id, day_type, avg(trips) AS avg_daily_trips, count(*) AS observed_days
            FROM origin_days GROUP BY ALL
        """)


def network_results(con):
    publish(con, "gold_day_assignments", "SELECT * FROM daily_labels")
    # Network hourly profile per pattern. Network days use national holidays only.
    publish(con, "gold_hourly_demand", """
        SELECT zone_level, pattern_basis, pattern, hour_of_day,
               avg(trips) AS avg_hourly_trips, count(*) AS observed_days
        FROM daily_profiles JOIN daily_labels USING (zone_level, date)
        CROSS JOIN LATERAL (VALUES
            ('calendar', day_type),
            ('day_of_week', CASE WHEN day_type = 'holiday' THEN 'holiday' ELSE day_of_week END),
            ('cluster', 'cluster_' || cluster_id)
        ) labels(pattern_basis, pattern)
        GROUP BY ALL
    """)


def overnight_presence(con):
    """People staying overnight in each Spanish district versus people living there (BQ3 prototype)."""
    publish(con, "gold_overnight_presence", """
        WITH spanish AS (SELECT zone_id FROM lake.main.silver_dim_zone WHERE NOT is_foreign),
        nights AS (
            SELECT * FROM lake.main.silver_fact_overnight
            WHERE date BETWEEN getvariable('gold_start') AND getvariable('gold_end')
        ), present AS (
            SELECT date, overnight_zone_id AS district_id, sum(people) AS people FROM nights GROUP BY ALL
        ), residents AS (
            SELECT date, residence_district_id AS district_id, sum(people) AS people FROM nights GROUP BY ALL
        )
        SELECT date, district_id, coalesce(p.people, 0) AS people_present,
               coalesce(r.people, 0) AS people_by_residence,
               coalesce(p.people, 0) - coalesce(r.people, 0) AS net_overnight_people
        FROM present p FULL JOIN residents r USING (date, district_id)
        WHERE district_id IN (SELECT zone_id FROM spanish)
    """)


def enum_values(table, *columns):
    """(column, value) rows of the window, to compare with the ENUM domains."""
    window = "period_start = getvariable('gold_start') AND period_end = getvariable('gold_end')"
    return " UNION ALL ".join(f"SELECT '{column}', {column}::VARCHAR FROM lake.main.{table} WHERE {window}"
                              for column in columns)


CHECKS = f"""
WITH domestic AS (
    -- Silver trips between Spanish zones per day: every level must keep this total.
    SELECT t.trip_datetime::DATE AS date, sum(t.trips) AS trips
    FROM lake.main.silver_fact_trips t
    JOIN lake.main.silver_dim_zone o ON o.zone_id = t.origin_zone_id AND NOT o.is_foreign
    JOIN lake.main.silver_dim_zone d ON d.zone_id = t.destination_zone_id AND NOT d.is_foreign
    WHERE t.trip_datetime >= getvariable('gold_start')::TIMESTAMP
      AND t.trip_datetime < getvariable('gold_end')::TIMESTAMP + INTERVAL 1 DAY
    GROUP BY ALL
), expected AS (
    SELECT l.zone_level, b.pattern_basis, sum(trips) AS trips
    FROM domestic
    CROSS JOIN (VALUES ('distritos'), ('municipios'), ('GAU')) l(zone_level)
    CROSS JOIN (VALUES ('calendar'), ('day_of_week'), ('cluster')) b(pattern_basis)
    GROUP BY ALL
), in_window AS (
    SELECT 'gold_typical_day_patterns' AS source, zone_level, pattern_basis,
           sum(avg_hourly_trips * pattern_days) AS trips,
           count(*) FILTER (WHERE NOT (observed_days BETWEEN 1 AND pattern_days AND 0 <= p25_hourly_trips
               AND p25_hourly_trips <= median_hourly_trips AND median_hourly_trips <= p75_hourly_trips)) AS bad_rows
    FROM lake.main.gold_typical_day_patterns
    WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end') GROUP BY ALL
    UNION ALL
    SELECT 'gold_time_band_patterns', zone_level, pattern_basis, sum(avg_trips * pattern_days),
           count(*) FILTER (WHERE NOT (observed_days BETWEEN 1 AND pattern_days AND 0 <= p25_trips
               AND p25_trips <= median_trips AND median_trips <= p75_trips))
    FROM lake.main.gold_time_band_patterns
    WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end') GROUP BY ALL
    UNION ALL
    SELECT 'gold_hourly_demand', zone_level, pattern_basis, sum(avg_hourly_trips * observed_days), 0
    FROM lake.main.gold_hourly_demand
    WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end') GROUP BY ALL
    UNION ALL
    -- Origin demand is by calendar type only; it is compared with every basis' expected total.
    SELECT 'gold_origin_demand', zone_level, b.pattern_basis, sum(avg_daily_trips * observed_days), 0
    FROM lake.main.gold_origin_demand
    CROSS JOIN (VALUES ('calendar'), ('day_of_week'), ('cluster')) b(pattern_basis)
    WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end') GROUP BY ALL
), sources(source) AS (
    VALUES ('gold_typical_day_patterns'), ('gold_time_band_patterns'), ('gold_hourly_demand'), ('gold_origin_demand')
), labels AS (
    SELECT * FROM lake.main.gold_day_assignments
    WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end')
), nights AS (
    SELECT sum(people) AS people FROM lake.main.silver_fact_overnight n
    JOIN lake.main.silver_dim_zone z ON z.zone_id = n.overnight_zone_id AND NOT z.is_foreign
    WHERE date BETWEEN getvariable('gold_start') AND getvariable('gold_end')
), categories(domain, value) AS (
    {enum_values('gold_typical_day_patterns', 'zone_level', 'pattern_basis')}
    UNION ALL {enum_values('gold_time_band_patterns', 'zone_level', 'pattern_basis', 'time_band')}
    UNION ALL {enum_values('gold_day_assignments', 'zone_level', 'day_type', 'day_of_week')}
    UNION ALL {enum_values('gold_hourly_demand', 'zone_level', 'pattern_basis')}
    UNION ALL {enum_values('gold_origin_demand', 'zone_level', 'day_type')}
), domains(domain, value) AS (
    SELECT 'zone_level', unnest(enum_range(NULL::zone_level))::VARCHAR
    UNION ALL SELECT 'pattern_basis', unnest(enum_range(NULL::pattern_basis))::VARCHAR
    UNION ALL SELECT 'day_type', unnest(enum_range(NULL::day_type))::VARCHAR
    UNION ALL SELECT 'day_of_week', unnest(enum_range(NULL::day_of_week))::VARCHAR
    UNION ALL SELECT 'time_band', unnest(enum_range(NULL::time_band))::VARCHAR
)
SELECT 'OD hours, time bands, network profiles and origins keep the domestic Silver trips at every level and basis'
       AS check_name, count(*) AS issues
FROM expected e CROSS JOIN sources s
LEFT JOIN in_window w ON w.source = s.source AND w.zone_level = e.zone_level AND w.pattern_basis = e.pattern_basis
WHERE w.trips IS NULL OR abs(w.trips - e.trips) > greatest(0.001, e.trips * 1e-10)
UNION ALL
SELECT 'Quartiles are ordered and observed days are between 1 and the pattern days', sum(bad_rows)::BIGINT FROM in_window
UNION ALL
SELECT 'Each level labels every day once, with its weekday, one of two clusters and its domestic total', count(*)
FROM (SELECT DISTINCT zone_level FROM expected) l CROSS JOIN domestic d
LEFT JOIN labels a ON a.zone_level = l.zone_level AND a.date = d.date
WHERE a.date IS NULL OR a.day_of_week <> lower(dayname(a.date)) OR a.cluster_id NOT IN (1, 2)
   OR a.peak_hour NOT BETWEEN 0 AND 23 OR abs(a.total_trips - d.trips) > greatest(0.001, d.trips * 1e-10)
   OR (SELECT count(*) FROM labels) <> 3 * (SELECT count(*) FROM domestic)
   OR (SELECT count(DISTINCT (zone_level, cluster_id)) FROM labels) <> 6
UNION ALL
SELECT 'Overnight presence keeps the people staying in Spanish districts', count(*)
FROM nights WHERE abs(people - (
    SELECT sum(people_present) FROM lake.main.gold_overnight_presence
    WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end'))) > greatest(0.001, people * 1e-10)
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
    """, [args.start, args.end]).fetchone()
    if loaded != (len(dates), len(dates)):
        raise SystemExit(f"Gold needs every day of the window in Silver; found {loaded} of {len(dates)} days. "
                         "Run scripts/bronze_to_silver.py first.")

    buckets = -(-len(dates) // 3)  # one group of origins per three days of the window
    con.begin()
    for table in TABLES:
        con.execute(f"DELETE FROM lake.main.{table} WHERE period_start = ? AND period_end = ?", [args.start, args.end])
    calendar_rules(con)
    for level in ("distritos", "municipios", "GAU"):
        print(f"Typical day at level {level}", flush=True)
        network_days(con, level)
        cluster_days(con, dates)
        od_patterns(con, level, buckets)
        network_results(con)
    print("Overnight presence by district", flush=True)
    overnight_presence(con)
    run_checks(con, "Gold typical day", CHECKS)
    con.commit()
    print(f"Gold typical day committed for {args.start} to {args.end}")


if __name__ == "__main__":
    main()
