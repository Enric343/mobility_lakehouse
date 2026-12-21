"""Step 8 · Read Gold and write the HTML report of BQ1 and BQ2 with its charts and maps.

    python scripts/render_report.py [start] [end] [--lake-dir DIR]

Every number in the report is a query on the Gold tables of the window
(plus zone names and polygons from Silver). The report is written to
data/reports/<start>_<end>/index.html and contains BQ1 and BQ2 for
districts, municipalities and GAU.
"""

import json
import os
from base64 import b64encode
from html import escape
from io import BytesIO
from tempfile import mkdtemp

os.environ.setdefault("MPLCONFIGDIR", mkdtemp(prefix="matplotlib-"))
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import PatchCollection  # noqa: E402
from matplotlib.colors import BoundaryNorm, ListedColormap, TwoSlopeNorm  # noqa: E402
from matplotlib.patches import Patch, PathPatch  # noqa: E402
from matplotlib.path import Path  # noqa: E402
from matplotlib.ticker import FuncFormatter, PercentFormatter  # noqa: E402

from common import REPORTS, connect, window_arguments  # noqa: E402


LEVELS = {"distritos": "Districts", "municipios": "Municipalities", "GAU": "GAU (large urban areas)"}
BLUE, ORANGE, GREY, INK, MISSING = "#126880", "#bf5a26", "#7d8a93", "#183143", "#d9dee3"
def window(alias=""):
    """SQL filter for the rows of the analysis window."""
    prefix = f"{alias}." if alias else ""
    return f"{prefix}period_start = getvariable('gold_start') AND {prefix}period_end = getvariable('gold_end')"


WINDOW = window()


# ---------------------------------------------------------------------------
# Queries on Gold (each returns a pandas DataFrame)
# ---------------------------------------------------------------------------

def zone_names(con):
    """Name, polygon and province of every Spanish zone at the three levels."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE zones AS
        WITH provinces AS (
            SELECT municipality_id, gau_id, zone_id, province_code FROM lake.main.silver_dim_zone WHERE NOT is_foreign
        )
        SELECT 'distritos' AS zone_level, z.zone_id, z.zone_name, z.geom, z.province_code
        FROM lake.main.silver_dim_zone z WHERE NOT z.is_foreign
        UNION ALL
        SELECT 'municipios', m.municipality_id, m.municipality_name, m.geom,
               (SELECT max(province_code) FROM provinces p WHERE p.municipality_id = m.municipality_id)
        FROM lake.main.silver_dim_municipality m WHERE NOT m.is_foreign
        UNION ALL
        SELECT 'GAU', g.gau_id, g.gau_name, g.geom,
               (SELECT max(province_code) FROM provinces p WHERE p.gau_id = g.gau_id)
        FROM lake.main.silver_dim_gau g WHERE NOT g.is_foreign
    """)


