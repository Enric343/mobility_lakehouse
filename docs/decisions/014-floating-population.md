# 014. BQ3: floating population from MITMA overnight stays

Partly superseded by [015](015-floating-population-seasons-flows.md): levels,
seasons, two-way flows and the report maps.

Replaces the district-only `gold_overnight_presence` prototype of
[012](012-python-step-scripts.md).

## Context and problem

BQ3 asks which zones have many more (or many fewer) people sleeping in them
than residents, and on which nights. The secondary questions are where the
visitors come from, how weekdays and weekends differ, which zones empty, how
many people are in a zone by day and by night, and whether the ratio depends
on the size or income of the place. The prototype had one table, per district
only, with no ratio, no calendar labels and no origins.

Facts that shape the answer:

- MITMA counts only residents of Spain: 47.3 million people per night, every
  residence zone Spanish. Foreign tourists are missing.
- The date of an overnight row is the morning after. The share of residents
  away from home peaks on Saturday and Sunday dates (Friday and Saturday
  nights). It drops on Monday dates. In Holy Week 2023 it rises from the
  Thursday date (Wednesday night), which fits this reading.

## Decision

- A separate Gold step, `scripts/floating_population.py`, builds four tables
  for a window at the three levels:
  - `gold_floating_population`: one row per zone and night with residents,
    people present, residents at home, visitors, residents away, the net and
    `presence_ratio = people_present / residents`.
  - `gold_floating_patterns`: averages per calendar type and per day of the
    week, with the median and the highest nightly ratio and its date.
  - `gold_floating_origins`: visitors per night by residence province and
    `origin_scope` (`same_province`, `same_community`, `other_community`).
  - `gold_daytime_presence`: people at the end of each hour, per calendar type.
- Residents are the MITMA residents of the zone that night, not the INE
  population, so both sides of the ratio come from the same panel.
- A visitor lives in another zone of the same level. Night types use the
  zone's regional holidays and the date of the morning after, so weekend
  nights are Friday and Saturday nights.
- Daytime presence = the night's people + domestic arrivals − departures since
  00:00, counted in the hour the trip starts. Trips inside the zone cancel.
- The calendar macros and the `zone_levels` table move to `common.gold_rules()`,
  shared by `silver_to_gold.py` and the new step.
- The report is a separate step, `scripts/render_floating_report.py`: Plotly
  charts (offline) and Kepler.gl maps (time playback, arcs, polygons).

## Alternatives considered

- **INE population as the denominator.** Independent source, but MITMA expands
  phone counts to its own population, so the ratio would mix two panels. INE
  stays as a check and as the size and income of the place.
- **Keep the step inside `silver_to_gold.py`.** Fewer files, but BQ1 and BQ3
  would rebuild together and the step would grow past easy reading.
- **Streamlit dashboard.** It needs a running server; static HTML can be
  opened or uploaded to S3 as a file.

## Reasons for the decision

- Precomputed per-zone tables let a polygon query sum districts and answer
  BQ3 quickly, as the final exam asks.
- The identities `residents = home + away` and `present = home + visitors`
  make the totals checkable at every level.

## Trade-offs and consequences

- International tourism is invisible: islands and the Costa del Sol are
  underestimated.
- The daytime estimate drifts in small zones because trip and overnight counts
  are expanded separately. The national total is kept at every hour.
- Visitors to a polygon of several districts include people moving between
  those districts.
- `gold_overnight_presence` is no longer built. Existing catalogs keep the old
  table until they are rebuilt.
