"""Step 9 · Read the BQ3 Gold tables and write the interactive floating population report.

    python scripts/render_floating_report.py [start] [end] [--lake-dir DIR]

Every number is a query on the BQ3 Gold tables of the window (plus zone names,
polygons and INE metrics from Silver). The report is one self-contained file,
data/reports/<start>_<end>/floating_population/index.html. Python prepares the
data and the description of every chart; PAGE_SCRIPT, at the end of this file,
draws the charts (SVG) and the maps (canvas) in the page, so it works offline
and needs no chart or map library (ADR 015).
"""

import json
import math
from html import escape

import numpy as np
import pandas as pd

from common import REPORTS, connect, window_arguments


LEVEL_LABELS = {"distritos": "Districts", "municipios": "Municipalities", "GAU": "GAU",
                "provincias": "Provinces", "comunidades": "Autonomous communities"}
REGION_LEVELS = ("GAU", "provincias", "comunidades")
DAY_TYPES = ("weekday", "weekend", "holiday")
SEASONS = ("winter", "spring", "summer", "autumn")
# Smallest zones are left out of the scatter plot and the size and income
# charts: a ratio over a few hundred residents is noise.
MIN_RESIDENTS = 1000
# Municipalities in the emptying tables and map.
MIN_EMPTYING_RESIDENTS = 20000
# Dark theme of the page: the CSS variables of STYLE and the colours the page script draws with.
THEME = {"page": "#14181b", "panel": "#1d2226", "text": "#e4e9ec", "muted": "#9ba7af", "accent": "#3ecf8e",
         "border": "rgba(14, 17, 19, .55)", "marker": "#0d1012", "darkText": "#14181b"}
COLORS = {"weekday": "#4fb3d9", "weekend": "#f28e2b", "holiday": "#c792ea"}
# Line colours of the charts with one line per zone.
LINE_COLORS = ["#636efa", "#ef553b", "#00cc96", "#ab63fa", "#ffa15a", "#19d3f3", "#ff6692", "#b6e880",
               "#ff97ff", "#fecb52"]
# Classes of the presence ratio: reds below 1, light yellow around 1, blues
# above (the darkest still readable on the dark page). Each break is the upper bound of its colour (None: no bound).
RATIO_BREAKS = [0.6, 0.8, 0.9, 0.97, 1.03, 1.1, 1.25, 1.5, 2, None]
RATIO_COLORS = ["#7f0000", "#d7301f", "#f46d43", "#fdae61", "#fff3b0", "#c6dbef", "#6baed6", "#2b7bc4",
                "#1652a1", "#0b3580"]
# Continuous scales of the heatmaps and the scatter plot: low, 1, high.
DIVERGING = ["#d7301f", "#fff3b0", "#2171b5"]
# Classes of the share of a GAU's visitors (or residents away) in each province: brighter is more.
SHARE_BREAKS = [0.01, 0.02, 0.05, 0.1, 0.25, None]
SHARE_COLORS = ["#3d2e24", "#6b3d1f", "#a0521b", "#d9701c", "#f79a3e", "#ffd08a"]
PIE_COLORS = ["#ffd08a", "#fdb863", "#f79a3e", "#ec8130", "#d9701c", "#bf5f18", "#a0521b", "#7d4220", "#59636b"]
# Grey of zones without data, and of zones outside what a map shows.
NO_DATA = "#737c84"
BACKGROUND = "#394147"

# Case studies of the report: (level, zone ID, label). Small MITMA municipalities
# are grouped ("agregacion de municipios"); the label names the resort or town.
CASES = {
    "Ski resorts": [("municipios", "25025_AM", "Naut Aran (Baqueira)"), ("municipios", "22059_AM", "Biescas (Formigal, Panticosa)"),
                    ("municipios", "17006_AM", "Alp (La Molina, Masella)"), ("municipios", "18134", "Monachil (Sierra Nevada)"),
                    ("municipios", "22054_AM", "Benasque (Cerler)")],
    "Sun and beach": [("municipios", "03031", "Benidorm"), ("municipios", "03133", "Torrevieja"), ("municipios", "29069", "Marbella"),
                      ("municipios", "35019", "San Bartolomé de Tirajana"), ("municipios", "38001", "Adeje"),
                      ("municipios", "39047", "Noja")],
    "Second homes near Madrid": [("municipios", "28093", "Navacerrada"), ("municipios", "28038", "Cercedilla"),
                                 ("municipios", "45061", "Escalona")],
    "Cities and events": [("municipios", "28079", "Madrid"), ("municipios", "08019", "Barcelona"),
                          ("municipios", "46250", "Valencia (Fallas)"), ("municipios", "41091", "Sevilla (Holy Week)"),
                          ("municipios", "37274", "Salamanca (university)"), ("municipios", "15078", "Santiago de Compostela")],
    "Commuter towns": [("municipios", "28106", "Parla"), ("municipios", "28058", "Fuenlabrada"),
                       ("municipios", "28006", "Alcobendas")],
}
# GAU that can be chosen in the origins section.
ORIGIN_GAUS = [("GAU Madrid", "Madrid"), ("GAU Barcelona", "Barcelona"), ("GAU Valencia", "Valencia"),
               ("GAU Sevilla", "Sevilla"), ("GAU Málaga", "Málaga"), ("GAU Bilbao", "Bilbao"),
               ("GAU Zaragoza", "Zaragoza"), ("GAU Palma de Mallorca", "Palma de Mallorca"),
               ("GAU La Costa del Sol", "Costa del Sol (Marbella)"), ("GAU La Costa Blanca", "Costa Blanca (Benidorm)"),
               ("GAU Torrevieja", "Torrevieja"), ("GAU Santander - Torrelavega", "Santander - Torrelavega"),
               ("GAU Santiago de Compostela", "Santiago de Compostela"), ("25025_AM", "Naut Aran (Baqueira)"),
               ("22059_AM", "Biescas (Formigal, Panticosa)"), ("39047", "Noja")]
# Hourly profiles: districts and municipalities around Madrid, Barcelona and tourist towns.
DAY_NIGHT_GROUPS = {
    "Madrid and surroundings": [
        ("distritos", "2807901", "Madrid Centro"), ("distritos", "2807904", "Madrid Salamanca"),
        ("distritos", "2807905", "Madrid Chamartín"), ("distritos", "2807913", "Madrid Puente de Vallecas"),
        ("municipios", "28006", "Alcobendas"), ("municipios", "28115", "Pozuelo de Alarcón"),
        ("municipios", "28065", "Getafe"), ("municipios", "28106", "Parla")],
    "Barcelona and surroundings": [
        ("distritos", "0801901", "Barcelona Ciutat Vella"), ("distritos", "0801902", "Barcelona Eixample"),
        ("distritos", "0801905", "Barcelona Sarrià-Sant Gervasi"), ("distritos", "0801908", "Barcelona Nou Barris"),
        ("municipios", "08101", "L'Hospitalet de Llobregat"), ("municipios", "08015", "Badalona"),
        ("municipios", "08205", "Sant Cugat del Vallès"), ("municipios", "08169", "El Prat de Llobregat")],
    "Tourist areas and surroundings": [
        ("municipios", "03031", "Benidorm"), ("municipios", "03011", "L'Alfàs del Pi"),
        ("municipios", "03139", "La Vila Joiosa"), ("municipios", "43905", "Salou"),
        ("municipios", "43038", "Cambrils"), ("municipios", "29069", "Marbella"),
        ("municipios", "29901", "Torremolinos"), ("municipios", "17095", "Lloret de Mar")],
}
# Cities of the hourly district map: the districts of the GAU and those around it are drawn.
HOUR_CITIES = [("GAU Madrid", "Madrid"), ("GAU Barcelona", "Barcelona"), ("GAU Valencia", "Valencia"),
               ("GAU Sevilla", "Sevilla"), ("GAU Málaga", "Málaga"), ("GAU Bilbao", "Bilbao"),
               ("GAU Zaragoza", "Zaragoza"), ("GAU Palma de Mallorca", "Palma de Mallorca"),
               ("GAU La Costa Blanca", "Costa Blanca (Benidorm)"), ("GAU La Costa del Sol", "Costa del Sol (Marbella)")]

# Zone analysis: the zone shown first, and the indicators each zone is compared on with Spain. A zone gets the
# high (low) label when it is among the 10 % highest (lowest) zones of Spain with at least MIN_RESIDENTS residents.
# (key, label, format, high label, low label)
DEFAULT_ZONE = "GAU Madrid"
FEATURES = [
    ("weekday", "Ratio on weekday nights", "ratio", "Receives people every night", "Loses people every night"),
    ("weekend", "Ratio on weekend nights", "ratio", None, None),
    ("holiday", "Ratio on holiday nights", "ratio", None, None),
    ("weekend_lift", "Weekend ratio / weekday ratio", "ratio", "Weekend destination",
     "Empties at weekends (work or study place)"),
    ("holiday_lift", "Holiday ratio / weekday ratio", "ratio", "Holiday destination", "Empties on holidays"),
    ("seasonality", "Busiest season / quietest season", "ratio", "Seasonal: busiest in {peak}", None),
    ("neighbour_gap", "Weekend ratio minus its neighbours'", "diff", "Busier than its neighbours at weekends",
     "Quieter than its neighbours at weekends"),
    ("district_spread", "Highest minus lowest district, weekends", "diff", "Very different districts inside", None),
    ("day_peak", "Most people by day / people at night, weekdays", "ratio", "Fills up by day (jobs, study, services)",
     None),
    ("day_low", "Fewest people by day / people at night, weekdays", "ratio", None, "Empties by day (dormitory town)"),
    ("far_visitors", "Weekend visitors from another community", "percent", "Draws visitors from far away", None),
    ("away", "Residents sleeping elsewhere, weekends", "percent", "Its residents often sleep elsewhere", None),
]


def window(alias=""):
    prefix = f"{alias}." if alias else ""
    return f"{prefix}period_start = getvariable('gold_start') AND {prefix}period_end = getvariable('gold_end')"


WINDOW = window()


# ---------------------------------------------------------------------------
# Queries (each returns a pandas DataFrame)
# ---------------------------------------------------------------------------

def zone_names(con):
    """Name and province of every Spanish zone at the five levels."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE zones AS
        WITH districts AS (SELECT * FROM lake.main.silver_dim_zone WHERE NOT is_foreign),
        names AS (
            SELECT 'distritos' AS zone_level, zone_id, zone_name, province_code FROM districts
            UNION ALL
            SELECT 'municipios', m.municipality_id, m.municipality_name,
                   (SELECT max(province_code) FROM districts d WHERE d.municipality_id = m.municipality_id)
            FROM lake.main.silver_dim_municipality m WHERE NOT m.is_foreign
            UNION ALL
            SELECT 'GAU', g.gau_id, g.gau_name, (SELECT max(province_code) FROM districts d WHERE d.gau_id = g.gau_id)
            FROM lake.main.silver_dim_gau g WHERE NOT g.is_foreign
            UNION ALL
            SELECT 'provincias', province_code, province_name, province_code FROM lake.main.silver_dim_province
            UNION ALL
            SELECT 'comunidades', ccaa_code, ccaa, NULL FROM lake.main.silver_dim_ccaa
        )
        SELECT n.zone_level, n.zone_id, replace(n.zone_name, ' agregacion de municipios', ' (group)') AS zone_name,
               n.province_code, p.province_name
        FROM names n LEFT JOIN lake.main.silver_dim_province p USING (province_code)
    """)
    return con.execute("SELECT * FROM zones").fetchdf()


def shapes(con, level, tolerance):
    """Simplified WGS84 polygons (GeoJSON) of the zones of a level; provinces and communities join their municipalities."""
    simplify = f"ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology({{}}, {tolerance}), 'EPSG:3042', 'EPSG:4326'))"
    if level == "distritos":
        query = f"SELECT zone_id, {simplify.format('geom')} AS geojson FROM lake.main.silver_dim_zone WHERE NOT is_foreign"
    elif level == "municipios":
        query = f"""SELECT municipality_id AS zone_id, {simplify.format('geom')} AS geojson
                    FROM lake.main.silver_dim_municipality WHERE NOT is_foreign"""
    elif level == "GAU":
        query = f"SELECT gau_id AS zone_id, {simplify.format('geom')} AS geojson FROM lake.main.silver_dim_gau WHERE NOT is_foreign"
    else:
        code = "province_code" if level == "provincias" else "ccaa_code"
        query = f"""
            SELECT d.{code} AS zone_id, {simplify.format('ST_Union_Agg(m.geom)')} AS geojson
            FROM lake.main.silver_dim_municipality m
            JOIN (SELECT DISTINCT municipality_id, {code} FROM lake.main.silver_dim_zone
                  WHERE NOT is_foreign AND {code} IS NOT NULL) d USING (municipality_id)
            GROUP BY ALL"""
    return con.execute(query).fetchdf()


def periods(con):
    """Seasons of one year and calendar years of the window, in time order, with their first and last night."""
    rows = con.execute(f"""
        WITH nights AS (
            SELECT DISTINCT date, season, season_year FROM lake.main.gold_floating_population
            WHERE {WINDOW} AND zone_level = 'comunidades'
        )
        SELECT * FROM (
            SELECT season, season_year, min(date) AS first, max(date) AS last, count(*) AS nights FROM nights GROUP BY ALL
            UNION ALL
            SELECT 'year', year(date)::VARCHAR, min(date), max(date), count(*) FROM nights GROUP BY ALL
        ) ORDER BY season = 'year', first
    """).fetchdf()
    rows["key"] = rows.season + "|" + rows.season_year
    rows["label"] = [f"{'Whole year' if r.season == 'year' else r.season.title()} {r.season_year} "
                     f"({r.first:%d %b} – {r.last:%d %b})" for r in rows.itertuples()]
    return rows


def national_timeline(con):
    """Share of residents sleeping outside their zone, per night and level, and the national holidays."""
    nights = con.execute(f"""
        SELECT zone_level, date, sum(residents_away) / sum(residents) AS away_share
        FROM lake.main.gold_floating_population WHERE {WINDOW} AND zone_level IN {REGION_LEVELS}
        GROUP BY ALL ORDER BY date
    """).fetchdf()
    holidays = con.execute("""
        SELECT date, any_value(holiday_name) AS name FROM lake.main.silver_holidays
        WHERE date BETWEEN getvariable('gold_start') AND getvariable('gold_end')
        GROUP BY date HAVING count(DISTINCT ccaa_code) >= 10 ORDER BY date
    """).fetchdf()
    return nights, holidays


def patterns(con, levels, basis="calendar"):
    """Pattern averages of every zone of the levels, period and pattern, with the zone's name."""
    return con.execute(f"""
        SELECT p.zone_level, p.zone_id, z.zone_name, z.province_name, p.season, p.season_year,
               p.season || '|' || p.season_year AS period, p.pattern, p.nights, p.ratio_nights, p.avg_residents,
               p.avg_people_present, p.avg_visitors, p.avg_residents_away, p.presence_ratio, p.max_presence_ratio,
               p.peak_date
        FROM lake.main.gold_floating_patterns p JOIN zones z USING (zone_level, zone_id)
        WHERE {window('p')} AND p.pattern_basis = ? AND p.zone_level IN ({', '.join(f"'{l}'" for l in levels)})
    """, [basis]).fetchdf()


def nightly_values(con, level):
    return con.execute(f"""
        SELECT zone_id, date, presence_ratio, people_present, residents FROM lake.main.gold_floating_population
        WHERE {WINDOW} AND zone_level = ? ORDER BY date
    """, [level]).fetchdf()