def network_tables(con):
    """Network hourly profile and daily labels. They are the same at every level (same domestic trips)."""
    hourly = con.execute(f"""
        SELECT pattern_basis, pattern, hour_of_day, avg_hourly_trips FROM lake.main.gold_hourly_demand
        WHERE {WINDOW} AND zone_level = 'municipios' ORDER BY ALL
    """).fetchdf()
    calendar = con.execute(f"""
        SELECT day_type AS "Calendar type", count(*) AS "Days", round(avg(total_trips)) AS "Average daily trips"
        FROM lake.main.gold_day_assignments WHERE {WINDOW} AND zone_level = 'municipios'
        GROUP BY day_type ORDER BY day_type
    """).fetchdf()
    week = con.execute(f"""
        SELECT CASE WHEN day_type = 'holiday' THEN 'holiday' ELSE day_of_week END AS "Pattern",
               count(*) AS "Days", round(avg(total_trips)) AS "Average daily trips",
               median(peak_hour) AS "Median peak hour",
               string_agg(DISTINCT 'cluster ' || cluster_id, ', ') AS "K-means group"
        FROM lake.main.gold_day_assignments WHERE {WINDOW} AND zone_level = 'municipios'
        GROUP BY 1 ORDER BY min(CASE WHEN day_type = 'holiday' THEN 8 ELSE isodow(date) END)
    """).fetchdf()
    bands = con.execute(f"""
        WITH hours AS (
            SELECT *, CASE WHEN hour_of_day BETWEEN 7 AND 9 THEN 'morning_peak'
                           WHEN hour_of_day BETWEEN 10 AND 12 THEN 'interpeak'
                           WHEN hour_of_day BETWEEN 13 AND 15 THEN 'midday_peak'
                           WHEN hour_of_day BETWEEN 16 AND 20 THEN 'evening_peak' ELSE 'night' END AS band
            FROM lake.main.gold_hourly_demand
            WHERE {WINDOW} AND zone_level = 'municipios' AND pattern_basis = 'calendar'
        )
        SELECT band AS "Time band",
               round(sum(avg_hourly_trips) FILTER (WHERE pattern = 'weekday')) AS "Weekday trips",
               round(sum(avg_hourly_trips) FILTER (WHERE pattern = 'weekend')) AS "Weekend trips"
        FROM hours GROUP BY band ORDER BY min((hour_of_day + 17) % 24)
    """).fetchdf()
    return hourly, calendar, week, bands


def level_summary(con):
    """BQ1 at each level: zones, published OD pairs and the share of trips that stay inside the origin zone."""
    return con.execute(f"""
        WITH weekday AS (
            SELECT zone_level, origin_zone_id, destination_zone_id, sum(avg_trips) AS daily_trips
            FROM lake.main.gold_time_band_patterns
            WHERE {WINDOW} AND pattern_basis = 'calendar' AND day_type = 'weekday'
            GROUP BY ALL
        )
        SELECT zone_level, count(DISTINCT origin_zone_id) AS "Origin zones",
               count(*) AS "OD pairs with a weekday flow",
               round(sum(daily_trips) FILTER (WHERE origin_zone_id = destination_zone_id) / sum(daily_trips), 3)
                   AS "Share of trips inside the origin zone",
               round(median(daily_trips)) AS "Median weekday trips per OD pair"
        FROM weekday GROUP BY zone_level
    """).fetchdf()


def top_pairs(con, level):
    return con.execute(f"""
        WITH weekday AS (
            SELECT origin_zone_id, destination_zone_id, sum(avg_trips) AS mean_trips
            FROM lake.main.gold_time_band_patterns
            WHERE {WINDOW} AND zone_level = ? AND pattern_basis = 'calendar' AND day_type = 'weekday'
              AND origin_zone_id <> destination_zone_id
            GROUP BY ALL
        )
        SELECT o.zone_name AS "Origin", d.zone_name AS "Destination", round(mean_trips) AS "Mean weekday trips"
        FROM weekday
        JOIN zones o ON o.zone_level = ? AND o.zone_id = origin_zone_id
        JOIN zones d ON d.zone_level = ? AND d.zone_id = destination_zone_id
        ORDER BY mean_trips DESC LIMIT 10
    """, [level, level, level]).fetchdf()


def map_values(con, level):
    """Polygon, weekend change of originating trips and gravity service ratio of each zone."""
    return con.execute(f"""
        WITH demand AS (
            SELECT origin_zone_id AS zone_id,
                   max(avg_daily_trips) FILTER (WHERE day_type = 'weekend')
                   / nullif(max(avg_daily_trips) FILTER (WHERE day_type = 'weekday'), 0) - 1 AS weekend_change
            FROM lake.main.gold_origin_demand WHERE {WINDOW} AND zone_level = ? GROUP BY ALL
        ), ratios AS (
            SELECT origin_zone_id AS zone_id, service_ratio
            FROM lake.main.gold_gravity_zone_ranking WHERE {WINDOW} AND zone_level = ?
        )
        SELECT z.province_code, ST_AsGeoJSON(ST_SimplifyPreserveTopology(z.geom, 80.0)) AS geometry,
               d.weekend_change, r.service_ratio
        FROM zones z LEFT JOIN demand d USING (zone_id) LEFT JOIN ratios r USING (zone_id)
        WHERE z.zone_level = ? AND z.geom IS NOT NULL
    """, [level, level, level]).fetchdf()


