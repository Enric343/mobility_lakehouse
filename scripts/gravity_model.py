"""Step 6 · Fit the gravity model (BQ2) at the three levels, write its Gold tables, check them and commit.

    python scripts/gravity_model.py [start] [end] [--lake-dir DIR]

Hypothesis: a zone sends more trips the more people and income it has, a zone
attracts more trips the more businesses it has, and trips fall with distance:

    ln T = ln k + alpha ln P_origin + delta ln Y_origin + beta ln E_destination - gamma ln d

- T: mean daily trips of the directed pair over the window (days without a
  published flow count as zero). Pairs never published are left out of the
  fit (ln 0 is undefined and MITMA hides small flows) but get an estimate.
- The exponents are fitted by least squares on the published pairs. Then k is
  moved to the 75th percentile of the residuals, so an estimate is the volume of
  a pair as well connected as the best quarter. Ratio actual / estimate < 1
  means fewer trips than a well-connected pair (ADR 011).
- Each origin is ranked by the median ratio of its published pairs, because
  pair volumes follow a power law and a ratio of sums would be set by the few
  largest flows.
- Masses per level (ADR 013): P is the sum of the districts' population, Y the
  population-weighted income per person. Businesses E are published per
  municipality: a GAU sums its municipalities, and a district gets its
  municipality's businesses in proportion to its population.
"""

import numpy as np

from common import connect, days, run_checks, window_arguments


CALIBRATION_QUANTILE = 0.75
TABLES = ("gold_infrastructure_gaps", "gold_gravity_zone_ranking", "gold_gravity_calibration")


def zone_masses(con):
    """Population, income per person, businesses and centroid of every Spanish zone at the three levels."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE district_masses AS
        SELECT z.zone_id, z.municipality_id, z.gau_id, z.centroid, m.population, m.mean_income_per_person,
               sum(m.population) OVER (PARTITION BY z.municipality_id) AS municipality_population,
               mu.businesses_total AS municipality_businesses
        FROM lake.main.silver_dim_zone z
        JOIN lake.main.silver_zone_metrics m USING (zone_id)
        JOIN lake.main.silver_dim_municipality mu USING (municipality_id)
        WHERE NOT z.is_foreign
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE zone_masses AS
        WITH members AS (
            SELECT 'distritos' AS zone_level, zone_id, * EXCLUDE (zone_id) FROM district_masses
            UNION ALL SELECT 'municipios', municipality_id, * EXCLUDE (zone_id) FROM district_masses
            UNION ALL SELECT 'GAU', gau_id, * EXCLUDE (zone_id) FROM district_masses
        ), masses AS (
            SELECT zone_level, zone_id, sum(population) AS population,
                   sum(population * mean_income_per_person)
                       / sum(population) FILTER (WHERE mean_income_per_person IS NOT NULL) AS income_per_person
            FROM members GROUP BY ALL
        ), businesses AS (
            SELECT 'distritos' AS zone_level, zone_id,
                   municipality_businesses * population / nullif(municipality_population, 0) AS businesses
            FROM district_masses
            UNION ALL
            SELECT 'municipios', municipality_id, any_value(municipality_businesses)
            FROM district_masses GROUP BY municipality_id
            UNION ALL
            SELECT 'GAU', gau_id, sum(businesses) FROM (
                SELECT DISTINCT gau_id, municipality_id, municipality_businesses AS businesses FROM district_masses
            ) GROUP BY gau_id
        ), centroids AS (
            SELECT 'distritos' AS zone_level, zone_id, centroid FROM lake.main.silver_dim_zone WHERE NOT is_foreign
            UNION ALL SELECT 'municipios', municipality_id, centroid FROM lake.main.silver_dim_municipality WHERE NOT is_foreign
            UNION ALL SELECT 'GAU', gau_id, centroid FROM lake.main.silver_dim_gau WHERE NOT is_foreign
        )
        SELECT zone_level, zone_id, m.population, m.income_per_person, b.businesses,
               radians(ST_X(lonlat)) AS longitude, radians(ST_Y(lonlat)) AS latitude
        FROM masses m
        LEFT JOIN businesses b USING (zone_level, zone_id)
        JOIN (SELECT zone_level, zone_id, ST_Transform(centroid, 'EPSG:3042', 'EPSG:4326', true) AS lonlat
              FROM centroids WHERE centroid IS NOT NULL) USING (zone_level, zone_id)
    """)