def case_nights(con, cases):
    values = ", ".join(f"('{level}', '{zone}')" for level, zone, _ in cases)
    return con.execute(f"""
        SELECT zone_level, zone_id, date, day_type, presence_ratio, people_present, residents
        FROM lake.main.gold_floating_population
        WHERE {WINDOW} AND (zone_level, zone_id) IN ({values}) ORDER BY date
    """).fetchdf()


def gau_flows(con, gau_ids):
    values = ", ".join(f"'{zone}'" for zone in gau_ids)
    return con.execute(f"""
        SELECT f.zone_id, f.season || '|' || f.season_year AS period, f.day_type, f.direction, f.province_code,
               p.province_name, f.flow_scope, f.avg_people, f.people_share
        FROM lake.main.gold_floating_flows f JOIN lake.main.silver_dim_province p USING (province_code)
        WHERE {window('f')} AND f.zone_level = 'GAU' AND f.zone_id IN ({values})
    """).fetchdf()


def daytime(con):
    """People at every hour relative to the people sleeping in the zone, per day type."""
    return con.execute(f"""
        SELECT zone_level, zone_id, day_type, hour_of_day, avg_night_people, avg_people_present,
               avg_people_present / nullif(avg_night_people, 0) AS day_night_ratio
        FROM lake.main.gold_daytime_presence WHERE {WINDOW}
    """).fetchdf()


def district_zones(con):
    """The GAU-level zone (a GAU, or a municipality outside one) of every Spanish district."""
    return dict(con.execute("SELECT zone_id, gau_id FROM lake.main.silver_dim_zone WHERE NOT is_foreign").fetchall())


def gau_neighbours(con):
    """Pairs of GAU-level zones less than 300 m apart (simplified polygons): the neighbours of each zone."""
    return con.execute("""
        WITH g AS (SELECT gau_id, ST_SimplifyPreserveTopology(geom, 50) AS geom
                   FROM lake.main.silver_dim_gau WHERE NOT is_foreign)
        SELECT a.gau_id AS zone_id, b.gau_id AS neighbour
        FROM g a JOIN g b ON a.gau_id <> b.gau_id AND ST_DWithin(a.geom, b.geom, 300)
    """).fetchdf()


def whole_window_flows(con):
    """Flows of every GAU-level zone over the whole window."""
    return con.execute(f"""
        SELECT zone_id, day_type, direction, province_code, flow_scope, avg_people, people_share
        FROM lake.main.gold_floating_flows
        WHERE {WINDOW} AND zone_level = 'GAU' AND season = 'year' AND season_year = 'all'
    """).fetchdf()


def zone_metrics(con):
    """INE residents and population-weighted income per person of every municipality, from the district metrics."""
    return con.execute("""
        SELECT z.municipality_id AS zone_id, sum(m.population) AS ine_population,
               sum(m.population * m.mean_income_per_person) / nullif(sum(m.population)
                   FILTER (WHERE m.mean_income_per_person IS NOT NULL), 0) AS income_per_person
        FROM lake.main.silver_zone_metrics m JOIN lake.main.silver_dim_zone z USING (zone_id)
        WHERE NOT z.is_foreign GROUP BY ALL
    """).fetchdf()


# ---------------------------------------------------------------------------
# Values for the page: plain lists, rounded to keep the file small
# ---------------------------------------------------------------------------

def decimals(values, digits=4):
    return [None if pd.isna(value) else round(float(value), digits) for value in values]


def whole(values):
    return [None if pd.isna(value) else int(round(float(value))) for value in values]


def day_text(values):
    return [None if pd.isna(value) else f"{value:%Y-%m-%d}" for value in values]


def ratio_code(value):
    """Map ratios travel as integers (hundredths); null is no data."""
    return None if value is None or pd.isna(value) else int(round(value * 100))


# ---------------------------------------------------------------------------
# Map data for the canvas maps
# ---------------------------------------------------------------------------

COS_40 = math.cos(math.radians(40))
CANARY_SHIFT = (5.2, 6.7)  # degrees of longitude and latitude: the Canary Islands drawn south-west of the peninsula


def project(lon, lat):
    """Equirectangular projection at 40° N in thousandths of a degree; the Canary Islands are moved closer."""
    if lat < 31:
        lon, lat = lon + CANARY_SHIFT[0], lat + CANARY_SHIFT[1]
    return round(lon * COS_40 * 1000), round(lat * 1000)


def geo(frame, names, level):
    """{ids, names, rings} for the map script: the rings of a zone are flat [x0, y0, x1, y1, …] lists."""
    level_names = names[names.zone_level == level].set_index("zone_id")
    ids, labels, rings = [], [], []
    for row in frame.sort_values("zone_id").itertuples():
        if row.geojson is None or row.zone_id not in level_names.index:
            continue
        shape = json.loads(row.geojson)
        polygons = shape["coordinates"] if shape["type"] == "MultiPolygon" else [shape["coordinates"]]
        zone_rings = []
        for polygon in polygons:
            for ring in polygon:
                flat, last = [], None
                for lon, lat in ring:
                    point = project(lon, lat)
                    if point != last:
                        flat.extend(point)
                        last = point
                if len(flat) >= 6:
                    zone_rings.append(flat)
        name = level_names.loc[row.zone_id]
        province = (name.province_name if level in ("distritos", "municipios", "GAU")
                    and isinstance(name.province_name, str) else "")
        ids.append(row.zone_id)
        labels.append(name.zone_name + (f" ({province})" if province else ""))
        rings.append(zone_rings)
    return {"ids": ids, "names": labels, "rings": rings}


def bbox(rings):
    """Extent of a zone in map coordinates (y grows upwards)."""
    xs = [x for ring in rings for x in ring[0::2]]
    ys = [y for ring in rings for y in ring[1::2]]
    return [min(xs), min(ys), max(xs), max(ys)]


def ratio_map_data(calendar_rows, shape, period_rows):
    """Per period and night type, for every GAU in map order: ratio, people sleeping, residents, visitors,
    residents away and nights."""
    data = {}
    for key in period_rows.key:
        rows = calendar_rows[calendar_rows.period == key]
        data[key] = {}
        for day_type in DAY_TYPES:
            day = rows[rows.pattern == day_type].set_index("zone_id").reindex(shape["ids"])
            data[key][day_type] = {"r": [ratio_code(v) for v in day.presence_ratio], "p": whole(day.avg_people_present),
                                   "n": whole(day.avg_residents), "v": whole(day.avg_visitors),
                                   "a": whole(day.avg_residents_away), "k": whole(day.nights)}
    return data


def nights_data(nightly, shape):
    """Frames of the night-by-night map: ratio, people sleeping and residents per zone and night."""
    wide = {column: nightly.pivot(index="date", columns="zone_id", values=column).reindex(columns=shape["ids"])
            for column in ("presence_ratio", "people_present", "residents")}
    return {"dates": day_text(wide["presence_ratio"].index),
            "r": [[ratio_code(v) for v in row] for row in wide["presence_ratio"].itertuples(index=False)],
            "p": [whole(row) for row in wide["people_present"].itertuples(index=False)],
            "n": [whole(row) for row in wide["residents"].itertuples(index=False)]}


def flows_data(flows):
    """Per GAU, period, night type and direction: {province code: [people per night, share, scope]}."""
    data = {}
    for row in flows.itertuples():
        (data.setdefault(row.zone_id, {}).setdefault(row.period, {}).setdefault(row.day_type, {})
         .setdefault(row.direction, {}))[row.province_code] = [round(row.avg_people, 1), round(row.people_share, 4),
                                                               row.flow_scope]
    return data


def city_areas(districts, gau):
    """Districts coloured in the hourly map: per city, those whose centre is in the GAU's extent widened by a fifth
    (at least about 15 km) on every side."""
    centres = []
    for rings in districts["rings"]:
        x0, y0, x1, y1 = bbox(rings)
        centres.append(((x0 + x1) / 2, (y0 + y1) / 2))
    cities = []
    for zone, label in HOUR_CITIES:
        if zone not in gau["ids"]:
            continue
        x0, y0, x1, y1 = bbox(gau["rings"][gau["ids"].index(zone)])
        margin = max(0.2 * max(x1 - x0, y1 - y0), 150)
        box = [x0 - margin, y0 - margin, x1 + margin, y1 + margin]
        members = [i for i, (x, y) in enumerate(centres) if box[0] <= x <= box[2] and box[1] <= y <= box[3]]
        cities.append({"key": zone, "label": label, "box": box, "zones": members})
    return cities


def daytime_data(profiles, shape, cities):
    """Frames of the hourly district map, per day type: 00:00 (the night) and the end of each hour."""
    districts = profiles[profiles.zone_level == "distritos"]
    ratio, people = {}, {}
    for day_type in DAY_TYPES:
        rows = districts[districts.day_type == day_type]
        if rows.empty:
            continue
        wide = rows.pivot(index="hour_of_day", columns="zone_id", values="day_night_ratio").reindex(columns=shape["ids"])
        present = rows.pivot(index="hour_of_day", columns="zone_id", values="avg_people_present").reindex(
            columns=shape["ids"])
        night = rows.groupby("zone_id").avg_night_people.first().reindex(shape["ids"])
        ratio[day_type] = ([[100 if wide[zone].notna().any() else None for zone in shape["ids"]]]
                           + [[ratio_code(v) for v in row] for row in wide.itertuples(index=False)])
        people[day_type] = [whole(night)] + [whole(row) for row in present.itertuples(index=False)]
    return {"cities": cities, "ratio": ratio, "people": people}


def emptying_rows(calendar_rows, period_rows):
    """Municipalities over 20,000 residents with the lowest ratio, per period and night type."""
    large = calendar_rows[(calendar_rows.zone_level == "municipios") & calendar_rows.presence_ratio.notna()
                          & (calendar_rows.avg_residents >= MIN_EMPTYING_RESIDENTS)]
    return {key: {day_type: large[(large.period == key) & (large.pattern == day_type)].nsmallest(10, "presence_ratio")
                  for day_type in DAY_TYPES} for key in period_rows.key}


def emptying_data(tables, shape):
    """Rows of the emptying tables: [map position, name, province, residents, people, ratio, highest, peak, nights]."""
    return {key: {day_type: [[shape["ids"].index(r.zone_id), r.zone_name,
                              r.province_name if isinstance(r.province_name, str) else "", round(r.avg_residents),
                              round(r.avg_people_present), round(r.presence_ratio, 4),
                              None if pd.isna(r.max_presence_ratio) else round(r.max_presence_ratio, 4),
                              day_text([r.peak_date])[0], int(r.nights)]
                             for r in rows.itertuples() if r.zone_id in shape["ids"]]
                  for day_type, rows in days.items()} for key, days in tables.items()}


# ---------------------------------------------------------------------------
# Zone analysis: every GAU-level zone against Spain, its neighbours and its districts
# ---------------------------------------------------------------------------

def percentiles(values, reference):
    """Share (0-100) of the reference zones at or below each value."""
    ranked = np.sort(reference.dropna().to_numpy())
    return [None if pd.isna(v) or not len(ranked) else int(round(100 * np.searchsorted(ranked, v, side="right")
                                                                 / len(ranked))) for v in values]


def zone_features(gau, ids, district_rows, district_gau, neighbours, profiles, flows):
    """One row per zone with the FEATURES of the whole window, and the busiest season."""
    whole = gau[gau.period == "year|all"]

    def wide(rows, column):
        return rows.pivot(index="zone_id", columns="pattern", values=column).reindex(index=ids, columns=list(DAY_TYPES))
    ratio, residents = wide(whole, "presence_ratio"), wide(whole, "avg_residents")
    features = pd.DataFrame(index=pd.Index(ids, name="zone_id"))
    for day_type in DAY_TYPES:
        features[day_type] = ratio[day_type]
    features["weekend_lift"] = ratio.weekend / ratio.weekday
    features["holiday_lift"] = ratio.holiday / ratio.weekday
    features["away"] = wide(whole, "avg_residents_away").weekend / residents.weekend

    # Ratio of each season over all years: its night types averaged by their nights.
    seasons = gau[gau.season.isin(SEASONS) & (gau.season_year == "all")].dropna(subset=["presence_ratio"])
    seasons = seasons.assign(weighted=seasons.presence_ratio * seasons.nights).groupby(["zone_id", "season"])
    season_ratio = (seasons.weighted.sum() / seasons.nights.sum()).unstack().reindex(
        index=ids, columns=[season for season in SEASONS if (gau.period == f"{season}|all").any()])
    features["seasonality"] = (season_ratio.max(axis=1) / season_ratio.min(axis=1)
                               if season_ratio.shape[1] >= 2 else np.nan)
    peak = season_ratio.fillna(-1).idxmax(axis=1).where(season_ratio.notna().any(axis=1))

    # Neighbours: their weekend ratio, weighted by their residents.
    pairs = neighbours.join(ratio.weekend.rename("ratio"), on="neighbour").join(
        residents.weekend.rename("residents"), on="neighbour").dropna()
    pairs = pairs.assign(weighted=pairs.ratio * pairs.residents).groupby("zone_id")
    features["neighbour_gap"] = ratio.weekend - (pairs.weighted.sum() / pairs.residents.sum()).reindex(ids)

    # Districts inside: highest minus lowest weekend ratio, over districts of 500 residents or more.
    inside = district_rows[(district_rows.period == "year|all") & (district_rows.pattern == "weekend")
                           & (district_rows.avg_residents >= 500)].dropna(subset=["presence_ratio"])
    inside = inside.assign(zone=inside.zone_id.map(district_gau)).groupby("zone").presence_ratio
    features["district_spread"] = (inside.max() - inside.min()).where(inside.count() >= 2).reindex(ids)

    # Daytime on weekdays: the fullest and emptiest hour against the people who slept there.
    hours = profiles[(profiles.zone_level == "GAU") & (profiles.day_type == "weekday")].groupby("zone_id").day_night_ratio
    features["day_peak"], features["day_low"] = hours.max().reindex(ids), hours.min().reindex(ids)

    # Weekend visitors who live in another community.
    inbound = flows[(flows.direction == "inbound") & (flows.day_type == "weekend")]
    far = inbound[inbound.flow_scope == "other_community"].groupby("zone_id").people_share.sum()
    features["far_visitors"] = far.reindex(inbound.zone_id.unique()).fillna(0).reindex(ids)
    return features, peak, residents.weekday