def gravity_fits(con):
    return con.execute(f"""
        SELECT f.zone_level, f.log_k, f.alpha_population, f.delta_income, f.beta_businesses, f.gamma_distance,
               f.r_squared, f.observed_pairs, f.eligible_pairs, f.calibration_quantile,
               (SELECT count(*) FILTER (WHERE service_ratio < 1) FROM lake.main.gold_gravity_zone_ranking r
                WHERE {window('r')} AND r.zone_level = f.zone_level) AS below,
               (SELECT count(gap_rank) FROM lake.main.gold_gravity_zone_ranking r
                WHERE {window('r')} AND r.zone_level = f.zone_level) AS ranked
        FROM lake.main.gold_gravity_calibration f WHERE {window('f')}
    """).fetchdf().set_index("zone_level")


def ranking(con, level, lowest):
    return con.execute(f"""
        SELECT r.gap_rank AS "Rank", z.zone_name AS "Origin", round(r.actual_daily_trips) AS "Observed daily trips",
               round(r.estimated_daily_trips) AS "Estimated daily trips",
               round(r.service_ratio, 3) AS "Median pair ratio", round(r.pair_coverage, 3) AS "Pair coverage"
        FROM lake.main.gold_gravity_zone_ranking r
        JOIN zones z ON z.zone_level = r.zone_level AND z.zone_id = r.origin_zone_id
        WHERE {window('r')} AND r.zone_level = ? AND r.gap_rank IS NOT NULL
        ORDER BY r.gap_rank {'ASC' if lowest else 'DESC'} LIMIT 10
    """, [level]).fetchdf()


def coverage_points(con, level):
    return con.execute(f"""
        SELECT pair_coverage, service_ratio FROM lake.main.gold_gravity_zone_ranking
        WHERE {WINDOW} AND zone_level = ? AND service_ratio IS NOT NULL
    """, [level]).fetchdf()


def cantabrian_case(con):
    """Bilbao against Santander, Oviedo and Gijón along the mountainous coast, and Pamplona and Vitoria to the south."""
    return con.execute(f"""
        SELECT o.zone_name AS "Origin", d.zone_name AS "Destination", round(g.distance_km) AS "Distance (km)",
               round(g.actual_daily_trips) AS "Observed daily trips", round(g.estimated_daily_trips) AS "Estimated daily trips",
               round(g.actual_to_estimated_ratio, 2) AS "Ratio"
        FROM lake.main.gold_infrastructure_gaps g
        JOIN zones o ON o.zone_level = 'municipios' AND o.zone_id = g.origin_zone_id
        JOIN zones d ON d.zone_level = 'municipios' AND d.zone_id = g.destination_zone_id
        WHERE {window('g')} AND g.zone_level = 'municipios' AND g.origin_zone_id = '48020'
          AND g.destination_zone_id IN ('39075', '33044', '33024', '31201', '01059')
        ORDER BY g.distance_km
    """).fetchdf()


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------

def png(figure):
    buffer = BytesIO()
    figure.savefig(buffer, format="png", dpi=140, facecolor="white", bbox_inches="tight")
    plt.close(figure)
    return buffer.getvalue()


WEEK = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "holiday")
WEEK_COLORS = ("#9cc9d6", "#6eaec0", "#3f93aa", "#126880", "#0b4757", "#e39a6e", "#bf5a26", GREY)


