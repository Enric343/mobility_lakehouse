"""Step 9 · Read the BQ3 Gold tables and write the interactive floating population report.

    python scripts/render_floating_report.py [start] [end] [--lake-dir DIR]

Every number is a query on the BQ3 Gold tables of the window (plus zone names,
polygons and INE metrics from Silver). The report is written to
data/reports/<start>_<end>/floating_population/: index.html with the Plotly
charts (plotly.js is embedded, so it works offline) and maps/*.html with the
Kepler.gl maps, which load kepler.gl from a CDN and need an internet connection.
"""

from html import escape

import pandas as pd
import plotly.graph_objects as go
from keplergl import KeplerGl
from plotly.offline import get_plotlyjs
from plotly.subplots import make_subplots

from common import REPORTS, connect, window_arguments


LEVELS = {"distritos": "Districts", "municipios": "Municipalities", "GAU": "GAU (large urban areas)"}
# Smallest zones are left out of rankings and scatter plots: a ratio over a
# few hundred residents is noise.
MIN_RESIDENTS = 1000
COLORS = {"weekday": "#126880", "weekend": "#bf5a26", "holiday": "#7b3294",
          "same_province": "#9cc9d6", "same_community": "#3f93aa", "other_community": "#bf5a26"}
# Diverging scale for ratios around 1 (fewer people than residents in red, more in blue).
RATIO_COLORS = ["#9c2c45", "#db745d", "#f4c5ad", "#f2f2f2", "#b3d1e3", "#77abcf", "#3d7db7", "#20568b"]
# Upper bound of each ratio colour in the maps: white is 0.97–1.03, as many people as residents.
RATIO_BREAKS = [0.8, 0.9, 0.97, 1.03, 1.1, 1.25, 1.5, None]
WARM_COLORS = ["#fff5eb", "#fdd0a2", "#fd8d3c", "#d94801", "#7f2704"]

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
# Districts for the day versus night profiles.
DAY_NIGHT_CASES = [("distritos", "2807901", "Madrid · Centro"), ("distritos", "2807904", "Madrid · Salamanca"),
                   ("distritos", "2807905", "Madrid · Chamartín"), ("distritos", "2807913", "Madrid · Puente de Vallecas"),
                   ("municipios", "28106", "Parla"), ("municipios", "28006", "Alcobendas"),
                   ("municipios", "37274", "Salamanca (university)"), ("municipios", "25025_AM", "Naut Aran (Baqueira)")]
NOON = 11  # people at the end of hour 11, i.e. at 12:00


def window(alias=""):
    prefix = f"{alias}." if alias else ""
    return f"{prefix}period_start = getvariable('gold_start') AND {prefix}period_end = getvariable('gold_end')"


WINDOW = window()


# ---------------------------------------------------------------------------
# Queries (each returns a pandas DataFrame)
# ---------------------------------------------------------------------------

def zones(con):
    """Name, province, polygon (WGS84, simplified) and centroid of every Spanish zone at the three levels."""
    con.execute("""
        CREATE OR REPLACE TEMP TABLE zones AS
        WITH districts AS (SELECT * FROM lake.main.silver_dim_zone WHERE NOT is_foreign),
        shapes AS (
            SELECT 'distritos' AS zone_level, zone_id, zone_name, province_code, geom, centroid FROM districts
            UNION ALL
            SELECT 'municipios', m.municipality_id, m.municipality_name,
                   (SELECT max(province_code) FROM districts d WHERE d.municipality_id = m.municipality_id), m.geom, m.centroid
            FROM lake.main.silver_dim_municipality m WHERE NOT m.is_foreign
            UNION ALL
            SELECT 'GAU', g.gau_id, g.gau_name,
                   (SELECT max(province_code) FROM districts d WHERE d.gau_id = g.gau_id), g.geom, g.centroid
            FROM lake.main.silver_dim_gau g WHERE NOT g.is_foreign
        )
        SELECT s.zone_level, s.zone_id, replace(s.zone_name, ' agregacion de municipios', ' (group)') AS zone_name,
               s.province_code, p.province_name,
               ST_AsText(ST_ReducePrecision(ST_Transform(ST_SimplifyPreserveTopology(s.geom, 150.0),
                                                         'EPSG:3042', 'EPSG:4326'), 0.0001)) AS geometry,
               ST_X(ST_Transform(s.centroid, 'EPSG:3042', 'EPSG:4326')) AS lon,
               ST_Y(ST_Transform(s.centroid, 'EPSG:3042', 'EPSG:4326')) AS lat
        FROM shapes s LEFT JOIN lake.main.silver_dim_province p USING (province_code)
    """)


def national_timeline(con):
    """Share of residents sleeping outside their zone, per night and level, and the national holidays."""
    nights = con.execute(f"""
        SELECT zone_level, date, sum(residents_away) / sum(residents) AS away_share
        FROM lake.main.gold_floating_population WHERE {WINDOW} GROUP BY ALL ORDER BY date
    """).fetchdf()
    holidays = con.execute("""
        SELECT date, any_value(holiday_name) AS name FROM lake.main.silver_holidays
        WHERE date BETWEEN getvariable('gold_start') AND getvariable('gold_end')
        GROUP BY date HAVING count(DISTINCT ccaa_code) >= 10 ORDER BY date
    """).fetchdf()
    return nights, holidays


