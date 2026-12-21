# 015. BQ3 by season, at five levels, with two-way flows and an in-page report

Supersedes, in part, [014](014-floating-population.md): the levels, the
periods, `gold_floating_origins`, and the Kepler.gl maps and Plotly charts of the report.

## Context and problem

Two reviews of the January–April 2023 report asked for:

- GAU, provinces and communities in the national chart and the
  night-by-night map.
- Every map and table filtered by season of a year, season over all years, or
  whole year.
- For a chosen GAU, where its visitors come from and where its residents go.
- A night-by-night map that blends colours between nights, with speed buttons
  and working inside the page.
- Charts whose style can be changed later, switched by the page's own tabs.
- An analysis of one chosen zone, compared with Spain, its neighbours and its
  districts, using what the national view showed to matter.
- An income analysis with quantiles.

The review also found zones that stay near ratio 0 on every night: Olombrada,
Jadraque, Checa. Here MITMA leaves out the row of residents sleeping at home
(residence = overnight district). Over January–April this happened in 15
inhabited districts. Three of them never have the row (Checa, Beriáin,
El Palau d'Anglesola); Olombrada has it on 2 of 120 nights, at about 3,200
people. Without that row, residents and people present lose the people at
home, and the ratio falls to almost 0.

## Decision

- **Levels.** `zone_level` adds `provincias` and `comunidades`. The nightly
  BQ3 tables (population, patterns, flows) are built at the five levels.
  `gold_daytime_presence` stays at the three MITMA levels. BQ1 and BQ2 keep
  their three levels.
- **Periods.** Seasons are meteorological and follow the date of the night:
  winter is December to February (`season_year` `2022/2023`), spring March to
  May, summer June to August, autumn September to November. Patterns and flows
  have one row per zone and period. A period is a season of one year, a season
  over all years (`season_year = 'all'`), a calendar year (`season = 'year'`)
  or the whole window (`year`, `all`). Each night also carries its `season` and
  `season_year`.
- **Flows.** `gold_floating_flows` replaces `gold_floating_origins`.
  `inbound` rows give the visitors by province of residence. `outbound` rows
  give the residents away by Spanish province where they slept. `flow_scope`
  compares that province with the zone's own province and community.
- **Missing at-home rows.** A district with residents that night but no
  at-home row is left out of the ratio: `presence_ratio` divides people present
  by residents over the overnight rows that touch no such district, on both
  sides. A zone made only of them has a null ratio; a province loses a village.
  The pattern ratio sums the same rows over its nights; `ratio_nights` counts
  the nights with a ratio. `missing_home_share` gives the share of the zone's
  INE population in those districts (1 for a zone without INE population).
  The people columns keep every published row. A check stops the build if the
  rows left out reach 1 % of the residents of a level on any night.
- **Report maps and charts.** `render_floating_report.py` writes the data and
  a short description of every chart into `index.html`; a script embedded in
  the same file draws the maps on a canvas and the charts (lines, scatter,
  heatmaps, donuts) as SVG. The maps are the static GAU map, the
  night-by-night and hour-by-hour animations with blended colours and speed
  buttons, the province maps of the two flow directions and the emptying map.
  Tabs and selects of the page switch maps and charts alike. Kepler.gl and
  Plotly are no longer used.
- **Zone analysis.** The report precomputes, for every GAU-level zone, the
  features listed in `FEATURES` over the whole window, its percentile among
  the zones of 1,000 residents or more, its neighbours (zones within 300 m),
  its districts, seasons, hourly profile and top flows. A zone is labelled
  when a feature is in the 10 % highest or lowest of Spain. The page only
  looks values up: a zone is chosen on a map, in a list or by name.
- **Missing days.** `floating_population.py` takes `--allow-missing-days` and
  leaves out nights not loaded in Silver (MITMA did not publish 26 October
  2023, for example).
- The nightly steps run one month at a time, and patterns one level at a time,
  so a full year fits in the 4 GB DuckDB limit.

## Alternatives considered

- **Seasons in the report from the nightly rows.** No Gold change, but the
  averaging rules would live twice (Gold and report), and the polygon query
  could not filter by season.
- **Astronomical seasons.** They cut months in two. Meteorological seasons are
  whole months and the usual choice in statistics.
- **GAU-to-GAU flows.** A finer map, but a much larger table. Provinces keep
  the grain of the existing origins and answer "from where" at a readable scale.
- **Impute the missing at-home rows from INE, or keep them as zero.**
  Imputing invents people; zero shows false emptying on every night.
- **Null ratio above a share of missing population (1 %).** Tried first: it
  blanked whole provinces (El Palau d'Anglesola is 1.2 % of Lleida) although
  one village barely moves a province's ratio.
- **Kepler.gl for the static maps.** Each period and night type would be a
  separate HTML file (18 or more), loaded from a CDN in an iframe. Kepler.gl
  cannot blend colours between frames, and the page cannot set its playback
  speed. The night-by-night map did not render inside an iframe.
- **Compute the zone analysis when it is asked for** (from a polygon, at
  query time). It would cover any polygon, but needs the lakehouse running;
  the page would no longer work offline. Arbitrary polygons stay for the
  Sprint 4 query.
- **Labels from fixed thresholds** (for example weekend ratio above 1.2).
  Percentiles adapt to the window and the season mix; a fixed number would
  label most zones in summer and almost none in winter.
- **Plotly for the charts.** It works offline (plotly.js embedded, about
  4.6 MB), but its buttons and look are its own: restyling means its layout
  options, and the page had two kinds of tabs.

## Reasons for the decision

- Seasons and the two flow directions are business definitions: they belong
  in Gold, checked once and reused by the report and by polygon queries.
- Null instead of a false 0 keeps maps and tables honest. Leaving the
  districts out, instead of the zone, keeps the ratio of provinces and large
  zones without a threshold.
- One embedded script gives the same look and tabs to every map and chart,
  keeps the style in one place, works offline and needs no extra files.

## Trade-offs and consequences

- `gold_floating_patterns` and `gold_floating_flows` have about four rows per
  zone and pattern for each season of the window, instead of one.
- Visitors to a province or community come from other provinces or
  communities. A trip from Madrid to Toledo is a visit at GAU and province
  level, and not at community level if both lie in the same community.
- The canvas maps have no base map (roads, place names). Zoom, pan, tooltips
  and the city selector make up for part of it.
- The zone analysis adds about 5 MB to the page (district polygons, hourly
  profiles and flows of every zone): the 2023 report is 25 MB. Only GAU-level
  zones can be chosen.
- The charts keep tooltips, legend toggles and drag-to-zoom along x, but not
  Plotly's other tools (image export, zoom on both axes). The page script is
  about 500 lines to maintain.
- Catalogs built before this change must drop the four old BQ3 tables before
  `create_tables.py` (Gold is rebuilt from Silver).