def hourly_chart(hourly):
    figure, axes = plt.subplots(1, 3, figsize=(14, 3.9), sharey=True, layout="constrained")
    panels = (
        ("calendar", (("weekday", BLUE), ("weekend", ORANGE), ("holiday", GREY)), "Calendar days"),
        ("day_of_week", tuple(zip(WEEK, WEEK_COLORS)), "Day of the week"),
        ("cluster", (("cluster_2", BLUE), ("cluster_1", ORANGE)), "K-means groups"),
    )
    for axis, (basis, patterns, title) in zip(axes, panels):
        for pattern, color in patterns:
            series = hourly[(hourly.pattern_basis == basis) & (hourly.pattern == pattern)]
            if len(series):
                axis.plot(series.hour_of_day, series.avg_hourly_trips / 1e6, label=pattern.replace("_", " "),
                          color=color, linewidth=2)
        axis.set(title=title, xlabel="Hour of day", xlim=(0, 23), ylim=(0, None), xticks=range(0, 24, 3))
        axis.spines[["top", "right"]].set_visible(False)
        axis.legend(frameon=False, loc="upper left", fontsize=8)
    axes[0].set_ylabel("Average trips (millions)")
    return png(figure)


def coverage_chart(points):
    figure, axes = plt.subplots(1, 3, figsize=(14, 3.8), sharey=True, layout="constrained")
    for axis, (level, label) in zip(axes, LEVELS.items()):
        data = points[level]
        axis.scatter(data.pair_coverage, data.service_ratio, s=8, alpha=0.5, linewidths=0,
                     c=np.where(data.service_ratio < 1, ORANGE, BLUE))
        axis.axhline(1, color=INK, linewidth=0.9, linestyle="--")
        axis.set(title=label, xlabel="Share of destinations with a published flow", yscale="log", xlim=(0, 1))
        axis.xaxis.set_major_formatter(PercentFormatter(1))
        axis.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}×"))
        axis.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Median observed / estimated trips")
    return png(figure)


def patches(geometry):
    """Matplotlib patches of a GeoJSON polygon or multipolygon."""
    if geometry["type"] == "GeometryCollection":
        for part in geometry["geometries"]:
            yield from patches(part)
        return
    if geometry["type"] not in ("Polygon", "MultiPolygon"):
        return
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    for rings in polygons:
        vertices, codes = [], []
        for ring in rings:
            if len(ring) >= 4:
                vertices.extend(ring)
                codes.extend([Path.MOVETO, *([Path.LINETO] * (len(ring) - 2)), Path.CLOSEPOLY])
        if vertices:
            yield PathPatch(Path(vertices, codes))


WEEKEND_SCALE = dict(norm=TwoSlopeNorm(0, vmin=-0.65, vmax=0.65), cmap=plt.get_cmap("RdBu").with_extremes(bad=MISSING),
                     extend="both", formatter=PercentFormatter(1), ticks=None, label="Weekend change vs. weekday trips")
RATIO_BANDS = [0, 0.25, 0.5, 1, 2, 5, 10, 20, 40]
RATIO_COLORS = ListedColormap(["#9c2c45", "#db745d", "#f4c5ad", "#e1edf1", "#b3d1e3", "#77abcf", "#3d7db7", "#20568b"])
RATIO_SCALE = dict(norm=BoundaryNorm(RATIO_BANDS, RATIO_COLORS.N), cmap=RATIO_COLORS.with_extremes(bad=MISSING, over="#0a2e57"),
                   extend="max", formatter=FuncFormatter(lambda value, _: f"{value:g}×"), ticks=RATIO_BANDS,
                   label="Median observed / estimated trips")


def zone_map(rows, column, scale):
    """Choropleth of one value per zone, with the Canary Islands in an inset."""
    groups = {False: ([], []), True: ([], [])}
    for province, geometry, value in zip(rows.province_code, rows.geometry, rows[column]):
        shapes, values = groups[province in ("35", "38")]
        for patch in patches(json.loads(geometry)):
            shapes.append(patch)
            values.append(np.nan if value is None or value != value else value)
    figure = plt.figure(figsize=(9.6, 6.3))
    main = figure.add_axes((0.035, 0.20, 0.92, 0.75))
    islands = figure.add_axes((0.04, 0.12, 0.26, 0.23))
    for axis, canary in ((main, False), (islands, True)):
        collection = PatchCollection(groups[canary][0], cmap=scale["cmap"], norm=scale["norm"],
                                     edgecolor="#64748b", linewidth=0.1)
        collection.set_array(np.ma.masked_invalid(np.array(groups[canary][1], dtype=float)))
        axis.add_collection(collection)
        axis.autoscale_view()
        axis.set_aspect("equal")
        axis.set_xticks([])
        axis.set_yticks([])
        if not canary:
            axis.set_axis_off()
    colorbar_axis = figure.add_axes((0.35, 0.11, 0.57, 0.028))
    figure.colorbar(plt.cm.ScalarMappable(norm=scale["norm"], cmap=scale["cmap"]), cax=colorbar_axis,
                    orientation="horizontal", extend=scale["extend"], format=scale["formatter"], ticks=scale["ticks"],
                    label=scale["label"])
    figure.legend(handles=[Patch(facecolor=MISSING, label="No comparable data")], loc="lower left",
                  bbox_to_anchor=(0.06, 0.018), frameon=False, fontsize=8)
    return png(figure)


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