def patterns(con, basis="calendar"):
    """Pattern averages of every zone with its name and residents."""
    return con.execute(f"""
        SELECT p.zone_level, p.zone_id, z.zone_name, z.province_name, p.pattern, p.nights, p.avg_residents,
               p.avg_people_present, p.avg_visitors, p.avg_residents_away, p.presence_ratio,
               p.median_presence_ratio, p.max_presence_ratio, p.peak_date
        FROM lake.main.gold_floating_patterns p JOIN zones z USING (zone_level, zone_id)
        WHERE {window('p')} AND p.pattern_basis = ?
    """, [basis]).fetchdf()


def case_nights(con, cases):
    values = ", ".join(f"('{level}', '{zone}')" for level, zone, _ in cases)
    return con.execute(f"""
        SELECT zone_level, zone_id, date, day_type, presence_ratio, people_present, residents
        FROM lake.main.gold_floating_population
        WHERE {WINDOW} AND (zone_level, zone_id) IN ({values}) ORDER BY date
    """).fetchdf()


def case_origins(con, cases):
    values = ", ".join(f"('{level}', '{zone}')" for level, zone, _ in cases)
    return con.execute(f"""
        SELECT o.zone_level, o.zone_id, o.day_type, o.origin_scope, o.residence_province_code,
               p.province_name, o.avg_visitors, o.visitor_share
        FROM lake.main.gold_floating_origins o
        LEFT JOIN lake.main.silver_dim_province p ON p.province_code = o.residence_province_code
        WHERE {window('o')} AND (o.zone_level, o.zone_id) IN ({values})
    """).fetchdf()


def origin_arcs(con):
    """Visitors per night from each province to each municipality of another province (at least 400)."""
    return con.execute(f"""
        WITH province_points AS (
            -- Population-weighted centre of the province's districts.
            SELECT z.province_code, sum(m.population * z.lon) / sum(m.population) AS lon,
                   sum(m.population * z.lat) / sum(m.population) AS lat
            FROM zones z JOIN lake.main.silver_zone_metrics m USING (zone_id)
            WHERE z.zone_level = 'distritos' AND m.population > 0 GROUP BY ALL
        )
        SELECT o.day_type, p.province_name AS origin_province, z.zone_name AS destination, z.province_name AS destination_province,
               round(o.avg_visitors) AS visitors_per_night, round(100 * o.visitor_share, 1) AS share_of_visitors_pct,
               pp.lat AS origin_lat, pp.lon AS origin_lon, z.lat AS destination_lat, z.lon AS destination_lon
        FROM lake.main.gold_floating_origins o
        JOIN zones z ON z.zone_level = o.zone_level AND z.zone_id = o.zone_id
        JOIN province_points pp ON pp.province_code = o.residence_province_code
        JOIN lake.main.silver_dim_province p ON p.province_code = o.residence_province_code
        WHERE {window('o')} AND o.zone_level = 'municipios' AND o.origin_scope <> 'same_province'
          AND o.avg_visitors >= 400
    """).fetchdf()


def night_points(con):
    """Municipality centroids per night where the presence differs from the residents by 15 % or more."""
    return con.execute(f"""
        SELECT strftime(f.date, '%Y-%m-%d 00:00') AS night, z.zone_name AS municipality, f.day_type,
               round(f.residents) AS residents, round(f.people_present) AS people_present,
               round(f.net_floating_people) AS net_floating_people, round(f.presence_ratio, 3) AS presence_ratio,
               z.lat, z.lon
        FROM lake.main.gold_floating_population f JOIN zones z USING (zone_level, zone_id)
        WHERE {window('f')} AND f.zone_level = 'municipios' AND f.residents >= {MIN_RESIDENTS}
          AND abs(f.presence_ratio - 1) >= 0.15
    """).fetchdf()