def zone_analysis(gau, ids, district_rows, district_gau, district_ids, neighbours, profiles, flows, provinces,
                  gau_nightly, night_dates):
    """Everything the zone section shows, for every zone in map order, and the Spanish reference values."""
    position = {zone: i for i, zone in enumerate(ids)}
    features, peak, residents = zone_features(gau, ids, district_rows, district_gau, neighbours, profiles, flows)
    reference = residents >= MIN_RESIDENTS

    values, ranks, medians = {}, {}, {}
    for key, *_ in FEATURES:
        values[key] = decimals(features[key])
        ranks[key] = percentiles(features[key], features.loc[reference, key])
        median = features.loc[reference, key].median()
        medians[key] = None if pd.isna(median) else round(float(median), 4)
    tags = []
    for i, zone in enumerate(ids):
        zone_tags = []
        for key, label, _, high, low in FEATURES:
            rank = ranks[key][i]
            if rank is not None and high and rank >= 90:
                zone_tags.append([high.format(peak=peak.iloc[i]), key, "high"])
            elif rank is not None and low and rank <= 10:
                zone_tags.append([low, key, "low"])
        tags.append(zone_tags)

    seasons = [season for season in SEASONS if (gau.period == f"{season}|all").any()]
    season_tables = {season: gau[gau.period == f"{season}|all"].pivot(
        index="zone_id", columns="pattern", values="presence_ratio").reindex(index=ids, columns=list(DAY_TYPES))
        for season in seasons}
    hourly, hourly_median = {}, {}
    for day_type in DAY_TYPES:
        table = profiles[(profiles.zone_level == "GAU") & (profiles.day_type == day_type)].pivot(
            index="zone_id", columns="hour_of_day", values="day_night_ratio").reindex(index=ids, columns=range(24))
        hourly[day_type] = [decimals(row, 3) for row in table.itertuples(index=False)]
        hourly_median[day_type] = decimals(table[reference.to_numpy()].median())

    province = {code: i for i, code in enumerate(provinces)}
    flows = flows.sort_values("avg_people", ascending=False)
    top = flows.groupby(["zone_id", "day_type", "direction"]).head(5)
    scopes = flows.groupby(["zone_id", "day_type", "direction", "flow_scope"]).people_share.sum().unstack()
    scopes = scopes.reindex(columns=["same_province", "same_community", "other_community"]).fillna(0)
    flow_data, scope_median = {}, {}
    for day_type in DAY_TYPES:
        for direction in ("inbound", "outbound"):
            rows = top[(top.day_type == day_type) & (top.direction == direction)]
            lists = {zone: [] for zone in ids}
            for row in rows.itertuples():
                if row.zone_id in lists:
                    lists[row.zone_id].append([province[row.province_code], round(row.avg_people),
                                               round(row.people_share, 4)])
            try:
                shares = scopes.xs((day_type, direction), level=("day_type", "direction")).reindex(ids)
            except KeyError:
                shares = pd.DataFrame(np.nan, index=ids, columns=scopes.columns)
            flow_data.setdefault(day_type, {})[direction] = {
                "top": [lists[zone] for zone in ids],
                "scopes": [None if row.isna().any() else decimals(row, 3) for _, row in shares.iterrows()]}
            scope_median.setdefault(day_type, {})[direction] = decimals(shares[reference.to_numpy()].median(), 3)

    districts = district_rows[district_rows.period == "year|all"]
    district_ratio = districts.pivot(index="zone_id", columns="pattern", values="presence_ratio").reindex(
        index=district_ids, columns=list(DAY_TYPES))
    district_people = districts.pivot(index="zone_id", columns="pattern", values="avg_people_present").reindex(
        index=district_ids, columns=list(DAY_TYPES))
    nightly = gau_nightly[gau_nightly.zone_id.isin(features.index[reference])]
    return {
        "features": [{"key": key, "label": label, "format": kind} for key, label, kind, *_ in FEATURES],
        "values": values, "pct": ranks, "median": medians, "tags": tags,
        "ratio": {day_type: [ratio_code(v) for v in features[day_type]] for day_type in DAY_TYPES},
        "residents": whole(residents),
        "neighbours": [[position[n] for n in neighbours[neighbours.zone_id == zone].neighbour if n in position]
                       for zone in ids],
        "districtZone": [position.get(district_gau.get(zone), -1) for zone in district_ids],
        "districtRatio": {day_type: [ratio_code(v) for v in district_ratio[day_type]] for day_type in DAY_TYPES},
        "districtPeople": {day_type: whole(district_people[day_type]) for day_type in DAY_TYPES},
        "districtResidents": whole(districts.pivot(index="zone_id", columns="pattern", values="avg_residents")
                                   .reindex(index=district_ids, columns=list(DAY_TYPES)).weekday),
        "seasons": seasons,
        "seasonRatio": {day_type: [[ratio_code(season_tables[season].at[zone, day_type]) for season in seasons]
                                   for zone in ids] for day_type in DAY_TYPES},
        "seasonMedian": {day_type: [None if pd.isna(m) else round(float(m), 4) for m in
                                    (season_tables[season].loc[reference.to_numpy(), day_type].median()
                                     for season in seasons)] for day_type in DAY_TYPES},
        "hourly": hourly, "hourlyMedian": hourly_median,
        "flows": flow_data, "scopeMedian": scope_median,
        "nightMedian": decimals(nightly.assign(day=day_text(nightly.date)).groupby("day").presence_ratio.median()
                                .reindex(night_dates)),
    }


# ---------------------------------------------------------------------------
# Charts: each function returns the description the page script draws
# ---------------------------------------------------------------------------

def timeline_chart(nights, holidays):
    series = [{"name": LEVEL_LABELS[level], "color": LINE_COLORS[index], "mode": "lines",
               "x": day_text(nights[nights.zone_level == level].date),
               "y": decimals(nights[nights.zone_level == level].away_share)}
              for index, level in enumerate(REGION_LEVELS)]
    return {"height": 420, "series": series, "vlines": day_text(holidays.date),
            "x": {"type": "date", "title": "Night (dated by the morning after)"},
            "y": {"title": "Residents sleeping outside their zone", "format": "percent"},
            "tip": "<b>{name}</b><br>{x:date}: {y:%}"}


def case_chart(nights, cases, period_rows):
    """One line per case-study zone; the page switches the group and the season or year shown."""
    groups = {}
    for group, members in cases.items():
        groups[group] = []
        for index, (level, zone, label) in enumerate(members):
            rows = nights[(nights.zone_level == level) & (nights.zone_id == zone)]
            groups[group].append({"name": label, "color": LINE_COLORS[index % len(LINE_COLORS)], "mode": "lines",
                                  "x": day_text(rows.date), "y": decimals(rows.presence_ratio),
                                  "c": [whole(rows.people_present), whole(rows.residents)]})
    ranges = {row.key: [f"{row.first:%Y-%m-%d}", f"{row.last:%Y-%m-%d}"] for row in period_rows.itertuples()}
    spec = {"height": 500, "x": {"type": "date"}, "y": {"title": "People sleeping / residents"}, "hlines": [1],
            "tip": "<b>{name}</b><br>{x:date}: ratio {y:.2f}<br>{c0:,} present / {c1:,} residents"}
    return {"spec": spec, "groups": groups, "ranges": ranges}


def season_options(calendar_rows):
    """Seasons over all years present in the window, then the whole window."""
    present = set(calendar_rows.period)
    return ([(f"{season}|all", f"{season.title()} (all years)") for season in SEASONS if f"{season}|all" in present]
            + [("year|all", "Whole window")])


def weekday_weekend_scatter(calendar_rows):
    """Each municipality on weekday versus weekend nights, per season."""
    specs = {}
    for key, label in season_options(calendar_rows):
        rows = calendar_rows[(calendar_rows.period == key) & (calendar_rows.zone_level == "municipios")]
        wide = rows.pivot_table(index=["zone_id", "zone_name", "province_name"], columns="pattern",
                                values="presence_ratio").reset_index()
        residents = rows[rows.pattern == "weekday"].set_index("zone_id").avg_residents
        wide["residents"] = wide.zone_id.map(residents)
        wide = wide.dropna(subset=["weekday", "weekend", "residents"])
        wide = wide[wide.residents >= MIN_RESIDENTS]
        series = {"name": label, "mode": "markers", "x": decimals(wide.weekday), "y": decimals(wide.weekend),
                  "size": decimals(4 + 18 * (wide.residents / wide.residents.max()) ** 0.5, 1),
                  "colors": decimals(wide.weekend / wide.weekday), "opacity": 0.7,
                  "c": [list(wide.zone_name + " (" + wide.province_name.fillna("") + ")"), whole(wide.residents)]}
        specs[key] = {"height": 580, "legend": False, "series": [series], "diagonal": True,
                      "x": {"type": "log", "title": "Weekday nights: people / residents"},
                      "y": {"type": "log", "title": "Weekend nights: people / residents"},
                      "colorbar": {"title": "Weekend /<br>weekday", "min": 0.8, "mid": 1, "max": 1.25,
                                   "colors": [DIVERGING[0], "#dddddd", DIVERGING[2]]},
                      "tip": "{c0}<br>weekday {x:.2f}, weekend {y:.2f}<br>{c1:,} residents"}
    return specs


def week_heatmap(week_rows, calendar_rows, cases):
    """Ratio of the case-study zones by date of the night, per season."""
    order = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "holiday"]
    labels = [(level, zone, label) for members in cases.values() for level, zone, label in members]
    specs = {}
    for key, _ in season_options(calendar_rows):
        rows = week_rows[week_rows.period == key]
        values = []
        for level, zone, _ in labels:
            ratios = rows[(rows.zone_level == level) & (rows.zone_id == zone)].set_index("pattern").presence_ratio
            values.append(decimals([ratios.get(day) for day in order]))
        specs[key] = {"height": 160 + 26 * len(labels), "rows": [label for *_, label in labels],
                      "cols": [day.title() for day in order], "z": values, "top_down": True,
                      "zmin": 0.6, "zmax": 1.4, "colors": DIVERGING, "colorbar": "Ratio", "cell": "{z:.2f}",
                      "tip": "{row}, {col} date: {z:.2f}", "x": "Date of the night (Saturday = Friday night)"}
    return specs


def day_night_chart(profiles):
    """Hourly profiles of the case districts and municipalities, per day type and group."""
    specs = {}
    for day_type in ("weekday", "weekend"):
        specs[day_type] = {}
        for group, members in DAY_NIGHT_GROUPS.items():
            series = []
            for index, (level, zone, label) in enumerate(members):
                rows = profiles[(profiles.zone_level == level) & (profiles.zone_id == zone)
                                & (profiles.day_type == day_type)].sort_values("hour_of_day")
                series.append({"name": label, "color": LINE_COLORS[index % len(LINE_COLORS)], "mode": "lines",
                               "x": [int(hour) + 1 for hour in rows.hour_of_day], "y": decimals(rows.day_night_ratio),
                               "c": [whole(rows.avg_people_present)]})
            specs[day_type][group] = {
                "height": 480, "series": series, "hlines": [1],
                "x": {"title": "Hour of the day (end of hour)", "dtick": 3, "range": [1, 24]},
                "y": {"title": "People in the zone / people sleeping there"},
                "tip": "<b>{name}</b><br>{x}:00, {y:.2f} × night ({c0:,} people)"}
    return specs


def table(frame):
    def cell(value):
        if isinstance(value, float):
            return f"{value:,.0f}" if abs(value) >= 100 else f"{value:,.2f}"
        return value
    return f'<div class="table">{frame.map(cell).to_html(index=False, border=0, na_rep="–")}</div>'


def size_income(calendar_rows, metrics):
    """Median ratio by deciles of income and of residents, the two crossed, and rank correlations."""
    rows = calendar_rows[(calendar_rows.zone_level == "municipios") & (calendar_rows.period == "year|all")
                         & (calendar_rows.avg_residents >= MIN_RESIDENTS) & calendar_rows.presence_ratio.notna()]
    rows = rows.merge(metrics, on="zone_id", how="left").dropna(subset=["income_per_person"])
    zones = rows.drop_duplicates("zone_id").set_index("zone_id")
    zones["income_decile"] = pd.qcut(zones.income_per_person, 10, labels=False) + 1
    zones["size_decile"] = pd.qcut(zones.avg_residents.rank(method="first"), 10, labels=False) + 1
    zones["income_quintile"] = (zones.income_decile + 1) // 2
    zones["size_quintile"] = (zones.size_decile + 1) // 2
    rows = rows.join(zones[["income_decile", "size_decile", "income_quintile", "size_quintile"]], on="zone_id")

    def decile_chart(column, value, title):
        ranges = zones.groupby(column)[value].agg(["min", "max"])
        series = []
        for pattern in DAY_TYPES:
            stats = rows[rows.pattern == pattern].groupby(column).presence_ratio.describe()
            if stats.empty:
                continue
            series.append({"name": f"{pattern} nights", "color": COLORS[pattern], "mode": "lines+markers",
                           "x": [int(decile) for decile in stats.index], "y": decimals(stats["50%"]),
                           "err": [decimals(stats["25%"]), decimals(stats["75%"])],
                           "c": [whole(ranges.loc[stats.index, "min"]), whole(ranges.loc[stats.index, "max"]),
                                 whole(stats["count"])]})
        return {"height": 420, "series": series, "hlines": [1], "x": {"title": title, "dtick": 1},
                "y": {"title": "Median presence ratio"},
                "tip": "<b>{name}</b><br>Decile {x}: median {y:.2f}<br>{c0:,} – {c1:,}<br>{c2} municipalities"}

    weekend = rows[rows.pattern == "weekend"]
    grid = weekend.pivot_table(index="size_quintile", columns="income_quintile", values="presence_ratio",
                               aggfunc="median")
    counts = weekend.pivot_table(index="size_quintile", columns="income_quintile", values="presence_ratio",
                                 aggfunc="count").reindex(index=grid.index, columns=grid.columns).fillna(0)
    heatmap = {"height": 420, "rows": [f"Size Q{q}" for q in grid.index], "cols": [f"Income Q{q}" for q in grid.columns],
               "z": [decimals(row) for row in grid.values], "text": [whole(row) for row in counts.values],
               "zmin": 0.85, "zmax": 1.15, "colors": DIVERGING, "colorbar": "Ratio", "cell": "{z:.2f}<br>n={t}",
               "tip": "{row}, {col}: median {z:.2f} ({t} municipalities)",
               "x": "Income per person quintile (Q1 lowest)", "y": "Residents quintile (Q1 smallest)"}

    def spearman(frame):
        return frame.income_per_person.rank().corr(frame.presence_ratio.rank()) if len(frame) > 10 else None
    correlations = []
    for pattern in DAY_TYPES:
        frame = rows[rows.pattern == pattern]
        if frame.empty:
            continue
        within = [spearman(frame[frame.size_quintile == q]) for q in range(1, 6)]
        correlations.append({"Nights": pattern, "All municipalities": spearman(frame),
                             **{f"Size Q{q}": value for q, value in zip(range(1, 6), within)}})
    correlation_table = pd.DataFrame(correlations)
    return {"income": decile_chart("income_decile", "income_per_person", "Income decile (1 = lowest)"),
            "size": decile_chart("size_decile", "avg_residents", "Residents decile (1 = smallest)"),
            "heatmap": heatmap, "table": table(correlation_table.round(2)),
            "count": len(zones), "rows": correlation_table}


# ---------------------------------------------------------------------------
# HTML helpers
# ---------------------------------------------------------------------------

def legend(breaks, colors, percent=False):
    """The colour classes of a map; the last item is the no-data grey."""
    def text(value):
        return f"{value:.0%}" if percent else f"{value:g}"
    bounds = [None, *breaks[:-1]]
    items = "".join(
        f'<span><i style="background:{color}"></i>'
        f'{"below " + text(high) if low is None else ("above " + text(low) if high is None else f"{text(low)}–{text(high)}")}</span>'
        for low, high, color in zip(bounds, breaks, colors))
    return f'<p class="legend">{items}<span><i style="background:{NO_DATA}"></i>no data</span></p>'


def buttons(group, options, active):
    """A row of tab buttons; the page script shows the panels of the same group whose key matches."""
    return f'<div class="tabs" data-group="{group}">' + "".join(
        f'<button data-key="{escape(key)}"{" class=on" if key == active else ""}>{escape(label)}</button>'
        for key, label in options) + "</div>"


def select(group, options, active):
    return f'<select class="switch" data-group="{group}">' + "".join(
        f'<option value="{escape(key)}"{" selected" if key == active else ""}>{escape(label)}</option>'
        for key, label in options) + "</select>"


def panels(group, items, active):
    """Panels of a tab group: only the active one is shown."""
    return "".join(f'<div class="panel" data-group="{group}" data-key="{escape(key)}"'
                   f'{"" if key == active else " hidden"}>{html}</div>' for key, html in items)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