STYLE = """
  body { margin: 0; color: #183143; background: #edf2f4; font: 16px/1.5 system-ui, sans-serif }
  header { background: #143447; color: white; padding: 2rem max(1.25rem, calc((100% - 68rem)/2)) }
  header p { color: #d4e7ed; margin: .3rem 0 }
  main { max-width: 70rem; margin: auto; padding: 0 1rem 2rem }
  section { background: white; padding: clamp(1rem, 3vw, 2rem); margin: 1rem 0; border-radius: 10px }
  img { display: block; max-width: 100%; height: auto; margin: 1rem auto }
  .note { color: #4b6371; font-size: .94rem }
  .table { overflow-x: auto }
  table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; margin: .5rem 0 1rem }
  th, td { text-align: left; padding: .4rem .6rem; border-bottom: 1px solid #e0eaef }
  th { background: #edf4f6 }
"""


def number(value):
    if isinstance(value, (int, np.integer)):
        return f"{value:,}"
    if isinstance(value, (float, np.floating)):
        return f"{value:,.0f}" if value == round(value) else f"{value:,.3f}".rstrip("0")
    return value


def table(frame):
    return f'<div class="table">{frame.map(number).to_html(index=False, border=0)}</div>'


def image(data, alt):
    return f'<img src="data:image/png;base64,{b64encode(data).decode()}" alt="{escape(alt)}">'