def daytime(con):
    """People at every hour relative to the people sleeping in the zone, per day type."""
    return con.execute(f"""
        SELECT zone_level, zone_id, day_type, hour_of_day, avg_night_people, avg_people_present,
               avg_people_present / nullif(avg_night_people, 0) AS day_night_ratio
        FROM lake.main.gold_daytime_presence WHERE {WINDOW}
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
# Kepler.gl maps
# ---------------------------------------------------------------------------

def color_range(colors, name):
    return {"name": name, "type": "custom", "category": "Custom", "colors": colors}


def ratio_range(name):
    """Fixed ratio classes centred on 1 (Kepler's custom scale), so the colours mean the same on every map."""
    return {**color_range(RATIO_COLORS, name), "colorMap": [list(pair) for pair in zip(RATIO_BREAKS, RATIO_COLORS)]}


def polygon_layer(data_id, label, field, visible):
    return {"id": f"{data_id}_{field}", "type": "geojson",
            "config": {"dataId": data_id, "label": label, "columns": {"geojson": "geometry"}, "isVisible": visible,
                       "colorUI": {}, "visConfig": {"opacity": 0.85, "strokeOpacity": 0.4, "thickness": 0.3,
                                                    "filled": True, "stroked": True, "strokeColor": [255, 255, 255],
                                                    "colorRange": ratio_range(label)}},
            "visualChannels": {"colorField": {"name": field, "type": "real"}, "colorScale": "custom"}}


def kepler_html(path, datasets, layers, filters=(), center=(40.0, -3.7, 5.2)):
    """Write a standalone Kepler.gl map with the given datasets, layers and filters."""
    tooltips = {name: [{"name": column, "format": None} for column in frame.columns
                       if column not in ("geometry", "lat", "lon", "origin_lat", "origin_lon",
                                         "destination_lat", "destination_lon")][:8]
                for name, frame in datasets.items()}
    config = {"version": "v1", "config": {
        "visState": {"layers": layers, "filters": list(filters),
                     "interactionConfig": {"tooltip": {"enabled": True, "fieldsToShow": tooltips}}},
        "mapState": {"latitude": center[0], "longitude": center[1], "zoom": center[2]},
        "mapStyle": {"styleType": "positron"}}}
    KeplerGl(data=dict(datasets), config=config).save_to_html(file_name=str(path), read_only=False, center_map=False)


def ratio_map(path, pattern_rows, zone_rows):
    """Presence ratio per zone on weekday, weekend and holiday nights, one dataset per level."""
    datasets, layers = {}, []
    for level, label in LEVELS.items():
        rows = pattern_rows[pattern_rows.zone_level == level]
        wide = rows.pivot_table(index="zone_id", columns="pattern", values="presence_ratio")
        wide.columns = [f"ratio_{column}" for column in wide.columns]
        peak = rows[rows.pattern == "weekend"].set_index("zone_id")[["avg_residents"]]
        frame = (peak.join(wide).join(rows.groupby("zone_id").max_presence_ratio.max().rename("peak_ratio"))
                 .reset_index().merge(zone_rows[zone_rows.zone_level == level], on="zone_id"))
        frame = frame.assign(residents=frame.avg_residents.round())[
            ["zone_name", "province_name", "residents", *[c for c in ("ratio_weekday", "ratio_weekend", "ratio_holiday")
                                                          if c in frame], "peak_ratio", "geometry"]].round(3)
        data_id = f"{level}"
        datasets[data_id] = frame
        for field, visible in (("ratio_weekend", level == "municipios"), ("ratio_weekday", False), ("ratio_holiday", False)):
            if field in frame:
                layers.append(polygon_layer(data_id, f"{label} · {field.split('_')[1]} nights", field, visible))
    kepler_html(path, datasets, layers)


def nights_map(path, points):
    """Animated points: municipalities with at least 15 % more or fewer people than residents, night by night."""
    start = pd.Timestamp(points.night.min()).value // 10**6
    day = 24 * 3600 * 1000
    layer = {"id": "nights", "type": "point",
             "config": {"dataId": "nights", "label": "Presence ratio per night",
                        "columns": {"lat": "lat", "lng": "lon"}, "isVisible": True,
                        "visConfig": {"radius": 14, "opacity": 0.85, "filled": True,
                                      "colorRange": ratio_range("ratio")}},
             "visualChannels": {"colorField": {"name": "presence_ratio", "type": "real"}, "colorScale": "custom"}}
    time_filter = {"dataId": ["nights"], "id": "night_filter", "name": ["night"], "type": "timeRange",
                   "value": [start, start + day - 1], "enlarged": True, "plotType": "histogram",
                   "animationWindow": "free", "speed": 1}
    kepler_html(path, {"nights": points}, [layer], [time_filter])


def origins_map(path, arcs):
    layers = []
    for day_type, visible in (("weekend", True), ("holiday", False), ("weekday", False)):
        data_id = f"{day_type}_arcs"
        layers.append({"id": data_id, "type": "arc",
                       "config": {"dataId": data_id, "label": f"Visitors from other provinces · {day_type} nights",
                                  "columns": {"lat0": "origin_lat", "lng0": "origin_lon",
                                              "lat1": "destination_lat", "lng1": "destination_lon"},
                                  "isVisible": visible,
                                  "visConfig": {"opacity": 0.45, "thickness": 1, "sizeRange": [0.3, 10],
                                                "colorRange": color_range(WARM_COLORS[1:], "visitors"),
                                                "targetColor": [191, 90, 38]}},
                       "visualChannels": {"colorField": {"name": "visitors_per_night", "type": "real"},
                                          "colorScale": "quantile",
                                          "sizeField": {"name": "visitors_per_night", "type": "real"}, "sizeScale": "linear"}})
    datasets = {f"{day_type}_arcs": arcs[arcs.day_type == day_type].drop(columns="day_type")
                for day_type in ("weekend", "holiday", "weekday")}
    kepler_html(path, {name: frame for name, frame in datasets.items() if len(frame)},
                [layer for layer in layers if layer["config"]["dataId"] in datasets
                 and len(datasets[layer["config"]["dataId"]])], center=(40.0, -3.7, 5.5))


def day_night_map(path, noon, zone_rows):
    datasets, layers = {}, []
    for level, visible in (("distritos", True), ("municipios", False)):
        rows = noon[noon.zone_level == level].pivot_table(index="zone_id", columns="day_type", values="day_night_ratio")
        rows.columns = [f"noon_ratio_{column}" for column in rows.columns]
        nights = noon[(noon.zone_level == level) & (noon.day_type == "weekday")].set_index("zone_id").avg_night_people
        frame = (rows.join(nights.round().rename("people_at_night")).reset_index()
                 .merge(zone_rows[zone_rows.zone_level == level], on="zone_id"))
        frame = frame[frame.people_at_night >= MIN_RESIDENTS][
            ["zone_name", "province_name", "people_at_night",
             *[c for c in ("noon_ratio_weekday", "noon_ratio_weekend", "noon_ratio_holiday") if c in frame], "geometry"]
        ].round(3)
        datasets[level] = frame
        for field, show in (("noon_ratio_weekday", visible), ("noon_ratio_weekend", False)):
            layers.append(polygon_layer(level, f"{LEVELS[level]} · people at 12:00 / at night, {field.split('_')[-1]}",
                                        field, show))
    kepler_html(path, datasets, layers, center=(40.42, -3.70, 9.5))


# ---------------------------------------------------------------------------
# Plotly charts and HTML helpers
# ---------------------------------------------------------------------------

LAYOUT = dict(template="plotly_white", font=dict(family="system-ui, sans-serif", size=13, color="#183143"),
              margin=dict(l=60, r=20, t=50, b=50), hovermode="closest")


def chart(figure, height=420):
    figure.update_layout(height=height, **LAYOUT)
    return figure.to_html(full_html=False, include_plotlyjs=False, config={"displaylogo": False})


def table(frame):
    def cell(value):
        if isinstance(value, float):
            return f"{value:,.0f}" if abs(value) >= 100 else f"{value:,.2f}"
        return value
    return f'<div class="table">{frame.map(cell).to_html(index=False, border=0, na_rep="–")}</div>'


def ratio_legend():
    """The fixed colour classes of the ratio maps."""
    bounds = [None, *RATIO_BREAKS[:-1]]
    items = "".join(
        f'<span><i style="background:{color}"></i>'
        f'{"below " + str(high) if low is None else ("above " + str(low) if high is None else f"{low}–{high}")}</span>'
        for low, high, color in zip(bounds, RATIO_BREAKS, RATIO_COLORS))
    return f'<p class="legend">{items}</p>'


def iframe(name, title):
    return (f'<p class="map-link"><a href="maps/{name}" target="_blank">Open the map in a new tab ↗</a></p>'
            f'<iframe src="maps/{name}" title="{escape(title)}" loading="lazy"></iframe>')


def timeline_chart(nights, holidays):
    figure = go.Figure()
    for level, label in LEVELS.items():
        rows = nights[nights.zone_level == level]
        figure.add_trace(go.Scatter(x=rows.date, y=rows.away_share, name=label, mode="lines",
                                    hovertemplate="%{x|%a %d %b}: %{y:.1%}<extra>" + label + "</extra>"))
    for row in holidays.itertuples():
        figure.add_vline(x=row.date, line=dict(color="#bbb", dash="dot", width=1))
    figure.update_layout(yaxis=dict(title="Residents sleeping outside their zone", tickformat=".0%"),
                         xaxis_title="Night (dated by the morning after)", legend=dict(orientation="h", y=1.1))
    return chart(figure)


def case_chart(nights, cases):
    """One line per case-study zone; buttons show one group of cases at a time."""
    figure = go.Figure()
    groups, visible_by_group = list(cases), []
    for group, members in cases.items():
        for level, zone, label in members:
            rows = nights[(nights.zone_level == level) & (nights.zone_id == zone)]
            figure.add_trace(go.Scatter(x=rows.date, y=rows.presence_ratio, name=label, mode="lines",
                                        visible=group == groups[0], customdata=rows[["people_present", "residents"]],
                                        hovertemplate="%{x|%a %d %b}: ratio %{y:.2f}<br>%{customdata[0]:,.0f} present"
                                                      " / %{customdata[1]:,.0f} residents<extra>" + label + "</extra>"))
            visible_by_group.append(group)
    buttons = [dict(label=group, method="update", args=[{"visible": [g == group for g in visible_by_group]}])
               for group in groups]
    figure.add_hline(y=1, line=dict(color="#183143", dash="dash", width=1))
    figure.update_layout(updatemenus=[dict(type="buttons", direction="right", buttons=buttons, x=0, y=1.18,
                                           xanchor="left", showactive=True)],
                         yaxis_title="People sleeping / residents", legend=dict(orientation="h", y=-0.2))
    return chart(figure, 480)


def week_heatmap(week_rows, cases):
    order = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "holiday"]
    names, values = [], []
    for members in cases.values():
        for level, zone, label in members:
            rows = week_rows[(week_rows.zone_level == level) & (week_rows.zone_id == zone)].set_index("pattern")
            names.append(label)
            values.append([rows.presence_ratio.get(day) for day in order])
    figure = go.Figure(go.Heatmap(z=values, x=[f"{day.title()} date" for day in order], y=names, zmid=1,
                                  colorscale=[[0, RATIO_COLORS[0]], [0.5, "#f7f7f7"], [1, RATIO_COLORS[-1]]],
                                  zmin=0.6, zmax=1.4, texttemplate="%{z:.2f}", colorbar=dict(title="Ratio"),
                                  hovertemplate="%{y} · %{x}: %{z:.2f}<extra></extra>"))
    figure.update_layout(yaxis=dict(autorange="reversed"), xaxis_title="Date of the night (Saturday = Friday night)")
    return chart(figure, 120 + 26 * len(names))


def weekday_weekend_scatter(calendar_rows):
    rows = calendar_rows[(calendar_rows.zone_level == "municipios") & (calendar_rows.avg_residents >= MIN_RESIDENTS)]
    wide = rows.pivot_table(index=["zone_id", "zone_name", "province_name"], columns="pattern",
                            values="presence_ratio").reset_index()
    residents = rows[rows.pattern == "weekday"].set_index("zone_id").avg_residents
    wide["residents"] = wide.zone_id.map(residents)
    wide = wide.dropna(subset=["weekday", "weekend", "residents"])
    figure = go.Figure(go.Scatter(
        x=wide.weekday, y=wide.weekend, mode="markers", text=wide.zone_name + " (" + wide.province_name.fillna("") + ")",
        marker=dict(size=4 + 18 * (wide.residents / wide.residents.max()) ** 0.5, color=wide.weekend / wide.weekday,
                    colorscale=[[0, RATIO_COLORS[0]], [0.5, "#dddddd"], [1, RATIO_COLORS[-1]]], cmid=1,
                    cmin=0.8, cmax=1.25, line=dict(width=0), opacity=0.7, colorbar=dict(title="Weekend /<br>weekday")),
        customdata=wide.residents, hovertemplate="%{text}<br>weekday %{x:.2f} · weekend %{y:.2f}"
                                                 "<br>%{customdata:,.0f} residents<extra></extra>"))
    low = float(wide[["weekday", "weekend"]].min().min())
    high = float(wide[["weekday", "weekend"]].max().max())
    figure.add_trace(go.Scatter(x=[low, high], y=[low, high], mode="lines", hoverinfo="skip", showlegend=False,
                                line=dict(color="#183143", dash="dash", width=1)))
    figure.update_layout(showlegend=False, xaxis=dict(title="Weekday nights: people / residents", type="log"),
                         yaxis=dict(title="Weekend nights: people / residents", type="log"))
    return chart(figure, 560)


def origin_chart(origins, cases):
    labels = [(level, zone, label) for members in cases.values() for level, zone, label in members]
    figure = make_subplots(rows=1, cols=2, shared_yaxes=True, subplot_titles=("Weekday nights", "Weekend nights"))
    for column, day_type in enumerate(("weekday", "weekend"), start=1):
        for scope, name in (("same_province", "Same province"), ("same_community", "Same community"),
                            ("other_community", "Other community")):
            shares, visitors = [], []
            for level, zone, _ in labels:
                rows = origins[(origins.zone_level == level) & (origins.zone_id == zone) & (origins.day_type == day_type)]
                shares.append(rows[rows.origin_scope == scope].visitor_share.sum())
                visitors.append(rows[rows.origin_scope == scope].avg_visitors.sum())
            figure.add_trace(go.Bar(y=[label for *_, label in labels], x=shares, name=name, orientation="h",
                                    marker_color=COLORS[scope], showlegend=column == 1, legendgroup=scope,
                                    customdata=visitors,
                                    hovertemplate="%{y}: %{x:.0%} (%{customdata:,.0f} visitors per night)"
                                                  "<extra>" + name + "</extra>"),
                             row=1, col=column)
    figure.update_layout(barmode="stack", legend=dict(orientation="h", y=1.12), yaxis=dict(autorange="reversed"))
    figure.update_xaxes(title_text="Share of the visitors", tickformat=".0%", range=[0, 1])
    return chart(figure, 140 + 24 * len(labels))


def top_origins(origins, cases):
    rows = []
    for members in cases.values():
        for level, zone, label in members:
            for day_type in ("weekend", "holiday"):
                selected = origins[(origins.zone_level == level) & (origins.zone_id == zone) &
                                   (origins.day_type == day_type)].nlargest(3, "avg_visitors")
                if len(selected):
                    rows.append({"Zone": label, "Nights": day_type,
                                 "Top origin provinces (share of visitors)": ", ".join(
                                     f"{r.province_name} {r.visitor_share:.0%}" for r in selected.itertuples())})
    return table(pd.DataFrame(rows))


def ranking(calendar_rows, level, pattern, lowest):
    rows = calendar_rows[(calendar_rows.zone_level == level) & (calendar_rows.pattern == pattern)
                         & (calendar_rows.avg_residents >= MIN_RESIDENTS)]
    rows = rows.nsmallest(10, "presence_ratio") if lowest else rows.nlargest(10, "presence_ratio")
    return table(pd.DataFrame({
        "Zone": rows.zone_name, "Province": rows.province_name, "Residents": rows.avg_residents.round(),
        "People sleeping": rows.avg_people_present.round(), "Ratio": rows.presence_ratio.round(2),
        "Highest night": rows.max_presence_ratio.round(2), "Night of the peak": rows.peak_date.astype(str)}))


def day_night_chart(profiles, day_type):
    figure = go.Figure()
    for level, zone, label in DAY_NIGHT_CASES:
        rows = profiles[(profiles.zone_level == level) & (profiles.zone_id == zone)
                        & (profiles.day_type == day_type)].sort_values("hour_of_day")
        figure.add_trace(go.Scatter(x=rows.hour_of_day + 1, y=rows.day_night_ratio, name=label, mode="lines",
                                    customdata=rows.avg_people_present,
                                    hovertemplate="%{x}:00 · %{y:.2f} × night (%{customdata:,.0f} people)"
                                                  "<extra>" + label + "</extra>"))
    figure.add_hline(y=1, line=dict(color="#183143", dash="dash", width=1))
    figure.update_layout(xaxis=dict(title="Hour of the day (end of hour)", dtick=3, range=[1, 24]),
                         yaxis_title="People in the zone / people sleeping there", legend=dict(orientation="h", y=-0.2),
                         title=f"{day_type.title()} days")
    return chart(figure, 460)


def size_income_tables(calendar_rows, metrics):
    rows = calendar_rows[(calendar_rows.zone_level == "municipios") & (calendar_rows.avg_residents >= MIN_RESIDENTS)]
    rows = rows.merge(metrics, on="zone_id", how="left")
    rows["Residents"] = pd.cut(rows.avg_residents, [0, 5000, 20000, 100000, float("inf")],
                               labels=["1k–5k", "5k–20k", "20k–100k", "over 100k"], right=False)
    rows["Income per person"] = pd.qcut(rows.income_per_person, 5,
                                        labels=["Q1 (lowest)", "Q2", "Q3", "Q4", "Q5 (highest)"])
    tables = []
    for group in ("Residents", "Income per person"):
        summary = rows.pivot_table(index=group, columns="pattern", values="presence_ratio", aggfunc="median",
                                   observed=True)
        summary = summary[[c for c in ("weekday", "weekend", "holiday") if c in summary]].round(3)
        summary.columns = [f"Median ratio, {c} nights" for c in summary.columns]
        counts = rows[rows.pattern == "weekday"].groupby(group, observed=True).size().rename("Municipalities")
        tables.append(table(summary.join(counts).reset_index()))
    return tables, rows


def income_scatter(rows, pattern):
    rows = rows[(rows.pattern == pattern) & rows.income_per_person.notna()]
    figure = go.Figure(go.Scatter(
        x=rows.avg_residents, y=rows.presence_ratio, mode="markers", text=rows.zone_name,
        marker=dict(size=5, color=rows.income_per_person, colorscale="Viridis", opacity=0.65, line=dict(width=0),
                    colorbar=dict(title="Income per<br>person (€)")),
        customdata=rows.income_per_person,
        hovertemplate="%{text}<br>%{x:,.0f} residents · ratio %{y:.2f}<br>%{customdata:,.0f} € per person<extra></extra>"))
    figure.add_hline(y=1, line=dict(color="#183143", dash="dash", width=1))
    figure.update_layout(xaxis=dict(title="Residents (MITMA)", type="log"),
                         yaxis=dict(title=f"People / residents, {pattern} nights", type="log"))
    return chart(figure, 480)


STYLE = """
  body { margin: 0; color: #183143; background: #edf2f4; font: 16px/1.55 system-ui, sans-serif }
  header { background: #143447; color: white; padding: 2rem max(1.25rem, calc((100% - 68rem)/2)) }
  header p { color: #d4e7ed; margin: .3rem 0 }
  main { max-width: 72rem; margin: auto; padding: 0 1rem 2rem }
  section { background: white; padding: clamp(1rem, 3vw, 2rem); margin: 1rem 0; border-radius: 10px }
  nav a { color: #d4e7ed; margin-right: 1rem }
  iframe { width: 100%; height: 560px; border: 1px solid #d5e0e6; border-radius: 8px }
  .map-link { margin: .3rem 0; font-size: .9rem; text-align: right }
  .note { color: #4b6371; font-size: .94rem }
  .kpis { display: flex; gap: 1rem; flex-wrap: wrap }
  .kpi { flex: 1 1 12rem; background: #edf4f6; border-radius: 8px; padding: .8rem 1rem }
  .kpi strong { display: block; font-size: 1.6rem }
  .table { overflow-x: auto }
  table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; margin: .5rem 0 1rem; font-size: .93rem }
  th, td { text-align: left; padding: .35rem .6rem; border-bottom: 1px solid #e0eaef }
  th { background: #edf4f6 }
  details { margin: .6rem 0 } summary { cursor: pointer; font-weight: 600 }
  .legend { display: flex; flex-wrap: wrap; gap: .3rem 1rem; font-size: .88rem; margin: .4rem 0 1rem }
  .legend i { display: inline-block; width: 1.1rem; height: .8rem; margin-right: .3rem; vertical-align: -1px;
              border: 1px solid #ccd }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(30rem, 1fr)); gap: 1rem }
"""


def main():
    args = window_arguments(__doc__)
    con = connect(args.lake_dir, read_only=True)
    con.execute("SET VARIABLE gold_start = ?::DATE", [args.start])
    con.execute("SET VARIABLE gold_end = ?::DATE", [args.end])
    if not con.execute(f"SELECT count(*) FROM lake.main.gold_floating_population WHERE {WINDOW}").fetchall()[0][0]:
        raise SystemExit("gold_floating_population has no rows for the window. Run floating_population.py first.")
    output = REPORTS / f"{args.start}_{args.end}" / "floating_population"
    (output / "maps").mkdir(parents=True, exist_ok=True)

    print("Reading Gold", flush=True)
    zones(con)
    zone_rows = con.execute("SELECT * FROM zones").fetchdf()
    nights, holidays = national_timeline(con)
    calendar_rows = patterns(con, "calendar")
    week_rows = patterns(con, "day_of_week")
    cases = [case for members in CASES.values() for case in members]
    nights_cases = case_nights(con, cases)
    origins = case_origins(con, cases)
    profiles = daytime(con)
    noon = profiles[profiles.hour_of_day == NOON]
    size_tables, metric_rows = size_income_tables(calendar_rows, zone_metrics(con))

    print("Writing the Kepler.gl maps", flush=True)
    ratio_map(output / "maps/presence_ratio.html", calendar_rows, zone_rows)
    nights_map(output / "maps/nights.html", night_points(con))
    origins_map(output / "maps/origins.html", origin_arcs(con))
    day_night_map(output / "maps/day_night.html", noon, zone_rows)

    print("Writing the report", flush=True)
    municipal = nights[nights.zone_level == "municipios"]
    busiest = municipal.loc[municipal.away_share.idxmax()]
    quietest = municipal.loc[municipal.away_share.idxmin()]
    weekend = calendar_rows[(calendar_rows.zone_level == "municipios") & (calendar_rows.pattern == "weekend")
                            & (calendar_rows.avg_residents >= MIN_RESIDENTS)]
    has_holidays = (calendar_rows.pattern == "holiday").any()
    holiday_ranking = "".join(f"<h4>{label} · holiday nights</h4>{ranking(calendar_rows, level, 'holiday', False)}"
                              for level, label in LEVELS.items()) if has_holidays else ""
    rankings = "".join(f"""
      <details{' open' if level == 'municipios' else ''}><summary>{label}</summary>
        <h4>Most people per resident · weekend nights</h4>{ranking(calendar_rows, level, 'weekend', False)}
        <h4>Most people per resident · weekday nights</h4>{ranking(calendar_rows, level, 'weekday', False)}
        <h4>Fewest people per resident · weekend nights</h4>{ranking(calendar_rows, level, 'weekend', True)}
      </details>""" for level, label in LEVELS.items())
    noon_municipal = noon[(noon.zone_level == "municipios") & (noon.day_type == "weekday")
                          & (noon.avg_night_people >= 20000)].merge(zone_rows[zone_rows.zone_level == "municipios"], on="zone_id")
    noon_table = lambda frame: table(pd.DataFrame({  # noqa: E731
        "Municipality": frame.zone_name, "Province": frame.province_name,
        "People at night": frame.avg_night_people.round(), "People at 12:00": frame.avg_people_present.round(),
        "Ratio": frame.day_night_ratio.round(2)}))

    body = f"""
    <section id="summary">
      <h2>Floating population: who sleeps where?</h2>
      <p><strong>Main question.</strong> Which zones of Spain have many more (or many fewer) people sleeping in
      them than people living there, and on which nights? The <em>presence ratio</em> of a zone is the people who
      slept there divided by its residents (MITMA). Above 1 the zone receives people: tourism, second homes, work
      or study. Below 1 it empties.</p>
      <div class="kpis">
        <div class="kpi">Nights analysed<strong>{municipal.date.nunique()}</strong></div>
        <div class="kpi">Busiest night (outside their municipality)<strong>{busiest.away_share:.1%}</strong>
          {busiest.date:%a %d %b %Y}</div>
        <div class="kpi">Quietest night<strong>{quietest.away_share:.1%}</strong>{quietest.date:%a %d %b %Y}</div>
        <div class="kpi">Municipalities above 1.25 on weekend nights<strong>{(weekend.presence_ratio > 1.25).sum():,}</strong>
          of {len(weekend):,}</div>
      </div>
      <h3>Residents sleeping outside their zone, night by night</h3>
      <p>Dotted lines: holidays in at least ten communities. A night is dated by the morning after, so the
      Saturday value is the night from Friday to Saturday.</p>
      {timeline_chart(nights, holidays)}
    </section>

    <section id="where">
      <h2>1 · Where does the population grow or shrink at night?</h2>
      <p>Average presence ratio per zone on weekday, weekend and holiday nights. Layers for the three levels and
      night types can be switched on in the Kepler.gl panel. Blue zones receive people; red zones lose them.</p>
      {iframe('presence_ratio.html', 'Presence ratio map')}
      {ratio_legend()}
      <h3>Night by night</h3>
      <p>Municipalities whose presence differs from their residents by 15 % or more. Press play on the time bar
      to follow weekends, Holy Week and the ski season.</p>
      {iframe('nights.html', 'Presence ratio per night')}
      {ratio_legend()}
      <h3>Rankings</h3>
      <p class="note">Zones with at least {MIN_RESIDENTS:,} residents. “Highest night” is the largest ratio of any
      single night of the window.</p>
      {rankings}
      {f'<details><summary>Holiday nights</summary>{holiday_ranking}</details>' if has_holidays else ''}
      <h3>Case studies</h3>
      <p>Choose a group. The ratio is the people sleeping in the municipality divided by its residents that night.</p>
      {case_chart(nights_cases, CASES)}
    </section>

    <section id="origins">
      <h2>2 · Where do the visitors come from?</h2>
      <p>Visitors are people sleeping in the zone who live in another zone of the same level, split by the
      province of residence. Arcs: municipalities that receive at least 400 visitors per night from another province.</p>
      {iframe('origins.html', 'Origin of the visitors')}
      {origin_chart(origins, CASES)}
      <details><summary>Top origin provinces of each case study</summary>{top_origins(origins, CASES)}</details>
    </section>

    <section id="weekend">
      <h2>3 · Weekdays versus weekends</h2>
      <p>Each point is a municipality. Above the diagonal it gains people at the weekend (second homes, leisure);
      below it loses them (work and study places).</p>
      {weekday_weekend_scatter(calendar_rows)}
      <h3>Ratio by day of the week</h3>
      {week_heatmap(week_rows, CASES)}
    </section>

    <section id="emptying">
      <h2>4 · Which zones empty?</h2>
      <p>The red zones of the map and the “fewest people” rankings above. Weekend nights empty commuter and
      university towns and well-off suburbs. Holiday nights empty the large cities.</p>
      <h4>Weekend nights · lowest ratio, municipalities over 20,000 residents</h4>
      {ranking(calendar_rows[calendar_rows.avg_residents >= 20000], 'municipios', 'weekend', True)}
      {f"<h4>Holiday nights · lowest ratio, municipalities over 20,000 residents</h4>{ranking(calendar_rows[calendar_rows.avg_residents >= 20000], 'municipios', 'holiday', True)}" if has_holidays else ''}
    </section>

    <section id="day-night">
      <h2>5 · How many people are there by day and by night?</h2>
      <p>People in the zone at the end of each hour: the people who slept there, plus the domestic trips that
      arrive, minus those that leave. Business districts fill up by day; commuter towns empty.</p>
      {day_night_chart(profiles, 'weekday')}
      {day_night_chart(profiles, 'weekend')}
      {iframe('day_night.html', 'People at 12:00 versus at night')}
      {ratio_legend()}
      <div class="grid">
        <div><h4>Weekday, highest ratio at 12:00</h4>
        {noon_table(noon_municipal.nlargest(10, 'day_night_ratio'))}</div>
        <div><h4>Weekday, lowest ratio at 12:00</h4>{noon_table(noon_municipal.nsmallest(10, 'day_night_ratio'))}</div>
      </div>
      <p class="note">Municipalities with more than 20,000 people at night.</p>
      <p class="note">Trips are counted from the hour they start, so a long trip arrives in the hour it leaves.
      The estimate keeps the national total of people (checked in Gold), but zones can drift during the day:
      at weekend dawn, people leaving the nightlife of Madrid Centro were not counted as sleeping there, so the
      curve drops below what is really there.</p>
    </section>

    <section id="size-income">
      <h2>6 · Does it depend on the size or the income of the place?</h2>
      <p>Median presence ratio of the municipalities with at least {MIN_RESIDENTS:,} residents, by residents and by
      income per person (INE, population-weighted from districts). Medians, because the ratio is very skewed.</p>
      <div class="grid"><div>{size_tables[0]}</div><div>{size_tables[1]}</div></div>
      {income_scatter(metric_rows, 'weekend')}
    </section>

    <section id="method">
      <h2>Method and limits</h2>
      <ul>
        <li>Source: MITMA overnight stays per district (who sleeps where, by residence district) and MITMA trips
        per hour, grouped to municipalities and GAU through the zoning relation. Gold tables:
        <code>gold_floating_population</code>, <code>gold_floating_patterns</code>,
        <code>gold_floating_origins</code>, <code>gold_daytime_presence</code> (ADR 014).</li>
        <li>MITMA only counts residents of Spain. Foreign tourists are not in the data, so international
        destinations (Canary and Balearic Islands, Costa del Sol) are underestimated.</li>
        <li>Residents are the MITMA residents of the zone that night, wherever they slept. Holidays are the
        zone's regional holidays; a night has the date of the morning after.</li>
        <li>Zones of fewer than {MIN_RESIDENTS:,} residents are left out of rankings and scatter plots.</li>
        <li>A ratio far from 1 on <em>every</em> night type says how MITMA places the nights of that zone, not
        floating population: Hoyo de Manzanares stays near 0.56 on weekdays, weekends and holidays, and a few
        small groups have residents but nobody sleeping there. Compare night types to cancel such fixed biases.</li>
      </ul>
    </section>
    """
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Floating population in Spain</title>
    <style>{STYLE}</style><script>{get_plotlyjs()}</script></head><body>
    <header><h1>Floating population in Spain</h1>
    <p>Nights from {args.start:%d %B %Y} to {args.end:%d %B %Y} · BQ3 Gold tables at district, municipality and GAU level</p>
    <nav><a href="#where">Where</a><a href="#origins">Origins</a><a href="#weekend">Weekends</a>
    <a href="#emptying">Emptying</a><a href="#day-night">Day and night</a><a href="#size-income">Size and income</a></nav>
    </header><main>{body}</main></body></html>"""
    (output / "index.html").write_text(html, encoding="utf-8")
    print(f"Report ready at {output / 'index.html'}")


if __name__ == "__main__":
    main()