STYLE = """
  :root { --page: #14181b; --panel: #1d2226; --raised: #262c31; --line: #353d43; --text: #e4e9ec; --muted: #9ba7af;
          --accent: #3ecf8e; --map: #20262a; --grid: #2c3338 }
  * { border-radius: 0 }
  body { margin: 0; color: var(--text); background: var(--page); font: 16px/1.55 system-ui, sans-serif }
  header { background: #0f1215; border-bottom: 3px solid var(--accent); padding: 2rem max(1.25rem, calc((100% - 68rem)/2)) }
  header h1 { margin: 0 0 .3rem; letter-spacing: .01em }
  header p { color: var(--muted); margin: .3rem 0 }
  main { max-width: 74rem; margin: auto; padding: 0 1rem 2rem }
  section { background: var(--panel); border: 1px solid var(--line); padding: clamp(1rem, 3vw, 2rem); margin: 1rem 0 }
  h2 { border-left: 4px solid var(--accent); padding-left: .7rem; margin-top: 0 }
  h3 { margin: 1.8rem 0 .4rem }
  h4 { color: var(--muted); margin: 1rem 0 .3rem; font-weight: 600 }
  a, code { color: var(--accent) }
  nav a { margin-right: 1.2rem; text-decoration: none; font-weight: 600 }
  nav a:hover { text-decoration: underline }
  .note { color: var(--muted); font-size: .94rem }
  .kpis { display: flex; gap: 1rem; flex-wrap: wrap }
  .kpi { flex: 1 1 12rem; background: var(--raised); border-left: 3px solid var(--accent); padding: .8rem 1rem; color: var(--muted) }
  .kpi strong { display: block; font-size: 1.6rem; color: var(--text) }
  .table { overflow-x: auto }
  table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; margin: .5rem 0 1rem; font-size: .9rem }
  th, td { text-align: left; padding: .3rem .5rem; border-bottom: 1px solid var(--line) }
  th { background: var(--raised); color: var(--text) }
  .legend { display: flex; flex-wrap: wrap; gap: .3rem 1rem; font-size: .86rem; margin: .4rem 0 1rem; color: var(--muted) }
  .legend i { display: inline-block; width: 1.1rem; height: .8rem; margin-right: .3rem; vertical-align: -1px;
              border: 1px solid var(--line) }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(30rem, 1fr)); gap: 0 1.2rem }
  .grid > * { min-width: 0 }
  .controls { display: flex; flex-wrap: wrap; gap: .5rem 1rem; align-items: center; margin: .6rem 0 }
  .tabs { display: inline-flex; flex-wrap: wrap; gap: .3rem; margin: .4rem 0 }
  .tabs button, .player button { border: 1px solid var(--line); background: var(--raised); color: var(--text);
      padding: .25rem .75rem; font: inherit; font-size: .9rem; cursor: pointer }
  .tabs button:hover, .player button:hover { border-color: var(--accent) }
  .tabs button.on, .player button.on { background: var(--accent); color: #0b1a12; border-color: var(--accent); font-weight: 600 }
  select, input { font: inherit; font-size: .9rem; padding: .25rem .45rem; border: 1px solid var(--line);
                  background: var(--raised); color: var(--text) }
  select:focus, input:focus { outline: 1px solid var(--accent) }
  .player { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem 1rem; margin: .5rem 0 }
  .player input[type=range] { flex: 1 1 16rem; accent-color: var(--accent); padding: 0; border: 0; background: none }
  .player .frame { min-width: 12rem; font-weight: 600; font-variant-numeric: tabular-nums }
  .zmap { position: relative; border: 1px solid var(--line); background: var(--map); overflow: hidden }
  .zmap canvas { display: block; cursor: grab }
  .ztip, .ctip { position: absolute; pointer-events: none; background: rgba(11, 14, 16, .95); color: var(--text);
                 border: 1px solid var(--accent); padding: .3rem .5rem; font-size: .85rem; white-space: nowrap; display: none; z-index: 2 }
  .zbadge { position: absolute; top: .5rem; right: .6rem; background: rgba(13, 16, 19, .88); border: 1px solid var(--line);
            padding: .1rem .55rem; font-size: .85rem; font-weight: 600; pointer-events: none }
  .zbadge:empty { display: none }
  .scopes { display: flex; gap: .5rem; margin: .5rem 0 }
  .scopes div { flex: 1; background: var(--raised); border-left: 3px solid var(--accent); padding: .3rem .6rem;
                font-size: .88rem; color: var(--muted) }
  .scopes strong { display: block; font-size: 1.2rem; color: var(--text) }
  .chart { margin: .4rem 0 1rem }
  .cbox { position: relative }
  .cbox svg { display: block; font: 12px system-ui, sans-serif; user-select: none }
  .cbox text { fill: var(--muted) }
  .cbox text.title { fill: var(--text); font-size: 13px }
  .cbox text.cell { font-size: 12px; pointer-events: none }
  .cbox .grid line { stroke: var(--grid) }
  .cbox .line { fill: none; stroke-width: 2; stroke-linejoin: round }
  .cbox .err { fill: none; stroke-width: 1 }
  .cbox .ref { stroke: #c8d2d8; stroke-width: 1; stroke-dasharray: 5 4 }
  .cbox .day { stroke: #56616a; stroke-width: 1; stroke-dasharray: 2 3 }
  .cbox .band { fill: rgba(62, 207, 142, .15) }
  .clegend { display: flex; flex-wrap: wrap; gap: .2rem 1rem; font-size: .86rem; margin: .2rem 0 .3rem; color: var(--muted) }
  .clegend span { cursor: pointer; user-select: none }
  .clegend span.off { opacity: .35 }
  .clegend i { display: inline-block; width: 1.2rem; height: .3rem; margin-right: .35rem; vertical-align: middle }
  .tag { display: inline-block; border: 1px solid var(--accent); color: var(--accent); padding: .1rem .55rem;
         margin: .25rem .35rem 0 0; font-size: .88rem; font-weight: 600 }
  .tag.low { border-color: #f28e2b; color: #f28e2b }
  .bar { display: inline-block; width: 7rem; height: .55rem; background: var(--line); vertical-align: middle; margin-right: .5rem }
  .bar i { display: block; height: 100% }
  .facts { color: var(--muted) }
  .facts b { color: var(--text) }
"""