def candidate_pairs(con, level, window_days):
    """Directed pairs of different zones with positive masses, their distance and mean daily trips."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE pair_trips AS
        WITH zones AS (
            SELECT z.zone_id AS district_id, CASE ? WHEN 'distritos' THEN z.zone_id
                   WHEN 'municipios' THEN z.municipality_id ELSE z.gau_id END AS zone_id
            FROM lake.main.silver_dim_zone z WHERE NOT z.is_foreign
        )
        SELECT o.zone_id AS origin_zone_id, d.zone_id AS destination_zone_id, sum(t.trips) / ? AS actual_daily_trips
        FROM lake.main.silver_fact_trips t
        JOIN zones o ON o.district_id = t.origin_zone_id
        JOIN zones d ON d.district_id = t.destination_zone_id
        WHERE t.trip_datetime >= getvariable('gold_start')::TIMESTAMP
          AND t.trip_datetime < getvariable('gold_end')::TIMESTAMP + INTERVAL 1 DAY
          AND o.zone_id <> d.zone_id
        GROUP BY ALL
    """, [level, window_days])
    # Great-circle distance in km between the centroids.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE gravity_pairs AS
        WITH zones AS (SELECT * FROM zone_masses WHERE zone_level = ?)
        SELECT o.zone_id AS origin_zone_id, d.zone_id AS destination_zone_id,
               o.population AS origin_population, o.income_per_person AS origin_income_per_person,
               d.businesses AS destination_businesses,
               12742.0176 * asin(sqrt(least(1.0, sin((d.latitude - o.latitude) / 2)^2
                   + cos(o.latitude) * cos(d.latitude) * sin((d.longitude - o.longitude) / 2)^2))) AS distance_km,
               t.actual_daily_trips
        FROM zones o CROSS JOIN zones d
        LEFT JOIN pair_trips t ON t.origin_zone_id = o.zone_id AND t.destination_zone_id = d.zone_id
        WHERE o.zone_id <> d.zone_id AND o.population > 0 AND o.income_per_person > 0 AND d.businesses > 0
    """, [level])
    con.execute("DELETE FROM gravity_pairs WHERE NOT (distance_km > 0 AND isfinite(distance_km))")


def fit(con, level):
    """Least squares in logarithms on the published pairs, with k moved to the residual quantile."""
    eligible = con.execute("SELECT count(*) FROM gravity_pairs").fetchone()[0]
    data = con.execute("""
        SELECT ln(actual_daily_trips) AS y, ln(origin_population) AS p, ln(origin_income_per_person) AS income,
               ln(destination_businesses) AS e, ln(distance_km) AS d
        FROM gravity_pairs WHERE actual_daily_trips > 0
    """).fetchnumpy()
    y = data["y"]
    x = np.column_stack([np.ones(len(y)), data["p"], data["income"], data["e"], data["d"]])
    if len(y) < 100 or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise SystemExit(f"The {level} gravity model needs at least 100 published pairs with finite masses")
    coefficients, *_ = np.linalg.lstsq(x, y, rcond=None)
    residuals = y - x @ coefficients
    ols_log_k, alpha, delta, beta, distance = coefficients
    log_k = ols_log_k + np.quantile(residuals, CALIBRATION_QUANTILE)
    r_squared = 1 - residuals.var() / y.var()
    print(f"  ln T = {log_k:.2f} {alpha:+.3f} ln P {delta:+.3f} ln Y {beta:+.3f} ln E - {-distance:.3f} ln d"
          f"  (R² {r_squared:.3f}, {len(y):,} of {eligible:,} pairs)", flush=True)
    con.execute("""
        INSERT INTO lake.main.gold_gravity_calibration VALUES
        (getvariable('gold_start'), getvariable('gold_end'), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [level, log_k, alpha, delta, beta, -distance, ols_log_k, CALIBRATION_QUANTILE, r_squared,
          eligible, len(y), float(np.exp(y).sum())])