def main():
    args = window_arguments(__doc__)
    con = connect(args.lake_dir, read_only=True)
    con.execute("SET VARIABLE gold_start = ?::DATE", [args.start])
    con.execute("SET VARIABLE gold_end = ?::DATE", [args.end])
    for gold_table in ("gold_day_assignments", "gold_gravity_calibration"):
        if not con.execute(f"SELECT count(*) FROM lake.main.{gold_table} WHERE {WINDOW}").fetchone()[0]:
            raise SystemExit(f"{gold_table} has no rows for the window. Run silver_to_gold.py and gravity_model.py first.")
    zone_names(con)

    hourly, calendar, week, bands = network_tables(con)
    weekday = hourly[(hourly.pattern_basis == "calendar") & (hourly.pattern == "weekday")]
    peak = weekday.loc[weekday.avg_hourly_trips.idxmax()]
    fits = gravity_fits(con)
    summary = level_summary(con).set_index("zone_level").loc[list(LEVELS)].reset_index()
    summary["zone_level"] = summary.zone_level.map(LEVELS)
    maps = {level: map_values(con, level) for level in LEVELS}

    fit_rows = fits.loc[list(LEVELS)].reset_index()
    fit_table = fit_rows.assign(
        Level=fit_rows.zone_level.map(LEVELS),
        Equation=[f"ln T = {r.log_k:.2f} {r.alpha_population:+.2f} ln P {r.delta_income:+.2f} ln Y "
                  f"{r.beta_businesses:+.2f} ln E − {r.gamma_distance:.2f} ln d" for r in fit_rows.itertuples()],
        **{"R²": fit_rows.r_squared.round(3),
           "Published / eligible pairs": [f"{r.observed_pairs:,} / {r.eligible_pairs:,}" for r in fit_rows.itertuples()],
           "Origins below the reference": [f"{r.below:,} of {r.ranked:,}" for r in fit_rows.itertuples()]},
    )[["Level", "Equation", "R²", "Published / eligible pairs", "Origins below the reference"]]

    per_level_bq1 = "".join(f"""
      <h3>{label}</h3>
      <p>Ten largest weekday flows between different zones (daily trips, sum of the five time bands).</p>
      {table(top_pairs(con, level))}
      {image(zone_map(maps[level], 'weekend_change', WEEKEND_SCALE), f'Weekend change map, {label}')}
    """ for level, label in LEVELS.items())
    per_level_bq2 = "".join(f"""
      <h3>{label}</h3>
      {image(zone_map(maps[level], 'service_ratio', RATIO_SCALE), f'Gravity service ratio map, {label}')}
      <p>Ten lowest median ratios</p>{table(ranking(con, level, lowest=True))}
      <p>Ten highest median ratios</p>{table(ranking(con, level, lowest=False))}
    """ for level, label in LEVELS.items())
    quantile = fits.calibration_quantile.iloc[0]

    body = f"""
    <section>
      <h2>BQ1 · What does a typical day look like?</h2>
      <p>On an average weekday, trips peak at <strong>{int(peak.hour_of_day):02d}:00</strong> with
      <strong>{peak.avg_hourly_trips / 1e6:.2f} million trips</strong>. Days are grouped in three ways: calendar
      type (weekday, weekend, holiday), day of the week, and two k-means groups of days with a similar hourly
      profile. The network curves and the tables below are the same at the three levels, because every level
      adds up the same domestic trips.</p>
      {image(hourly_chart(hourly), 'Average trips per hour by calendar type, day of the week and k-means group')}
      {table(calendar)}
      <h3>Day of the week</h3>{table(week)}
      <h3>Time bands</h3>
      <p>Night 21–06, morning peak 07–09, interpeak 10–12, midday peak 13–15 (the lunch trip home), evening peak 16–20.</p>
      {table(bands)}
      <h3>The three zoning levels</h3>
      <p>Coarser levels turn more trips into trips inside one zone and need fewer OD pairs.</p>
      {table(summary.rename(columns={'zone_level': 'Level'}))}
      <p class="note">Maps: change of the average trips leaving each zone on weekend days versus weekdays.
      Red is less weekend demand, blue more. Grey: no comparison available.</p>
      {per_level_bq1}
    </section>
    <section>
      <h2>BQ2 · Where are there fewer trips than the gravity model expects?</h2>
      <p>The model <em>ln T = ln k + α ln P + δ ln Y + β ln E − γ ln d</em> is fitted separately at each level on the
      pairs with a published flow: T daily trips, P origin population, Y origin income per person, E destination
      businesses, d distance in km. k is set at the {quantile:.0%} quantile of the residuals, so the estimate is the
      volume of a well-connected pair; a ratio below 1 is a shortfall.</p>
      {table(fit_table)}
      {image(coverage_chart({level: coverage_points(con, level) for level in LEVELS}), 'Pair coverage against service ratio by level')}
      <h3>Test case: Bilbao and the Cantabrian coast (municipalities)</h3>
      <p>The coast is mountainous. If the model captures infrastructure, the coastal links should have lower ratios
      than the links to the south.</p>
      {table(cantabrian_case(con))}
      {per_level_bq2}
      <p class="note">District businesses are the municipality's businesses split by population (ADR 013).
      Pairs never published are left out of the fit and the ratios. A ratio points where to look; it is not proof
      of an infrastructure gap.</p>
    </section>
    """
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Spain mobility report</title>
    <style>{STYLE}</style></head><body><header><h1>Spain mobility</h1>
    <p>{args.start:%d %B %Y} to {args.end:%d %B %Y} · Gold tables at district, municipality and GAU level</p>
    </header><main>{body}</main></body></html>"""
    output = REPORTS / f"{args.start}_{args.end}"
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_text(html, encoding="utf-8")
    print(f"Report ready at {output / 'index.html'}")


if __name__ == "__main__":
    main()