# Charts (SVG), choropleth maps (canvas), the play controls of the animated maps and the tab groups.
PAGE_SCRIPT = r"""
const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
const THEME = CONFIG.theme, NODATA = hex(CONFIG.noData), BACKGROUND = `rgb(${hex(CONFIG.background)})`;
const RATIO = {breaks: CONFIG.ratioBreaks, colors: CONFIG.ratioColors.map(hex)};
const SHARE = {breaks: CONFIG.shareBreaks, colors: CONFIG.shareColors.map(hex)};
function classColor(value, scale) {
  if (value === null || value === undefined) return NODATA;
  for (let i = 0; i < scale.breaks.length; i++) if (scale.breaks[i] === null || value < scale.breaks[i]) return scale.colors[i];
  return scale.colors[scale.colors.length - 1];
}
const css = c => `rgb(${c[0] | 0},${c[1] | 0},${c[2] | 0})`;
const mix = (a, b, f) => [0, 1, 2].map(i => a[i] + (b[i] - a[i]) * f);
const missing = v => v === null || v === undefined || (typeof v === 'number' && !isFinite(v));
const num = (v, digits = 0) => missing(v) ? '–'
  : (+v).toLocaleString('en', {minimumFractionDigits: digits, maximumFractionDigits: digits});
const ratioText = v => missing(v) ? 'no data' : (v / 100).toFixed(2);
const DAY = 864e5;
const toTime = d => Date.parse(d + 'T00:00:00Z');
const dateText = (t, options = {weekday: 'short', day: '2-digit', month: 'short'}) =>
  new Date(t).toLocaleDateString('en-GB', {...options, timeZone: 'UTC'});
// Fill a tooltip template: {key}, {key:,} thousands, {key:.2f} decimals, {key:%} percent, {key:date}.
function fill(template, values) {
  return template.replace(/\{(\w+)(?::([^}]*))?\}/g, (_, key, format) => {
    const v = values[key];
    if (missing(v)) return '–';
    if (format === 'date') return dateText(v);
    if (format === ',') return num(v);
    if (format === '%') return (v * 100).toFixed(1) + ' %';
    if (format && format.endsWith('f')) return (+v).toFixed(+format.slice(1, -1));
    return v;
  });
}
// Colour of a value on a continuous scale {min, mid, max, colors: [low, mid, high]}.
function ramp(scale) {
  const [low, mid, high] = scale.colors.map(hex);
  return v => {
    if (v <= scale.mid) return css(mix(low, mid, Math.max(0, (v - scale.min) / (scale.mid - scale.min))));
    return css(mix(mid, high, Math.min(1, (v - scale.mid) / (scale.max - scale.mid))));
  };
}
const dark = color => {
  const [r, g, b] = color.startsWith('#') ? hex(color) : color.match(/\d+/g).map(Number);
  return 0.299 * r + 0.587 * g + 0.114 * b < 140;
};
function mode(values) {
  const counts = {};
  values.forEach(v => { if (!missing(v)) counts[v] = (counts[v] || 0) + 1; });
  const best = Object.entries(counts).sort((a, b) => b[1] - a[1])[0];
  return best ? +best[0] : null;
}

// ---------- Charts (SVG) ----------
const NS = 'http://www.w3.org/2000/svg';
function svg(parent, tag, attributes = {}, text) {
  const e = document.createElementNS(NS, tag);
  for (const k in attributes) e.setAttribute(k, attributes[k]);
  if (text !== undefined) e.textContent = text;
  parent.appendChild(e);
  return e;
}
function extent(values) {
  let low = Infinity, high = -Infinity;
  for (const v of values) { if (v < low) low = v; if (v > high) high = v; }
  return low === Infinity ? [0, 1] : low === high ? [low - 1, high + 1] : [low, high];
}
const toScale = (type, v) => type === 'log' ? Math.log10(v) : v;
const fromScale = (type, v) => type === 'log' ? 10 ** v : v;
function pad(type, [a, b], f) {
  const A = toScale(type, a), B = toScale(type, b), d = (B - A) * f;
  return [fromScale(type, A - d), fromScale(type, B + d)];
}
function makeScale(type, d0, d1, r0, r1) {
  const a = toScale(type, d0), b = toScale(type, d1);
  const s = v => r0 + (toScale(type, v) - a) / (b - a) * (r1 - r0);
  s.invert = p => fromScale(type, a + (p - r0) / (r1 - r0) * (b - a));
  return s;
}
function niceTicks(d0, d1, n) {
  const raw = (d1 - d0) / n, magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(m => m * magnitude).find(s => s >= raw);
  const out = [];
  for (let v = Math.ceil(d0 / step - 1e-9) * step; v <= d1 + step * 1e-9; v += step) out.push(+v.toPrecision(12));
  return out;
}
function dateTicks(d0, d1) {
  const days = (d1 - d0) / DAY, out = [];
  if (days > 70) {
    const start = new Date(d0), every = days > 400 ? 2 : 1;
    let year = start.getUTCFullYear(), month = start.getUTCMonth();
    for (let t = Date.UTC(year, month, 1); t <= d1; month += every, t = Date.UTC(year, month, 1)) {
      if (t < d0) continue;
      const d = new Date(t);
      out.push([t, dateText(t, {month: 'short'}) + (!out.length || d.getUTCMonth() === 0 ? ' ' + d.getUTCFullYear() : '')]);
    }
  } else {
    const step = days > 20 ? 7 : 1;
    let t = Math.ceil(d0 / DAY) * DAY;
    if (step === 7) while (new Date(t).getUTCDay() !== 1) t += DAY;
    for (; t <= d1; t += step * DAY) out.push([t, dateText(t, step === 7 ? {day: '2-digit', month: 'short'} : {weekday: 'short', day: '2-digit'})]);
  }
  return out;
}
function axisTicks(axis, d0, d1, n) {
  if (axis.type === 'date') return dateTicks(d0, d1);
  if (axis.labels) return axis.labels.map((label, i) => [i, label]).filter(([v]) => v >= d0 && v <= d1);
  let values = [];
  if (axis.type === 'log') {
    const multiples = Math.log10(d1 / d0) < 1.2 ? [1, 1.5, 2, 3, 4, 5, 6, 7, 8, 9] : [1, 2, 5];
    for (let e = Math.floor(Math.log10(d0)); e <= Math.ceil(Math.log10(d1)); e++)
      for (const k of multiples) { const v = +(k * 10 ** e).toPrecision(3); if (v >= d0 && v <= d1) values.push(v); }
  } else if (axis.dtick) {
    for (let v = Math.ceil(d0 / axis.dtick) * axis.dtick; v <= d1 + 1e-9; v += axis.dtick) values.push(v);
  } else values = niceTicks(d0, d1, n);
  return values.map(v => [v, axis.format === 'percent' ? `${+(v * 100).toFixed(1)}%` : String(+v.toPrecision(6))]);
}
// A vertical colour bar for a continuous scale, with its title above.
function colorbar(parent, id, scale, x, top, bottom) {
  const gradient = svg(parent, 'linearGradient', {id, x1: 0, y1: 1, x2: 0, y2: 0});
  const f = (scale.mid - scale.min) / (scale.max - scale.min);
  [[0, 0], [f, 1], [1, 2]].forEach(([offset, i]) => svg(gradient, 'stop', {offset, 'stop-color': scale.colors[i]}));
  const lines = scale.title.split('<br>');
  lines.forEach((line, k) => svg(parent, 'text', {x, y: top - 6 - (lines.length - 1 - k) * 15, class: 'title'}, line));
  svg(parent, 'rect', {x, y: top, width: 14, height: bottom - top, fill: `url(#${id})`});
  const y = makeScale('linear', scale.min, scale.max, bottom, top);
  for (const v of niceTicks(scale.min, scale.max, 4)) svg(parent, 'text', {x: x + 19, y: y(v) + 4}, String(+v.toPrecision(4)));
}

let chartCount = 0;
// A chart in el: a legend row, an SVG redrawn when its width changes and a tooltip.
class Chart {
  constructor(el, spec) {
    this.el = el; this.id = ++chartCount; this.hidden = new Set();
    el.classList.add('chart');
    el.innerHTML = '<div class="clegend"></div><div class="cbox"><svg></svg><div class="ctip"></div></div>';
    [this.legendEl, this.box] = el.children;
    [this.svg, this.tip] = this.box.children;
    this.box.addEventListener('mouseleave', () => this.showTip(null));
    this.events();
    this.set(spec);
    let width = 0;
    new ResizeObserver(() => requestAnimationFrame(() => {
      if (this.box.clientWidth !== width) { width = this.box.clientWidth; this.draw(); }
    })).observe(this.box);
  }
  events() {}
  set(spec) { this.spec = spec; this.prepare(); this.draw(); }
  prepare() {}
  position(e) { const r = this.svg.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
  start() {
    const w = this.box.clientWidth;
    if (!w) return 0;
    this.svg.setAttribute('width', w); this.svg.setAttribute('height', this.spec.height);
    this.svg.innerHTML = '';
    return w;
  }
  showTip(html, x, y) {
    if (!html) { this.tip.style.display = 'none'; return; }
    this.tip.innerHTML = html; this.tip.style.display = 'block';
    this.tip.style.left = Math.max(0, Math.min(x + 14, this.box.clientWidth - this.tip.offsetWidth - 4)) + 'px';
    this.tip.style.top = (y + 14) + 'px';
  }
}

// Lines, markers and error bars on linear, log or date axes. Drag across the plot to zoom in, double-click to reset;
// click a legend item to hide its series.
class XYChart extends Chart {
  prepare() {
    const date = this.spec.x.type === 'date';
    this.series = this.spec.series.map(s => ({...s, xs: date ? s.x.map(toTime) : s.x}));
    this.zoom = null; this.hidden = new Set(); this.points = [];
    this.legendEl.innerHTML = this.spec.legend === false ? '' : this.series.map((s, i) =>
      `<span data-i="${i}"><i style="background:${s.color}"></i>${s.name}</span>`).join('');
  }
  events() {
    this.legendEl.addEventListener('click', e => {
      const item = e.target.closest('[data-i]');
      if (!item) return;
      const i = +item.dataset.i;
      this.hidden.has(i) ? this.hidden.delete(i) : this.hidden.add(i);
      item.classList.toggle('off', this.hidden.has(i)); this.draw();
    });
    let drag = null, band = null;
    this.svg.addEventListener('mousedown', e => {
      const [x] = this.position(e);
      if (this.area && x >= this.area[0] && x <= this.area[2]) { drag = x; e.preventDefault(); }
    });
    this.svg.addEventListener('mousemove', e => {
      const [x, y] = this.position(e);
      if (drag !== null) {
        band = band || svg(this.svg, 'rect', {class: 'band', y: this.area[1], height: this.area[3] - this.area[1]});
        band.setAttribute('x', Math.min(x, drag)); band.setAttribute('width', Math.abs(x - drag));
        return;
      }
      let best = null, distance = 900;
      for (const p of this.points) { const d = (p[0] - x) ** 2 + (p[1] - y) ** 2; if (d < distance) { distance = d; best = p; } }
      if (!best) { this.showTip(null); this.mark.setAttribute('display', 'none'); return; }
      const [px, py, s, i] = best, values = {name: s.name, x: s.xs[i], y: s.y[i]};
      (s.c || []).forEach((column, k) => values['c' + k] = column[i]);
      Object.entries({cx: px, cy: py, display: 'inline', stroke: s.color || THEME.accent}).forEach(([k, v]) => this.mark.setAttribute(k, v));
      this.showTip(fill(s.tip || this.spec.tip, values), x, y);
    });
    this.box.addEventListener('mouseleave', () => this.mark && this.mark.setAttribute('display', 'none'));
    window.addEventListener('mouseup', e => {
      if (drag === null) return;
      const [x] = this.position(e), a = Math.max(Math.min(x, drag), this.area[0]), b = Math.min(Math.max(x, drag), this.area[2]);
      drag = null; if (band) band.remove(); band = null;
      if (b - a > 6) { this.zoom = [this.X.invert(a), this.X.invert(b)]; this.draw(); }
    });
    this.svg.addEventListener('dblclick', () => { this.zoom = null; this.draw(); });
  }
  draw() {
    const w = this.start();
    if (!w) return;
    const s = this.spec, h = s.height, xa = s.x, ya = s.y, root = this.svg;
    const m = {l: 64, r: s.colorbar ? 110 : 18, t: s.colorbar ? 40 : 10, b: 46};
    const shown = this.series.filter((_, i) => !this.hidden.has(i));
    const valid = type => v => !missing(v) && (type !== 'log' || v > 0);
    const okX = valid(xa.type), okY = valid(ya.type);
    let x0, x1;
    if (this.zoom) [x0, x1] = this.zoom;
    else if (xa.range) [x0, x1] = xa.type === 'date' ? [toTime(xa.range[0]) - DAY / 2, toTime(xa.range[1]) + DAY / 2] : xa.range;
    else {
      [x0, x1] = extent(shown.flatMap(d => d.xs.filter(okX)));
      if (shown.some(d => d.mode !== 'lines')) [x0, x1] = pad(xa.type, [x0, x1], 0.04);
    }
    const ys = [...(s.hlines || [])];
    for (const d of shown) d.xs.forEach((x, i) => {
      if (x < x0 || x > x1) return;
      for (const v of [d.y[i], d.err && d.err[0][i], d.err && d.err[1][i]]) if (okY(v)) ys.push(v);
    });
    const [y0, y1] = ya.range || pad(ya.type, extent(ys), 0.05);
    const X = makeScale(xa.type, x0, x1, m.l, w - m.r), Y = makeScale(ya.type, y0, y1, h - m.b, m.t);
    this.X = X; this.area = [m.l, m.t, w - m.r, h - m.b];

    const grid = svg(root, 'g', {class: 'grid'});
    for (const [v, label] of axisTicks(ya, y0, y1, Math.max(3, Math.round((h - m.t - m.b) / 60)))) {
      svg(grid, 'line', {x1: m.l, x2: w - m.r, y1: Y(v), y2: Y(v)});
      svg(root, 'text', {x: m.l - 6, y: Y(v) + 4, 'text-anchor': 'end'}, label);
    }
    for (const [v, label] of axisTicks(xa, x0, x1, Math.max(3, Math.round((w - m.l - m.r) / 90)))) {
      svg(grid, 'line', {x1: X(v), x2: X(v), y1: m.t, y2: h - m.b});
      svg(root, 'text', {x: X(v), y: h - m.b + 16, 'text-anchor': 'middle'}, label);
    }
    if (xa.title) svg(root, 'text', {x: (m.l + w - m.r) / 2, y: h - 8, 'text-anchor': 'middle', class: 'title'}, xa.title);
    if (ya.title) svg(root, 'text', {transform: `translate(15 ${(m.t + h - m.b) / 2}) rotate(-90)`, 'text-anchor': 'middle', class: 'title'}, ya.title);

    const clip = svg(root, 'clipPath', {id: 'clip' + this.id});
    svg(clip, 'rect', {x: m.l, y: m.t, width: w - m.l - m.r, height: h - m.t - m.b});
    const plot = svg(root, 'g', {'clip-path': `url(#clip${this.id})`});
    for (const v of s.vlines || []) svg(plot, 'line', {x1: X(toTime(v)), x2: X(toTime(v)), y1: m.t, y2: h - m.b, class: 'day'});
    for (const v of s.hlines || []) svg(plot, 'line', {x1: m.l, x2: w - m.r, y1: Y(v), y2: Y(v), class: 'ref'});
    if (s.diagonal) { const a = Math.min(x0, y0), b = Math.max(x1, y1); svg(plot, 'line', {x1: X(a), y1: Y(a), x2: X(b), y2: Y(b), class: 'ref'}); }

    const color = s.colorbar && ramp(s.colorbar);
    this.points = [];
    for (const d of shown) {
      const line = d.mode !== 'markers' && svg(plot, 'path', {class: 'line', stroke: d.color, ...(d.dash ? {'stroke-dasharray': '6 4'} : {})});
      let path = '', pen = false;
      d.xs.forEach((x, i) => {
        const y = d.y[i];
        if (!okX(x) || !okY(y)) { pen = false; return; }
        const px = X(x), py = Y(y);
        if (line) { path += (pen ? 'L' : 'M') + px.toFixed(1) + ' ' + py.toFixed(1); pen = true; }
        if (d.err && okY(d.err[0][i]) && okY(d.err[1][i])) {
          const a = Y(d.err[0][i]), b = Y(d.err[1][i]);
          svg(plot, 'path', {class: 'err', stroke: d.color, d: `M${px} ${a}V${b}M${px - 4} ${a}h8M${px - 4} ${b}h8`});
        }
        if (d.mode !== 'lines') svg(plot, 'circle', {cx: px, cy: py, r: (d.size ? d.size[i] : 7) / 2,
          fill: color ? color(d.colors[i]) : d.color, 'fill-opacity': d.opacity || 1});
        if (x >= x0 && x <= x1) this.points.push([px, py, d, i]);
      });
      if (line) line.setAttribute('d', path);
    }
    if (s.colorbar) colorbar(root, 'bar' + this.id, s.colorbar, w - m.r + 26, m.t + 4, h - m.b);
    this.mark = svg(root, 'circle', {r: 5, fill: 'none', 'stroke-width': 2, display: 'none'});
  }
}

// A grid of coloured cells with their value written inside.
class HeatChart extends Chart {
  draw() {
    const w = this.start();
    if (!w) return;
    const s = this.spec, h = s.height, root = this.svg, rows = s.rows, cols = s.cols;
    const m = {l: (s.y ? 34 : 10) + 7 * Math.max(...rows.map(r => r.length)), r: 90, t: 26, b: s.x ? 50 : 26};
    const cw = (w - m.l - m.r) / cols.length, ch = (h - m.t - m.b) / rows.length;
    const scale = {min: s.zmin, mid: (s.zmin + s.zmax) / 2, max: s.zmax, colors: s.colors, title: s.colorbar};
    const color = ramp(scale);
    rows.forEach((row, r) => {
      const y = m.t + (s.top_down ? r : rows.length - 1 - r) * ch;
      svg(root, 'text', {x: m.l - 6, y: y + ch / 2 + 4, 'text-anchor': 'end'}, row);
      cols.forEach((col, c) => {
        const v = s.z[r][c], x = m.l + c * cw;
        if (missing(v)) return;
        const values = {row, col, z: v, t: s.text ? s.text[r][c] : null}, background = color(v);
        const cell = svg(root, 'rect', {x, y, width: cw + 0.5, height: ch + 0.5, fill: background});
        cell.addEventListener('mousemove', e => this.showTip(fill(s.tip, values), ...this.position(e)));
        const lines = fill(s.cell, values).split('<br>');
        lines.forEach((text, k) => svg(root, 'text', {x: x + cw / 2, y: y + ch / 2 + 4 + (k - (lines.length - 1) / 2) * 14,
          'text-anchor': 'middle', class: 'cell', style: `fill:${dark(background) ? '#fff' : THEME.darkText}`}, text));
      });
    });
    cols.forEach((col, c) => svg(root, 'text', {x: m.l + (c + 0.5) * cw, y: h - m.b + 16, 'text-anchor': 'middle'}, col));
    if (s.x) svg(root, 'text', {x: (m.l + w - m.r) / 2, y: h - 8, 'text-anchor': 'middle', class: 'title'}, s.x);
    if (s.y) svg(root, 'text', {transform: `translate(15 ${(m.t + h - m.b) / 2}) rotate(-90)`, 'text-anchor': 'middle', class: 'title'}, s.y);
    colorbar(root, 'bar' + this.id, scale, w - m.r + 24, m.t, h - m.b);
  }
}

// A donut: slices clockwise from the top, labelled inside when they are wide enough.
class PieChart extends Chart {
  draw() {
    const w = this.start();
    if (!w) return;
    const s = this.spec, h = s.height, root = this.svg;
    svg(root, 'text', {x: w / 2, y: 20, 'text-anchor': 'middle', class: 'title'}, s.title);
    const total = s.values.reduce((a, b) => a + b, 0);
    if (!total) return;
    const cx = w / 2, cy = (h + 30) / 2, outer = Math.min(w, h - 30) / 2 - 6, inner = outer * 0.4;
    const at = (r, a) => `${(cx + r * Math.sin(a)).toFixed(2)} ${(cy - r * Math.cos(a)).toFixed(2)}`;
    let a = 0;
    s.values.forEach((v, i) => {
      const da = Math.min(v / total * 2 * Math.PI, 2 * Math.PI - 1e-4), b = a + da, large = da > Math.PI ? 1 : 0;
      const slice = svg(root, 'path', {fill: s.colors[i % s.colors.length], stroke: THEME.panel, 'stroke-width': 1.5,
        d: `M${at(outer, a)}A${outer} ${outer} 0 ${large} 1 ${at(outer, b)}L${at(inner, b)}A${inner} ${inner} 0 ${large} 0 ${at(inner, a)}Z`});
      const share = (v / total * 100).toFixed(1);
      slice.addEventListener('mousemove', e => this.showTip(`${s.labels[i]}: ${num(v)} per night (${share} %)`, ...this.position(e)));
      if (da > 0.45) {
        const [x, y] = at((outer + inner) / 2, a + da / 2).split(' ').map(Number), label = s.labels[i];
        const style = `fill:${dark(s.colors[i % s.colors.length]) ? '#fff' : THEME.darkText}`;
        svg(root, 'text', {x, y: y - 2, 'text-anchor': 'middle', class: 'cell', style},
          label.length > 16 ? label.slice(0, 15) + '…' : label);
        svg(root, 'text', {x, y: y + 12, 'text-anchor': 'middle', class: 'cell', style}, `${Math.round(v / total * 100)}%`);
      }
      a = b;
    });
  }
}

// ---------- Maps (canvas) ----------
// A zoomable map of zones; colors is one CSS colour per zone, tooltip(i) the hover text (none if empty).
// An optional base geo is drawn below in grey and sets the extent; markers are numbered circles.
class ZoneMap {
  constructor(el, geo, tooltip, height = 540, base = null) {
    Object.assign(this, {el, geo, tooltip, height, colors: geo.ids.map(() => css(NODATA)), outline: null, markers: []});
    el.classList.add('zmap');
    el.innerHTML = '<canvas></canvas><div class="ztip"></div><div class="zbadge"></div>';
    [this.canvas, this.tip, this.badgeEl] = el.children;
    this.ctx = this.canvas.getContext('2d');
    this.paths = geo.rings.map(rings => this.path(rings));
    this.borders = new Path2D();
    this.paths.forEach(p => this.borders.addPath(p));
    if (base) { this.base = new Path2D(); base.rings.forEach(rings => this.base.addPath(this.path(rings))); }
    const b = [Infinity, Infinity, -Infinity, -Infinity];
    (base || geo).rings.flat().forEach(r => { for (let k = 0; k < r.length; k += 2) {
      b[0] = Math.min(b[0], r[k]); b[2] = Math.max(b[2], r[k]); b[1] = Math.min(b[1], -r[k + 1]); b[3] = Math.max(b[3], -r[k + 1]); } });
    this.bounds = b; this.view = b;
    new ResizeObserver(() => requestAnimationFrame(() => this.resize())).observe(el);
    this.events();
  }
  path(rings) {
    const p = new Path2D();
    for (const r of rings) { p.moveTo(r[0], -r[1]); for (let k = 2; k < r.length; k += 2) p.lineTo(r[k], -r[k + 1]); p.closePath(); }
    return p;
  }
  resize() {
    const w = this.el.clientWidth;
    if (!w) return;
    this.dpr = window.devicePixelRatio || 1;
    this.canvas.width = w * this.dpr; this.canvas.height = this.height * this.dpr;
    this.canvas.style.width = w + 'px'; this.canvas.style.height = this.height + 'px';
    this.w = w; this.fit(this.view);
  }
  // Show the extent [x0, y0, x1, y1] in map coordinates (y grows upwards).
  zoomTo(box) { this.fit([box[0], -box[3], box[2], -box[1]]); }
  fit(b) {
    this.view = b;
    if (!this.w) return;
    const s = 0.95 * Math.min(this.w / (b[2] - b[0]), this.height / (b[3] - b[1]));
    this.s = s; this.tx = (this.w - (b[2] - b[0]) * s) / 2 - b[0] * s; this.ty = (this.height - (b[3] - b[1]) * s) / 2 - b[1] * s;
    this.draw();
  }
  setColors(colors) { this.colors = colors; this.draw(); this.showTip(); }
  setOutline(rings) { this.outline = rings ? this.path(rings) : null; this.draw(); }
  setMarkers(markers) { this.markers = markers; this.draw(); }
  badge(text) { this.badgeEl.textContent = text || ''; }
  // callback(i) when a zone is clicked without dragging the map.
  onClick(callback) {
    let down = null;
    this.canvas.addEventListener('mousedown', e => { down = [e.offsetX, e.offsetY]; });
    this.canvas.addEventListener('click', e => {
      if (!down || Math.abs(e.offsetX - down[0]) + Math.abs(e.offsetY - down[1]) > 4) return;
      const i = this.hit(e.offsetX, e.offsetY);
      if (i >= 0) callback(i);
    });
  }
  transform() { const k = this.dpr * this.s; this.ctx.setTransform(k, 0, 0, k, this.dpr * this.tx, this.dpr * this.ty); }
  draw() {
    if (!this.w) return;
    const c = this.ctx;
    c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, this.canvas.width, this.canvas.height);
    this.transform();
    c.lineJoin = 'round';
    if (this.base) { c.fillStyle = BACKGROUND; c.fill(this.base); c.lineWidth = 0.8 / this.s; c.strokeStyle = THEME.border; c.stroke(this.base); }
    for (let i = 0; i < this.paths.length; i++) { c.fillStyle = this.colors[i]; c.fill(this.paths[i]); }
    c.lineWidth = 0.6 / this.s; c.strokeStyle = THEME.border; c.stroke(this.borders);
    if (this.outline) { c.lineWidth = 2.5 / this.s; c.strokeStyle = THEME.accent; c.stroke(this.outline); }
    c.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    c.font = 'bold 11px system-ui, sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle';
    // Markers that would overlap move out along a spiral, with a line back to their place.
    const placed = [];
    for (const [x, y, label, color] of this.markers) {
      const ox = x * this.s + this.tx, oy = -y * this.s + this.ty;
      let sx = ox, sy = oy;
      for (let k = 1; k < 300 && placed.some(p => (p[0] - sx) ** 2 + (p[1] - sy) ** 2 < 420); k++) {
        sx = ox + 5 * Math.sqrt(k) * Math.cos(k * 0.9); sy = oy + 5 * Math.sqrt(k) * Math.sin(k * 0.9);
      }
      placed.push([sx, sy, ox, oy, label, color || THEME.accent]);
    }
    c.lineWidth = 1; c.strokeStyle = THEME.text;
    for (const [sx, sy, ox, oy] of placed) if (sx !== ox || sy !== oy) {
      c.beginPath(); c.moveTo(ox, oy); c.lineTo(sx, sy); c.stroke();
      c.beginPath(); c.arc(ox, oy, 2, 0, 2 * Math.PI); c.fillStyle = THEME.text; c.fill();
    }
    for (const [sx, sy, , , label, color] of placed) {
      c.beginPath(); c.arc(sx, sy, 9, 0, 2 * Math.PI); c.fillStyle = color; c.fill();
      c.lineWidth = 1.5; c.strokeStyle = THEME.marker; c.stroke();
      c.fillStyle = dark(color) ? '#fff' : THEME.darkText; c.fillText(label, sx, sy + 0.5);
    }
  }
  hit(x, y) {
    this.transform();
    for (let i = 0; i < this.paths.length; i++) if (this.ctx.isPointInPath(this.paths[i], x * this.dpr, y * this.dpr)) return i;
    return -1;
  }
  events() {
    const cv = this.canvas;
    let drag = null, pending = false;
    cv.addEventListener('wheel', e => {
      e.preventDefault();
      const f = e.deltaY < 0 ? 1.25 : 0.8, x = e.offsetX, y = e.offsetY;
      this.tx = x - (x - this.tx) * f; this.ty = y - (y - this.ty) * f; this.s *= f; this.draw();
    }, {passive: false});
    cv.addEventListener('mousedown', e => { drag = [e.clientX, e.clientY]; cv.style.cursor = 'grabbing'; });
    window.addEventListener('mouseup', () => { drag = null; cv.style.cursor = 'grab'; });
    cv.addEventListener('dblclick', () => this.fit(this.bounds));
    cv.addEventListener('mouseleave', () => { this.mouse = null; this.tip.style.display = 'none'; });
    cv.addEventListener('mousemove', e => {
      if (drag) { this.tx += e.clientX - drag[0]; this.ty += e.clientY - drag[1]; drag = [e.clientX, e.clientY]; this.draw(); return; }
      if (pending) return;
      pending = true;
      requestAnimationFrame(() => { pending = false; this.mouse = [e.offsetX, e.offsetY]; this.showTip(); });
    });
  }
  // The tooltip of the zone under the mouse, if the mouse is on the map.
  showTip() {
    const i = this.mouse ? this.hit(...this.mouse) : -1, html = i < 0 ? null : this.tooltip(i);
    if (!html) { this.tip.style.display = 'none'; return; }
    this.tip.innerHTML = html;
    this.tip.style.display = 'block';
    this.tip.style.left = Math.min(this.mouse[0] + 14, this.w - this.tip.offsetWidth - 4) + 'px';
    this.tip.style.top = (this.mouse[1] + 14) + 'px';
  }
}
const centre = rings => {
  const b = [Infinity, Infinity, -Infinity, -Infinity];
  rings.forEach(r => { for (let k = 0; k < r.length; k += 2) {
    b[0] = Math.min(b[0], r[k]); b[2] = Math.max(b[2], r[k]); b[1] = Math.min(b[1], r[k + 1]); b[3] = Math.max(b[3], r[k + 1]); } });
  return [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2];
};

// Play controls: frame t moves at speed frames per second; render(t) gets fractional frames.
const SPEEDS = [1, 2, 4, 8];
class Player {
  constructor(el, render) {
    this.render = render; this.speed = SPEEDS[0]; this.playing = false;
    el.classList.add('player');
    el.innerHTML = '<button class="play">▶ Play</button><input type="range" min="0" step="0.01" value="0"><span class="frame"></span>'
      + '<span>Speed ' + SPEEDS.map(s => `<button data-speed="${s}"${s === this.speed ? ' class="on"' : ''}>${s}×</button>`).join(' ') + '</span>';
    [this.button, this.slider, this.label] = el.querySelectorAll('.play, input, .frame');
    this.button.onclick = () => this.playing ? this.stop() : this.play();
    this.slider.oninput = () => { this.stop(); this.set(+this.slider.value); };
    el.querySelectorAll('[data-speed]').forEach(b => b.onclick = () => {
      this.speed = +b.dataset.speed; el.querySelectorAll('[data-speed]').forEach(o => o.classList.toggle('on', o === b)); });
  }
  load(labels, start = 0) { this.stop(); this.labels = labels; this.slider.max = labels.length - 1; this.set(start); }
  set(t) {
    this.t = Math.max(0, Math.min(this.labels.length - 1, t));
    this.slider.value = this.t; this.label.textContent = this.labels[Math.round(this.t)]; this.render(this.t);
  }
  play() {
    if (this.t >= this.labels.length - 1) this.set(0);
    this.playing = true; this.button.textContent = '❚❚ Pause'; this.last = performance.now();
    const tick = now => {
      if (!this.playing) return;
      const t = this.t + (now - this.last) / 1000 * this.speed; this.last = now;
      if (t >= this.labels.length - 1) { this.set(this.labels.length - 1); this.stop(); return; }
      this.set(t); requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }
  stop() { this.playing = false; this.button.textContent = '▶ Play'; }
}

// Colours between two frames of ratios (hundredths): the class colours blend as t moves.
function frameColors(frames, t) {
  const i = Math.floor(t), j = Math.min(i + 1, frames.length - 1), f = t - i;
  return frames[i].map((v, z) => css(mix(classColor(v === null ? null : v / 100, RATIO),
                                         classColor(frames[j][z] === null ? null : frames[j][z] / 100, RATIO), f)));
}
// "59 nights (17 weekend nights)": the period's nights and the most common count of the night type.
const nightsBadge = (period, day, counts) =>
  `${CONFIG.periodNights[period]} nights` + (missing(mode(counts)) ? '' : ` (${mode(counts)} ${day} nights)`);

// ---------- Tabs ----------
// Tab buttons and selects switch the panels of their group, and tell listeners.
const listeners = {};
function onSwitch(group, callback) { (listeners[group] = listeners[group] || []).push(callback); }
function switchTo(group, key) {
  document.querySelectorAll(`.tabs[data-group="${group}"] button`).forEach(b => b.classList.toggle('on', b.dataset.key === key));
  document.querySelectorAll(`.panel[data-group="${group}"]`).forEach(p => { p.hidden = p.dataset.key !== key; });
  (listeners[group] || []).forEach(callback => callback(key));
}
const current = group => (document.querySelector(`.tabs[data-group="${group}"] button.on`) || {}).dataset?.key
  ?? document.querySelector(`select.switch[data-group="${group}"]`)?.value;
document.addEventListener('click', e => {
  const b = e.target.closest('.tabs button');
  if (b) switchTo(b.parentElement.dataset.group, b.dataset.key);
});
document.addEventListener('change', e => { if (e.target.matches('select.switch')) switchTo(e.target.dataset.group, e.target.value); });
const byId = id => document.getElementById(id);
// A chart whose description changes with tab groups: specs(keys) returns it for the current keys.
function switching(Kind, id, groups, specs) {
  const chart = new Kind(byId(id), specs(...groups.map(current)));
  groups.forEach(group => onSwitch(group, () => chart.set(specs(...groups.map(current)))));
  return chart;
}

// Summary: residents sleeping outside their zone.
new XYChart(byId('timeline-chart'), CHARTS.timeline);

// 1. Presence ratio of the GAU per period and night type.
(() => {
  const g = GEO.GAU, data = DATA.ratioMap;
  const chosen = () => data[current('ratio-period')][current('ratio-day')];
  const map = new ZoneMap(byId('ratio-map'), g, i => {
    const d = chosen();
    return `<b>${g.names[i]}</b><br>ratio ${ratioText(d.r[i])}<br>${num(d.p[i])} people sleeping per night`
      + `<br>${num(d.n[i])} residents<br>${num(d.v[i])} visitors, ${num(d.a[i])} residents away`
      + `<br>${num(d.k[i])} ${current('ratio-day')} nights`;
  });
  const update = () => {
    const d = chosen();
    map.setColors(d.r.map(v => css(classColor(v === null ? null : v / 100, RATIO))));
    map.badge(nightsBadge(current('ratio-period'), current('ratio-day'), d.k));
  };
  onSwitch('ratio-period', update); onSwitch('ratio-day', update); update();
})();

// 1. Night by night for GAU, provinces and communities.
(() => {
  const maps = {}, frames = {};
  let level = 'GAU';
  const player = new Player(byId('nights-player'), t => maps[level].setColors(frameColors(frames[level].r, t)));
  for (const lv of Object.keys(DATA.nights)) {
    const g = GEO[lv];
    maps[lv] = new ZoneMap(byId('nights-map-' + lv), g, i => {
      const t = Math.round(player.t), f = frames[lv];
      return `<b>${g.names[i]}</b><br>${player.labels[t]}<br>ratio ${ratioText(f.r[t][i])}`
        + `<br>${num(f.p[t][i])} people slept there<br>${num(f.n[t][i])} residents`;
    });
  }
  const load = () => {
    const year = current('nights-year'), n = DATA.nights[level];
    const days = n.dates.map((d, i) => [d, i]).filter(([d]) => d.startsWith(year));
    frames[level] = {r: days.map(([, i]) => n.r[i]), p: days.map(([, i]) => n.p[i]), n: days.map(([, i]) => n.n[i])};
    player.load(days.map(([d]) => { const date = new Date(d + 'T12:00:00');
      return date.toLocaleDateString('en-GB', {weekday: 'short', day: 'numeric', month: 'short', year: 'numeric'}) + ' night'; }));
  };
  onSwitch('nights-level', key => { level = key; load(); });
  onSwitch('nights-year', load);
  load();
})();

// 1. Case studies.
switching(XYChart, 'case-chart', ['case-group', 'case-period'], (group, period) =>
  ({...CHARTS.cases.spec, series: CHARTS.cases.groups[group], x: {...CHARTS.cases.spec.x, range: CHARTS.cases.ranges[period]}}));

// 2. Where the visitors of a GAU come from and where its residents go.
(() => {
  const g = GEO.provincias, data = DATA.flows, sides = {}, pies = {};
  const scopeNames = {same_province: 'Same province', same_community: 'Same community', other_community: 'Other community'};
  const flows = dir => ((((data[current('flow-gau')] || {})[current('flow-period')] || {})[current('flow-day')] || {})[dir]) || {};
  for (const dir of ['inbound', 'outbound']) {
    const whom = dir === 'inbound' ? "of the GAU's visitors" : "of its residents away";
    sides[dir] = new ZoneMap(byId('flow-map-' + dir), g, i => {
      const f = flows(dir)[g.ids[i]];
      return `<b>${g.names[i]}</b><br>` + (f ? `${num(f[0])} people per night<br>${(f[1] * 100).toFixed(1)} % ${whom}`
        + `<br>${scopeNames[f[2]]}` : 'nobody');
    }, 460);
    pies[dir] = new PieChart(byId('flow-pie-' + dir), {height: 330, title: '', labels: [], values: [], colors: CONFIG.pieColors});
  }
  const update = () => {
    const gau = current('flow-gau'), period = current('flow-period'), day = current('flow-day');
    const nights = DATA.ratioMap[period][day].k[GEO.GAU.ids.indexOf(gau)];
    for (const dir of ['inbound', 'outbound']) {
      const f = flows(dir);
      sides[dir].setOutline(GAU_OUTLINES[gau]);
      sides[dir].setColors(g.ids.map(id => css(classColor(f[id] ? f[id][1] : 0, SHARE))));
      sides[dir].badge(`${CONFIG.periodNights[period]} nights` + (missing(nights) ? '' : ` (${nights} ${day} nights)`));
      const scopes = {same_province: 0, same_community: 0, other_community: 0};
      Object.values(f).forEach(([, share, scope]) => scopes[scope] += share);
      byId('flow-scopes-' + dir).innerHTML = Object.entries(scopes)
        .map(([k, v]) => `<div>${scopeNames[k]}<strong>${(v * 100).toFixed(0)} %</strong></div>`).join('');
      const top = Object.entries(f).sort((a, b) => b[1][0] - a[1][0]);
      const labels = top.slice(0, 8).map(([id]) => g.names[g.ids.indexOf(id)]);
      const values = top.slice(0, 8).map(([, v]) => v[0]);
      const rest = top.slice(8).reduce((s, [, v]) => s + v[0], 0);
      if (rest > 0) { labels.push('Other provinces'); values.push(rest); }
      const total = top.reduce((s, [, v]) => s + v[0], 0);
      pies[dir].set({height: 330, title: `${num(total)} people per night`, labels, values, colors: CONFIG.pieColors});
    }
  };
  ['flow-gau', 'flow-period', 'flow-day'].forEach(group => onSwitch(group, update));
  update();
})();

// 3. Weekdays versus weekends.
switching(XYChart, 'scatter-chart', ['scatter-season'], season => CHARTS.scatter[season]);
switching(HeatChart, 'week-chart', ['week-season'], season => CHARTS.week[season]);

// 4. Municipalities that empty the most: map and table.
(() => {
  const g = GEO.empty, data = DATA.emptying, centres = g.rings.map(centre);
  const rows = () => data[current('empty-period')][current('empty-day')];
  const map = new ZoneMap(byId('empty-map'), g, i => {
    const list = rows(), k = list.findIndex(r => r[0] === i);
    if (k < 0) return null;
    const r = list[k];
    return `<b>${k + 1}. ${r[1]} (${r[2]})</b><br>ratio ${r[5].toFixed(2)}<br>${num(r[4])} people sleeping per night`
      + `<br>${num(r[3])} residents`;
  }, 520, GEO.provincias);
  const cell = v => missing(v) ? '–' : Math.abs(v) >= 100 ? num(v) : num(v, 2);
  const update = () => {
    const list = rows(), day = current('empty-day'), colors = g.ids.map(() => BACKGROUND);
    list.forEach(r => { colors[r[0]] = css(classColor(r[5], RATIO)); });
    map.setColors(colors);
    map.setMarkers(list.map((r, k) => [...centres[r[0]], k + 1, css(classColor(r[5], RATIO))]));
    map.badge(nightsBadge(current('empty-period'), day, list.map(r => r[8])));
    byId('empty-table').innerHTML = list.length ? '<div class="table"><table><thead><tr><th>#</th><th>Municipality</th>'
      + '<th>Province</th><th>Residents</th><th>People sleeping</th><th>Ratio</th><th>Highest night</th>'
      + '<th>Night of the peak</th></tr></thead><tbody>' + list.map((r, k) => `<tr><td>${k + 1}</td><td>${r[1]}</td>`
      + `<td>${r[2]}</td><td>${cell(r[3])}</td><td>${cell(r[4])}</td><td>${cell(r[5])}</td><td>${cell(r[6])}</td>`
      + `<td>${r[7] || '–'}</td></tr>`).join('') + '</tbody></table></div>'
      : `<p class="note">No ${day} night in this period.</p>`;
  };
  onSwitch('empty-period', update); onSwitch('empty-day', update); update();
})();

// 5. Hourly profiles, and people in each district hour by hour.
for (const day of Object.keys(CHARTS.dayNight))
  switching(XYChart, 'day-night-' + day, ['day-night-group'], group => CHARTS.dayNight[day][group]);
(() => {
  const g = GEO.distritos, d = DATA.daytime;
  let day = Object.keys(d.ratio)[0], inCity = g.ids.map(() => false);
  const hours = Array.from({length: 25}, (_, h) => `${String(h).padStart(2, '0')}:00`);
  const map = new ZoneMap(byId('hours-map'), g, i => {
    if (!inCity[i]) return null;
    const t = Math.round(player.t);
    return `<b>${g.names[i]}</b><br>${hours[t]}: ${ratioText(d.ratio[day][t][i])} × the people who slept there`
      + `<br>${num(d.people[day][t][i])} people in the district<br>${num(d.people[day][0][i])} slept there`;
  }, 600, GEO.provincias);
  const render = t => map.setColors(frameColors(d.ratio[day], t).map((c, i) => inCity[i] ? c : BACKGROUND));
  const player = new Player(byId('hours-player'), render);
  const choose = key => {
    const city = d.cities.find(c => c.key === key);
    inCity = g.ids.map(() => false); city.zones.forEach(i => { inCity[i] = true; });
    map.zoomTo(city.box);
  };
  onSwitch('hours-city', key => { choose(key); player.set(player.t); });
  onSwitch('hours-day', key => { day = key; player.load(hours, Math.round(player.t)); });
  choose(current('hours-city'));
  player.load(hours, 12);
})();

// 6. Size and income.
new XYChart(byId('income-chart'), CHARTS.income);
new XYChart(byId('size-chart'), CHARTS.size);
new HeatChart(byId('size-income-chart'), CHARTS.sizeIncome);

// 7. One zone against Spain, its neighbours and its districts.
(() => {
  const g = GEO.GAU, d = GEO.distritos, a = DATA.analysis, provinces = GEO.provincias.names;
  const owned = g.ids.map(() => []);
  a.districtZone.forEach((z, k) => { if (z >= 0) owned[z].push(k); });
  let zone = Math.max(0, g.ids.indexOf(CONFIG.defaultZone));
  const day = () => current('zone-day');
  const code = v => missing(v) ? null : v / 100;
  const color = v => css(classColor(code(v), RATIO));
  const value = (v, kind) => missing(v) ? '–' : kind === 'percent' ? `${Math.round(v * 100)} %`
    : kind === 'diff' ? `${v > 0 ? '+' : ''}${v.toFixed(2)}` : v.toFixed(2);
  // "among the 3 % highest" for percentile 98, "among the 2 % lowest" for percentile 2.
  const position = rank => rank >= 50 ? `among the <b>${Math.max(1, 100 - rank)} % highest</b>` : `among the <b>${Math.max(1, rank)} % lowest</b>`;
  // Residents-weighted ratio of a set of zones.
  const pooled = (zones, t) => {
    let people = 0, residents = 0;
    zones.forEach(z => { const r = code(a.ratio[t][z]), n = a.residents[z]; if (!missing(r) && n) { people += r * n; residents += n; } });
    return residents ? people / residents : null;
  };

  const pick = new ZoneMap(byId('zone-pick-map'), g,
    i => `<b>${g.names[i]}</b><br>ratio ${ratioText(a.ratio[day()][i])}<br>${num(a.residents[i])} residents<br>Click to analyse`, 460);
  const detail = new ZoneMap(byId('zone-detail-map'), d, k => {
    const z = a.districtZone[k], t = day();
    if (z === zone) return `<b>${d.names[k]}</b><br>ratio ${ratioText(a.districtRatio[t][k])}`
      + `<br>${num(a.districtPeople[t][k])} people sleeping per night<br>${num(a.districtResidents[k])} residents`;
    if (a.neighbours[zone].includes(z)) return `<b>${g.names[z]}</b> (neighbour)<br>ratio ${ratioText(a.ratio[t][z])}`
      + `<br>${num(a.residents[z])} residents<br>Click to analyse`;
    return null;
  }, 460);
  pick.onClick(i => choose(i));
  detail.onClick(k => { const z = a.districtZone[k]; if (z >= 0 && z !== zone && a.neighbours[zone].includes(z)) choose(z); });

  const days = Object.keys(CONFIG.dayColors);
  const seasonSpec = () => ({height: 320, hlines: [1], x: {labels: a.seasons.map(s => s[0].toUpperCase() + s.slice(1))},
    y: {title: 'People sleeping / residents'}, tip: '<b>{name}</b><br>{c0}: {y:.2f}',
    series: days.flatMap(t => [
      {name: `${t} nights`, color: CONFIG.dayColors[t], mode: 'lines+markers', x: a.seasons.map((_, k) => k),
       y: a.seasonRatio[t][zone].map(code), c: [a.seasons]},
      {name: `Spain median, ${t}`, color: CONFIG.dayColors[t], dash: true, mode: 'lines', x: a.seasons.map((_, k) => k),
       y: a.seasonMedian[t], c: [a.seasons]}])});
  const hourSpec = () => ({height: 320, hlines: [1], x: {title: 'Hour of the day (end of hour)', dtick: 3, range: [1, 24]},
    y: {title: 'People in the zone / people sleeping there'}, tip: '<b>{name}</b><br>{x}:00, {y:.2f} × night',
    series: [...days.map(t => ({name: `${t} days`, color: CONFIG.dayColors[t], mode: 'lines',
               x: a.hourly[t][zone].map((_, h) => h + 1), y: a.hourly[t][zone]})),
             {name: 'Spain median, weekdays', color: CONFIG.dayColors.weekday, dash: true, mode: 'lines',
              x: a.hourlyMedian.weekday.map((_, h) => h + 1), y: a.hourlyMedian.weekday}]});
  const n = DATA.nights.GAU;
  const nightSpec = () => ({height: 320, hlines: [1], vlines: CHARTS.timeline.vlines, x: {type: 'date'},
    y: {title: 'People sleeping / residents'},
    series: [{name: g.names[zone], color: THEME.accent, mode: 'lines', x: n.dates, y: n.r.map(row => code(row[zone])),
              c: [n.p.map(row => row[zone]), n.n.map(row => row[zone])],
              tip: '<b>{name}</b><br>{x:date}: ratio {y:.2f}<br>{c0:,} people / {c1:,} residents'},
             {name: 'Spain median', color: '#c8d2d8', dash: true, mode: 'lines', x: n.dates, y: a.nightMedian,
              tip: '<b>{name}</b><br>{x:date}: ratio {y:.2f}'}]});
  const seasonChart = new XYChart(byId('zone-season-chart'), seasonSpec());
  const hourChart = new XYChart(byId('zone-hour-chart'), hourSpec());
  const nightChart = new XYChart(byId('zone-night-chart'), nightSpec());

  const table = (head, rows) => `<div class="table"><table><thead><tr>${head.map(h => `<th>${h}</th>`).join('')}</tr></thead>`
    + `<tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const flows = direction => {
    const t = day(), f = a.flows[t] && a.flows[t][direction];
    if (!f || !f.top[zone].length) return `<p class="note">No ${t} nights with data.</p>`;
    const scopes = f.scopes[zone] || [], median = a.scopeMedian[t][direction] || [];
    const names = ['Same province', 'Same community', 'Other community'];
    return '<div class="scopes">' + names.map((label, k) => `<div>${label}<strong>${value(scopes[k], 'percent')}</strong>`
      + `Spain median ${value(median[k], 'percent')}</div>`).join('') + '</div>'
      + table(['Province', 'People per night', 'Share'], f.top[zone].map(([p, people, share]) =>
        [provinces[p], num(people), value(share, 'percent')]));
  };
  // Rows sorted by the ratio of the chosen night type; over 12, the 6 highest and the 6 lowest.
  const ranked = (title, items, ratios, name, residents) => {
    const t = day(), list = items.slice().sort((x, y) => (code(ratios[t][y]) ?? -1) - (code(ratios[t][x]) ?? -1));
    const shown = list.length > 12 ? [...list.slice(0, 6), null, ...list.slice(-6)] : list;
    return table([title, 'Residents', ...days.map(x => x[0].toUpperCase() + x.slice(1))], shown.map(k => k === null
      ? [`… ${list.length - 12} more`, '', '', '', ''] : [name(k), num(residents[k]), ...days.map(x => ratioText(ratios[x][k]))]));
  };
  const districtRows = () => ranked('District', owned[zone], a.districtRatio, k => d.names[k].replace(/ \(.*\)$/, ''),
                                     a.districtResidents);
  const neighbourRows = () => ranked('Neighbour', a.neighbours[zone], a.ratio, z => g.names[z], a.residents);

  const render = () => {
    const t = day(), neighbours = new Set(a.neighbours[zone]);
    pick.setColors(a.ratio[t].map(color));
    pick.setOutline(g.rings[zone]);
    detail.setColors(d.ids.map((_, k) => { const z = a.districtZone[k];
      return z === zone ? color(a.districtRatio[t][k]) : neighbours.has(z) ? color(a.ratio[t][z]) : BACKGROUND; }));
    detail.setOutline(g.rings[zone]);
    const mine = code(a.ratio[t][zone]), around = pooled(a.neighbours[zone], t), rank = a.pct[t][zone];
    const inside = owned[zone].map(k => code(a.districtRatio[t][k])).filter(v => !missing(v));
    byId('zone-summary').innerHTML = `<h3>${g.names[zone]}</h3><p class="facts"><b>${num(a.residents[zone])}</b> residents, `
      + `<b>${owned[zone].length}</b> districts, <b>${a.neighbours[zone].length}</b> neighbouring zones. On ${t} nights `
      + `<b>${value(mine)}</b> people sleep there per resident` + (missing(rank) ? '' : `, ${position(rank)} of Spain's zones`)
      + ` (median ${value(a.median[t])}). Its neighbours together: <b>${value(around)}</b>.`
      + (inside.length > 1 ? ` Its districts go from <b>${Math.min(...inside).toFixed(2)}</b> to <b>${Math.max(...inside).toFixed(2)}</b>.` : '')
      + (a.residents[zone] < CONFIG.minResidents ? ' Fewer than 1,000 residents: read the ratios with care.' : '') + '</p>'
      + (a.tags[zone].length ? a.tags[zone].map(([text, key, side]) => `<span class="tag${side === 'low' ? ' low' : ''}" `
        + `title="${a.features.find(f => f.key === key).label}: ${position(a.pct[key][zone]).replace(/<\/?b>/g, '')} of Spain's zones">${text}</span>`).join('')
        : '<span class="note">No indicator among the 10 % highest or lowest of Spain: a typical zone.</span>');
    byId('zone-features').innerHTML = table(['Indicator (whole window)', 'This zone', 'Spain median', 'Position in Spain'],
      a.features.map(f => { const rank = a.pct[f.key][zone];
        return [f.label, `<b>${value(a.values[f.key][zone], f.format)}</b>`, value(a.median[f.key], f.format),
          missing(rank) ? '–' : `<span class="bar"><i style="width:${rank}%;background:${rank >= 90 ? THEME.accent : rank <= 10 ? '#f28e2b' : '#6f7a82'}"></i></span>${position(rank)}`]; }));
    byId('zone-inbound').innerHTML = flows('inbound');
    byId('zone-outbound').innerHTML = flows('outbound');
    byId('zone-districts').innerHTML = districtRows(t);
    byId('zone-neighbours').innerHTML = a.neighbours[zone].length ? neighbourRows(t) : '<p class="note">No neighbouring zone (an island).</p>';
  };
  const choose = i => {
    if (i < 0) return;
    zone = i;
    document.querySelector('select.switch[data-group="zone"]').value = g.ids[i];
    const rings = [zone, ...a.neighbours[zone]].flatMap(z => g.rings[z]);
    const b = [Infinity, Infinity, -Infinity, -Infinity];
    rings.forEach(r => { for (let k = 0; k < r.length; k += 2) {
      b[0] = Math.min(b[0], r[k]); b[2] = Math.max(b[2], r[k]); b[1] = Math.min(b[1], r[k + 1]); b[3] = Math.max(b[3], r[k + 1]); } });
    detail.zoomTo(b);
    seasonChart.set(seasonSpec()); hourChart.set(hourSpec()); nightChart.set(nightSpec());
    render();
  };
  onSwitch('zone', key => choose(g.ids.indexOf(key)));
  onSwitch('zone-day', render);
  const search = byId('zone-search');
  search.addEventListener('change', () => {
    const text = search.value.trim().toLowerCase();
    let i = g.names.findIndex(name => name.toLowerCase() === text);
    if (i < 0) i = g.names.findIndex(name => name.toLowerCase().includes(text));
    if (text && i >= 0) { choose(i); search.value = ''; }
  });
  choose(zone);
})();
"""