def gaps_and_ranking(con, level):
    con.execute("""
        INSERT INTO lake.main.gold_infrastructure_gaps BY NAME
        WITH f AS (
            SELECT * FROM lake.main.gold_gravity_calibration
            WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end') AND zone_level = ?
        ), estimates AS (
            SELECT p.*, exp(f.log_k + f.alpha_population * ln(p.origin_population)
                            + f.delta_income * ln(p.origin_income_per_person)
                            + f.beta_businesses * ln(p.destination_businesses)
                            - f.gamma_distance * ln(p.distance_km)) AS estimated_daily_trips
            FROM gravity_pairs p CROSS JOIN f
        )
        SELECT getvariable('gold_start') AS period_start, getvariable('gold_end') AS period_end, ? AS zone_level, *,
               actual_daily_trips / estimated_daily_trips AS actual_to_estimated_ratio
        FROM estimates
    """, [level, level])
    con.execute("""
        INSERT INTO lake.main.gold_gravity_zone_ranking BY NAME
        WITH origins AS (
            SELECT origin_zone_id, any_value(origin_population) AS origin_population,
                   count(*) AS eligible_pairs, count(actual_daily_trips) AS observed_pairs,
                   count(actual_daily_trips) / count(*) AS pair_coverage,
                   sum(actual_daily_trips) AS actual_daily_trips,
                   sum(estimated_daily_trips) FILTER (WHERE actual_daily_trips IS NOT NULL) AS estimated_daily_trips,
                   median(actual_to_estimated_ratio) AS service_ratio
            FROM lake.main.gold_infrastructure_gaps
            WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end') AND zone_level = ?
            GROUP BY origin_zone_id
        )
        SELECT getvariable('gold_start') AS period_start, getvariable('gold_end') AS period_end, ? AS zone_level, *,
               CASE WHEN service_ratio IS NOT NULL
                    THEN row_number() OVER (ORDER BY service_ratio NULLS LAST, origin_zone_id) END AS gap_rank
        FROM origins
    """, [level, level])