def main():
    args = window_arguments(__doc__)
    con = connect(args.lake_dir, read_only=True)
    con.execute("SET VARIABLE gold_start = ?::DATE", [args.start])
    con.execute("SET VARIABLE gold_end = ?::DATE", [args.end])
    if not con.execute(f"SELECT count(*) FROM lake.main.gold_floating_population WHERE {WINDOW}").fetchall()[0][0]:
        raise SystemExit("gold_floating_population has no rows for the window. Run floating_population.py first.")
    output = REPORTS / f"{args.start}_{args.end}" / "floating_population"
    output.mkdir(parents=True, exist_ok=True)

    print("Reading Gold", flush=True)
    names = zone_names(con)
    period_rows = periods(con)
    nights, holidays = national_timeline(con)
    calendar_rows = patterns(con, ["municipios", *REGION_LEVELS])
    week_rows = patterns(con, ["municipios"], "day_of_week")
    cases = [case for members in CASES.values() for case in members]
    nights_cases = case_nights(con, cases)
    profiles = daytime(con)
    flows = gau_flows(con, [zone for zone, _ in ORIGIN_GAUS])
    size = size_income(calendar_rows, zone_metrics(con))
    empty_tables = emptying_rows(calendar_rows, period_rows)
    district_rows = patterns(con, ["distritos"])
    district_gau = district_zones(con)
    neighbours = gau_neighbours(con)
    flows_whole = whole_window_flows(con)

    print("Preparing the maps", flush=True)
    shape_tolerance = {"GAU": 250, "provincias": 600, "comunidades": 900}
    geos = {level: geo(shapes(con, level, tolerance), names, level) for level, tolerance in shape_tolerance.items()}
    geos["distritos"] = geo(shapes(con, "distritos", 120), names, "distritos")
    cities = city_areas(geos["distritos"], geos["GAU"])
    empty_ids = {zone for days in empty_tables.values() for rows in days.values() for zone in rows.zone_id}
    municipalities = shapes(con, "municipios", 150)
    geos["empty"] = geo(municipalities[municipalities.zone_id.isin(empty_ids)], names, "municipios")
    data = {
        "ratioMap": ratio_map_data(calendar_rows[calendar_rows.zone_level == "GAU"], geos["GAU"], period_rows),
        "nights": {level: nights_data(nightly_values(con, level), geos[level]) for level in REGION_LEVELS},
        "flows": flows_data(flows),
        "daytime": daytime_data(profiles, geos["distritos"], cities),
        "emptying": emptying_data(empty_tables, geos["empty"]),
    }
    data["analysis"] = zone_analysis(calendar_rows[calendar_rows.zone_level == "GAU"], geos["GAU"]["ids"], district_rows,
                                     district_gau, geos["distritos"]["ids"], neighbours, profiles, flows_whole,
                                     geos["provincias"]["ids"], nightly_values(con, "GAU"), data["nights"]["GAU"]["dates"])
    charts = {"timeline": timeline_chart(nights, holidays), "cases": case_chart(nights_cases, CASES, period_rows),
              "scatter": weekday_weekend_scatter(calendar_rows), "week": week_heatmap(week_rows, calendar_rows, CASES),
              "dayNight": day_night_chart(profiles), "income": size["income"], "size": size["size"],
              "sizeIncome": size["heatmap"]}
    gau_outlines = {zone: geos["GAU"]["rings"][geos["GAU"]["ids"].index(zone)]
                    for zone, _ in ORIGIN_GAUS if zone in geos["GAU"]["ids"]}
    config = {"theme": THEME, "noData": NO_DATA, "background": BACKGROUND, "ratioBreaks": RATIO_BREAKS, "ratioColors": RATIO_COLORS,
              "shareBreaks": SHARE_BREAKS, "shareColors": SHARE_COLORS, "pieColors": PIE_COLORS,
              "periodNights": {row.key: int(row.nights) for row in period_rows.itertuples()},
              "dayColors": COLORS, "defaultZone": DEFAULT_ZONE, "minResidents": MIN_RESIDENTS}

    print("Writing the report", flush=True)
    gau_nights = nights[nights.zone_level == "GAU"]
    busiest = gau_nights.loc[gau_nights.away_share.idxmax()]
    quietest = gau_nights.loc[gau_nights.away_share.idxmin()]
    whole_window = calendar_rows[calendar_rows.period == "year|all"]
    weekend = whole_window[(whole_window.zone_level == "GAU") & (whole_window.pattern == "weekend")
                           & (whole_window.avg_residents >= MIN_RESIDENTS)]
    specific = [(row.key, row.label) for row in period_rows.itertuples()]
    seasons = season_options(calendar_rows)
    years = sorted({key.split("|")[1] for key in period_rows.key if key.startswith("year|")})
    day_options = [(day_type, f"{day_type.title()} nights") for day_type in DAY_TYPES]
    reference_zones = sum(1 for residents in data["analysis"]["residents"] if residents and residents >= MIN_RESIDENTS)
    zone_options = sorted(zip(geos["GAU"]["ids"], geos["GAU"]["names"]), key=lambda option: option[1])
    income_sentence = ", ".join(f"{row.Nights} nights {row._2:+.2f}" for row in size["rows"].itertuples()
                                if pd.notna(row._2))

    body = f"""
    <section id="summary">
      <h2>Floating population: who sleeps where?</h2>
      <p><strong>Main question.</strong> Which zones of Spain have many more (or many fewer) people sleeping in
      them than people living there, and on which nights? The <em>presence ratio</em> of a zone is the people who
      slept there divided by its residents (MITMA). Above 1 the zone receives people: tourism, second homes, work
      or study. Below 1 it empties.</p>
      <div class="kpis">
        <div class="kpi">Nights analysed<strong>{gau_nights.date.nunique()}</strong></div>
        <div class="kpi">Busiest night (outside their GAU)<strong>{busiest.away_share:.1%}</strong>
          {busiest.date:%a %d %b %Y}</div>
        <div class="kpi">Quietest night<strong>{quietest.away_share:.1%}</strong>{quietest.date:%a %d %b %Y}</div>
        <div class="kpi">GAU above 1.25 on weekend nights<strong>{(weekend.presence_ratio > 1.25).sum():,}</strong>
          of {len(weekend):,}</div>
      </div>
      <h3>Residents sleeping outside their zone, night by night</h3>
      <p>For a GAU, a province or a community. Dotted lines: holidays in at least ten communities. A night is dated
      by the morning after, so the Saturday value is the night from Friday to Saturday.</p>
      <div id="timeline-chart"></div>
    </section>

    <section id="where">
      <h2>1. Where does the population grow or shrink at night?</h2>
      <p>Average presence ratio of every GAU (large urban areas, and municipalities outside them). Choose a season
      or a year and a night type. Blue zones receive people; red zones lose them.</p>
      <div class="controls">{select('ratio-period', specific, specific[-1][0])}
        {buttons('ratio-day', day_options, 'weekend')}</div>
      <div id="ratio-map"></div>
      {legend(RATIO_BREAKS, RATIO_COLORS)}
      <p class="note">Grey: no published data. MITMA leaves out the residents-at-home row of a few small zones on
      some nights (Checa, Beriáin, El Palau d'Anglesola on every night; Olombrada, Cifuentes and Jadraque on most).
      Without it their ratio would be near 0, so those zones are left out of the ratio on those nights.</p>

      <h3>Night by night</h3>
      <p>The ratio of every night. Press play: the colours blend from one night to the next. Speed 1× is one night
      per second.</p>
      <div class="controls">{buttons('nights-level', [(level, LEVEL_LABELS[level]) for level in REGION_LEVELS], 'GAU')}
        {select('nights-year', [(year, year) for year in years], years[-1])}</div>
      <div id="nights-player"></div>
      {panels('nights-level', [(level, f'<div id="nights-map-{level}"></div>') for level in REGION_LEVELS], 'GAU')}
      {legend(RATIO_BREAKS, RATIO_COLORS)}

      <h3>Case studies</h3>
      <p>Choose a group, and a season or year. The ratio is the people sleeping in the municipality divided by its
      residents that night. Drag across the chart to zoom in; double-click to zoom out.</p>
      <div class="controls">{buttons('case-group', [(group, group) for group in CASES], next(iter(CASES)))}
        {select('case-period', specific, specific[-1][0])}</div>
      <div id="case-chart"></div>
    </section>

    <section id="origins">
      <h2>2. Where do the visitors come from, and where do the residents go?</h2>
      <p>Left: visitors who slept in the GAU, by province of residence. Right: residents of the GAU who slept in
      another zone of Spain, by province where they slept. The chosen GAU is outlined. The shares, the scopes and
      the pies refer only to the chosen GAU.</p>
      <div class="controls">{select('flow-gau', ORIGIN_GAUS, ORIGIN_GAUS[0][0])}
        {select('flow-period', specific, specific[-1][0])}
        {buttons('flow-day', day_options, 'weekend')}</div>
      <div class="grid">
        <div><h4>Where its visitors live</h4><div id="flow-map-inbound"></div>
          <div class="scopes" id="flow-scopes-inbound"></div><div id="flow-pie-inbound"></div></div>
        <div><h4>Where its residents sleep when away</h4><div id="flow-map-outbound"></div>
          <div class="scopes" id="flow-scopes-outbound"></div><div id="flow-pie-outbound"></div></div>
      </div>
      {legend(SHARE_BREAKS, SHARE_COLORS, percent=True)}
      <p class="note">Share of the GAU's visitors (left) or residents away (right) in each province. Residents
      sleeping abroad are not in the right map.</p>
    </section>

    <section id="weekend">
      <h2>3. Weekdays versus weekends</h2>
      <p>Each point is a municipality. Above the diagonal it gains people at the weekend (second homes, leisure);
      below it loses them (work and study places). Choose a season, averaged over all the years of the window.</p>
      {buttons('scatter-season', seasons, seasons[-1][0])}
      <div id="scatter-chart"></div>
      <h3>Ratio by day of the week</h3>
      {buttons('week-season', seasons, seasons[-1][0])}
      <div id="week-chart"></div>
    </section>

    <section id="emptying">
      <h2>4. Which zones empty?</h2>
      <p>The ten municipalities over {MIN_EMPTYING_RESIDENTS:,} residents with the lowest ratio, numbered on the map
      as in the table. Weekend nights empty commuter and university towns and well-off suburbs; holiday nights empty
      the large cities.</p>
      <div class="controls">{select('empty-period', specific, specific[-1][0])}
        {buttons('empty-day', [("weekend", "Weekend nights"), ("holiday", "Holiday nights"),
                               ("weekday", "Weekday nights")], 'weekend')}</div>
      <div id="empty-map"></div>
      {legend(RATIO_BREAKS, RATIO_COLORS)}
      <div id="empty-table"></div>
    </section>

    <section id="day-night">
      <h2>5. How many people are there by day and by night?</h2>
      <p>People in the zone at the end of each hour: the people who slept there, plus the domestic trips that
      arrive, minus those that leave. Business districts fill up by day; commuter towns empty.</p>
      {buttons('day-night-group', [(group, group) for group in DAY_NIGHT_GROUPS], next(iter(DAY_NIGHT_GROUPS)))}
      <h4>Weekdays</h4><div id="day-night-weekday"></div>
      <h4>Weekends</h4><div id="day-night-weekend"></div>
      <h3>Hour by hour, every district</h3>
      <p>People in each district divided by the people who slept there, from 00:00 to 24:00 of an average day.
      Choose a city: its districts and those around it are coloured. Speed 1× is one hour per second.</p>
      <div class="controls">{select('hours-city', [(city["key"], city["label"]) for city in cities], cities[0]["key"])}
        {buttons('hours-day', [(d, f'{d.title()} days') for d in data['daytime']['ratio']], 'weekday')}</div>
      <div id="hours-player"></div>
      <div id="hours-map"></div>
      {legend(RATIO_BREAKS, RATIO_COLORS)}
      <p class="note">Trips are counted from the hour they start, so a long trip arrives in the hour it leaves.
      The estimate keeps the national total of people (checked in Gold), but zones can drift during the day:
      at weekend dawn, people leaving the nightlife of Madrid Centro were not counted as sleeping there, so the
      curve drops below what is really there.</p>
    </section>

    <section id="size-income">
      <h2>6. Does it depend on the size or the income of the place?</h2>
      <p>The {size['count']:,} municipalities with at least {MIN_RESIDENTS:,} residents and an INE income, split into
      ten equal groups (deciles) by income per person and by residents. Points are the median ratio of the decile
      over the whole window; bars go from the 25th to the 75th percentile.</p>
      <div class="grid"><div id="income-chart"></div><div id="size-chart"></div></div>
      <h3>Income within each size group</h3>
      <p>Small places are poorer and receive more visitors, so size can hide or fake an income effect. The heatmap
      crosses the quintiles (median weekend ratio, n municipalities); the table gives the rank correlation
      (Spearman) between income and the ratio, for all municipalities and within each size quintile. Overall:
      {income_sentence}.</p>
      <div id="size-income-chart"></div>
      <h4>Rank correlation between income per person and the presence ratio</h4>{size['table']}
      <p class="note">−1 to 1: positive when richer municipalities have higher ratios. Values near 0 mean income
      does not order the ratio.</p>
    </section>

    <section id="zone">
      <h2>7. Analyse one zone</h2>
      <p>Choose a GAU (or a municipality outside one) on the map, in the list or by typing part of its name. The
      zone is compared with Spain (the {reference_zones:,} zones with at least {MIN_RESIDENTS:,} residents), with its neighbouring zones and
      between its own districts, over the whole window. The labels are the features the national view showed to
      matter: a zone gets one when it is among the 10 % highest (green) or lowest (orange) zones of Spain.</p>
      <div class="controls">{select('zone', zone_options, DEFAULT_ZONE)}
        <input id="zone-search" list="zone-names" placeholder="Type a name and press Enter" size="28">
        <datalist id="zone-names">{"".join(f'<option value="{escape(name)}">' for _, name in zone_options)}</datalist>
        {buttons('zone-day', day_options, 'weekend')}</div>
      <div class="grid">
        <div><h4>Spain: click a zone</h4><div id="zone-pick-map"></div></div>
        <div><h4>The zone (outlined), its districts and its neighbours</h4><div id="zone-detail-map"></div></div>
      </div>
      {legend(RATIO_BREAKS, RATIO_COLORS)}
      <div id="zone-summary"></div>
      <h3>Compared with Spain</h3>
      <div id="zone-features"></div>
      <div class="grid">
        <div><h4>By season (all years)</h4><div id="zone-season-chart"></div></div>
        <div><h4>Hour by hour</h4><div id="zone-hour-chart"></div></div>
      </div>
      <h4>Night by night</h4><div id="zone-night-chart"></div>
      <div class="grid">
        <div><h4>Where its visitors live</h4><div id="zone-inbound"></div></div>
        <div><h4>Where its residents sleep when away</h4><div id="zone-outbound"></div></div>
      </div>
      <div class="grid">
        <div><h4>Its districts</h4><div id="zone-districts"></div></div>
        <div><h4>Its neighbours</h4><div id="zone-neighbours"></div></div>
      </div>
      <p class="note">Neighbours are the GAU-level zones within 300 m of its border. Visitor origins and residents
      away cover the whole window. Dashed lines are the median of Spain's zones.</p>
    </section>

    <section id="method">
      <h2>Method and limits</h2>
      <ul>
        <li>Source: MITMA overnight stays per district (who sleeps where, by residence district) and MITMA trips
        per hour, grouped to municipalities, GAU, provinces and communities through the zoning relation. Gold
        tables: <code>gold_floating_population</code>, <code>gold_floating_patterns</code>,
        <code>gold_floating_flows</code>, <code>gold_daytime_presence</code> (ADR 014, ADR 015).</li>
        <li>Seasons are meteorological and follow the date of the night: winter is December to February
        (2022/2023), spring March to May, summer June to August, autumn September to November.</li>
        <li>MITMA only counts residents of Spain. Foreign tourists are not in the data, so international
        destinations (Canary and Balearic Islands, Costa del Sol) are underestimated.</li>
        <li>Residents are the MITMA residents of the zone that night, wherever they slept. Holidays are the
        zone's regional holidays; a night has the date of the morning after.</li>
        <li>Districts whose residents-at-home row MITMA did not publish that night are left out of the ratio
        (both people present and residents), so they have no ratio instead of a false 0.</li>
        <li>Zones of fewer than {MIN_RESIDENTS:,} residents are left out of the scatter plot and the size and income
        charts.</li>
        <li>A ratio far from 1 on <em>every</em> night type says how MITMA places the nights of that zone, not
        floating population. It can change over time: Hoyo de Manzanares sits at 0.43–0.45 from January to March
        2023 and near 0.9 from April, with the same residents. Compare night types and seasons, not only the level
        of one zone.</li>
        <li>The page draws its own charts and maps (no internet or chart library needed); the Canary Islands are
        moved closer to the peninsula.</li>
      </ul>
    </section>
    """
    payload = json.dumps({"CONFIG": config, "GEO": geos, "DATA": data, "CHARTS": charts, "GAU_OUTLINES": gau_outlines},
                         separators=(",", ":"), allow_nan=False).replace("</", "<\\/")
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Floating population in Spain</title>
    <style>{STYLE}</style></head><body>
    <header><h1>Floating population in Spain</h1>
    <p>Nights from {args.start:%d %B %Y} to {args.end:%d %B %Y}. BQ3 Gold tables at GAU, province and community
    level (districts and municipalities for the details).</p>
    <nav><a href="#where">Where</a><a href="#origins">Origins</a><a href="#weekend">Weekends</a>
    <a href="#emptying">Emptying</a><a href="#day-night">Day and night</a><a href="#size-income">Size and income</a>
    <a href="#zone">One zone</a></nav>
    </header><main>{body}</main>
    <script>const {{CONFIG, GEO, DATA, CHARTS, GAU_OUTLINES}} = {payload};</script>
    <script>{PAGE_SCRIPT}</script></body></html>"""
    (output / "index.html").write_text(html, encoding="utf-8")
    print(f"Report ready at {output / 'index.html'} ({len(html) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