CHECKS = """
WITH window_rows AS (
    SELECT * FROM lake.main.gold_infrastructure_gaps
    WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end')
), fits AS (
    SELECT * FROM lake.main.gold_gravity_calibration
    WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end')
), ranks AS (
    SELECT * FROM lake.main.gold_gravity_zone_ranking
    WHERE period_start = getvariable('gold_start') AND period_end = getvariable('gold_end')
), pairs AS (
    SELECT g.zone_level, count(*) AS pairs, count(actual_daily_trips) AS published_pairs,
           count(*) FILTER (WHERE actual_daily_trips > 0) AS fitted_pairs,
           sum(actual_daily_trips) FILTER (WHERE actual_daily_trips > 0) AS fitted_trips,
           sum(actual_daily_trips) AS actual,
           sum(estimated_daily_trips) FILTER (WHERE actual_daily_trips IS NOT NULL) AS estimated,
           avg((actual_to_estimated_ratio >= 1)::INT) FILTER (WHERE actual_daily_trips > 0) AS share_at_or_above,
           count(*) - count(DISTINCT (origin_zone_id, destination_zone_id)) AS duplicate_pairs,
           count(*) FILTER (WHERE (actual_daily_trips IS NULL) <> (actual_to_estimated_ratio IS NULL)
               OR origin_zone_id = destination_zone_id OR NOT (distance_km > 0)
               OR NOT (origin_population > 0 AND origin_income_per_person > 0 AND destination_businesses > 0)
               OR NOT coalesce(abs(estimated_daily_trips - exp(f.log_k + f.alpha_population * ln(origin_population)
                   + f.delta_income * ln(origin_income_per_person) + f.beta_businesses * ln(destination_businesses)
                   - f.gamma_distance * ln(distance_km))) <= estimated_daily_trips * 1e-9, false)
               OR actual_daily_trips < 0) AS bad_rows
    FROM window_rows g JOIN fits f USING (zone_level)
    GROUP BY g.zone_level
), rank_totals AS (
    SELECT zone_level, sum(eligible_pairs) AS eligible_pairs, sum(observed_pairs) AS observed_pairs,
           sum(actual_daily_trips) AS actual, sum(estimated_daily_trips) AS estimated,
           count(*) - count(DISTINCT origin_zone_id) + count(gap_rank) - count(DISTINCT gap_rank) AS duplicates
    FROM ranks GROUP BY zone_level
), levels(zone_level) AS (VALUES ('distritos'), ('municipios'), ('GAU'))
SELECT 'One fit per level with finite exponents, gamma > 0 and R² in [0, 1]' AS check_name, count(*) AS issues
FROM levels l LEFT JOIN fits f USING (zone_level)
WHERE f.zone_level IS NULL OR (SELECT count(*) FROM fits) <> 3
   OR NOT (isfinite(f.log_k) AND isfinite(f.alpha_population) AND isfinite(f.delta_income)
           AND isfinite(f.beta_businesses) AND f.gamma_distance > 0 AND f.r_squared BETWEEN 0 AND 1)
UNION ALL
SELECT 'Estimates follow the fitted model; unpublished pairs have no actual and no ratio', sum(bad_rows)::BIGINT FROM pairs
UNION ALL
SELECT 'Directed pairs are unique per level', sum(duplicate_pairs)::BIGINT FROM pairs
UNION ALL
SELECT 'The fit used every published pair and a quarter of them are at or above the estimate', count(*)
FROM pairs p JOIN fits f USING (zone_level)
WHERE p.pairs <> f.eligible_pairs OR p.fitted_pairs <> f.observed_pairs
   OR abs(p.fitted_trips - f.observed_daily_trips) > greatest(0.001, p.fitted_trips * 1e-10)
   OR abs(p.share_at_or_above - (1 - f.calibration_quantile)) > 0.01
UNION ALL
SELECT 'Origin rankings keep the pairs and trips of the pair table, with unique origins and ranks', count(*)
FROM pairs p LEFT JOIN rank_totals r USING (zone_level)
WHERE r.zone_level IS NULL OR p.pairs <> r.eligible_pairs OR p.published_pairs <> r.observed_pairs
   OR abs(p.actual - r.actual) > greatest(0.001, p.actual * 1e-10)
   OR abs(p.estimated - r.estimated) > greatest(0.001, p.estimated * 1e-10) OR r.duplicates <> 0
"""


def main():
    args = window_arguments(__doc__)
    window_days = len(days(args.start, args.end))
    con = connect(args.lake_dir)
    con.execute("SET VARIABLE gold_start = ?::DATE", [args.start])
    con.execute("SET VARIABLE gold_end = ?::DATE", [args.end])
    loaded = con.execute("""
        SELECT count(DISTINCT observation_date) FROM lake.main.mobility_loads
        WHERE layer = 'silver' AND dataset = 'viajes' AND observation_date BETWEEN ? AND ?
    """, [args.start, args.end]).fetchone()[0]
    if loaded != window_days:
        raise SystemExit(f"The model needs every day of the window in Silver; found {loaded} of {window_days}.")

    con.begin()
    for table in TABLES:
        con.execute(f"DELETE FROM lake.main.{table} WHERE period_start = ? AND period_end = ?", [args.start, args.end])
    zone_masses(con)
    for level in ("distritos", "municipios", "GAU"):
        print(f"Gravity model at level {level}", flush=True)
        candidate_pairs(con, level, window_days)
        fit(con, level)
        gaps_and_ranking(con, level)
    run_checks(con, "Gravity model", CHECKS)
    con.commit()
    print(f"Gold gravity model committed for {args.start} to {args.end}")


if __name__ == "__main__":
    main()
