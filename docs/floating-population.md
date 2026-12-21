# BQ3 · Floating population

Who sleeps where, and how it differs from who lives there. Built by
[`floating_population.py`](../scripts/floating_population.py) and shown by
[`render_floating_report.py`](../scripts/render_floating_report.py).
[ADR 014](decisions/014-floating-population.md) · [ADR 015](decisions/015-floating-population-seasons-flows.md) · [Runbook](runbook.md)

## Questions

**Main question.** Which zones of Spain have many more (or many fewer) people
sleeping in them than residents, and on which nights?

| # | Secondary question | Gold table | Report section |
|---|---|---|---|
| 1 | Where does the population grow or shrink at night? | [`gold_floating_patterns`](tables/gold_floating_patterns.md), [`gold_floating_population`](tables/gold_floating_population.md) | GAU ratio map by season and night type, night-by-night map (GAU, provinces, communities), case studies |
| 2 | Where do the visitors come from, and where do the residents go? | [`gold_floating_flows`](tables/gold_floating_flows.md) | Two province maps for a chosen GAU, scopes and pies |
| 3 | How do weekdays and weekends differ? | `gold_floating_patterns` (`day_of_week` basis) | Weekday vs weekend scatter and day-of-week heatmap per season |
| 4 | Which zones empty? | `gold_floating_patterns` | Map and table of the lowest ratios on weekend, holiday or weekday nights, per season or year |
| 5 | How many people are there by day and by night? | [`gold_daytime_presence`](tables/gold_daytime_presence.md) | Hourly profiles around Madrid, Barcelona and tourist towns; hour-by-hour district map around ten cities |
| 6 | Does it depend on the size or income of the place? | `gold_floating_patterns` + `silver_zone_metrics` | Medians by income and size deciles, size × income quintiles, rank correlations |
| 7 | How does one zone behave, and what kind of zone is it? | All four BQ3 tables | One GAU-level zone against Spain, its neighbours and its districts ([below](#characteristics-of-a-zone)) |

Whether zones with floating population are also badly served (with BQ2) is
left for later.

## Metric

`presence_ratio = people sleeping in the zone / MITMA residents of the zone`.

- Residents and people present come from the same MITMA panel (residents of
  Spain only, 47.3 million people per night).
- A night is dated by the morning after: Saturday's row is Friday night.
- Seasons are meteorological and follow that date: winter is December to
  February (`2022/2023`), spring March to May, summer June to August, autumn
  September to November.
- A visitor lives in another zone of the same level, so a visitor to a
  municipality may come from the next municipality, and a visitor to a
  community comes from another community.
- MITMA leaves out the residents-at-home row of some small districts on some
  nights. Those districts are left out of the ratio, so they show no data
  instead of a false 0 (Olombrada, Jadraque, Checa).
- Daytime presence = people who slept there + domestic arrivals − departures,
  hour by hour.

[ADR 015](decisions/015-floating-population-seasons-flows.md) records the
seasons, the five levels, the two-way flows, the in-page report and the zone analysis.

## Characteristics of a zone

The national view shows which features set a zone apart. Section 7 of the
report measures them for every GAU-level zone (a GAU, or a municipality
outside one) over the whole window, and compares each with the 2,033 zones of
1,000 residents or more. A zone gets a label when it is among the 10 % highest
or lowest of Spain. Thresholds for 2023:

| Feature | 10 % lowest below | Median | 10 % highest above | Label |
|---|---|---|---|---|
| Ratio on weekday nights | 0.98 | 1.02 | 1.11 | Receives / loses people every night |
| Weekend ratio / weekday ratio | 0.99 | 1.04 | 1.16 | Weekend destination / empties at weekends |
| Holiday ratio / weekday ratio | 0.98 | 1.05 | 1.22 | Holiday destination / empties on holidays |
| Busiest / quietest season | 1.02 | 1.06 | 1.31 | Seasonal, with its busiest season |
| Weekend ratio minus its neighbours' | −0.11 | +0.03 | +0.17 | Busier / quieter than its neighbours |
| Highest minus lowest district, weekends | 0.02 | 0.10 | 0.38 | Very different districts inside |
| Most people by day / at night, weekdays | 1.00 | 1.02 | 1.08 | Fills up by day |
| Fewest people by day / at night, weekdays | 0.83 | 0.95 | 1.00 | Empties by day (dormitory town) |
| Weekend visitors from another community | 10 % | 31 % | 71 % | Draws visitors from far away |
| Residents sleeping elsewhere, weekends | 6 % | 9 % | 12 % | Its residents often sleep elsewhere |

Neighbours are the zones within 300 m of its border; their ratio is weighted
by residents. Districts count when they have 500 residents or more. Summer is
the busiest season of 1,399 of the 2,033 zones, winter of 394 (mountains).

## Results · 2023 (358 nights)

Report: `data/reports/2023-01-01_2023-12-31/floating_population/index.html`.
MITMA did not publish 26, 27, 30 and 31 October and 1–3 November; those
nights are left out.

- **National.** On an average night 7.0 % of residents sleep outside their
  GAU (8.2 % outside their municipality). August holds the six busiest
  nights: 19.4 % on 13 August (Saturday night), 18.4 % on 20 August. Holy
  Week (16.2 % on 8 April) is the peak outside summer. The quietest is
  3.1 % on 17 January.
- **Receivers.** Over the year, Noja (Cantabria) has 3.27 people per
  resident on weekend nights, then Biescas (Formigal), Arnuero, El Casar de
  Escalona and Valle de Valdebezana (2.2). In summer Noja reaches 6.79 on
  weekends and 8.19 on holidays, Arnuero 3.83 and Oropesa del Mar 3.66. In
  winter the ski resorts lead: Biescas 2.45, Naut Aran (Baqueira) 2.38, Alp
  2.24 and Llívia 2.19. Benidorm is above 1 on every night type (1.22
  weekdays, 1.38 holidays; 1.58 on summer holidays).
- **Emptying.** The large cities empty on holidays and in summer: Madrid
  0.86 on holiday nights over the year and 0.71 on summer holidays, Barcelona
  0.90 and 0.82, Sevilla 0.92 and 0.73. Their lowest night is 13 August:
  Madrid 0.68, València 0.75, Barcelona 0.78. Over 20,000 residents, well-off
  suburbs of Madrid empty most at weekends (Tres Cantos and Pozuelo 0.88,
  Boadilla 0.89).
- **Day and night.** On weekdays Madrid Chamartín and Salamanca hold 1.47 and
  1.46 times their night population at the peak, Barcelona Eixample 1.30.
  Parla falls to 0.77.
- **Size and income.** Larger and richer places empty more. The rank
  correlation between income and the ratio is −0.10 on weekdays, −0.18 at
  weekends and −0.21 on holidays. Within the largest fifth of municipalities
  it reaches −0.43 to −0.53; within the three smallest fifths it is near 0.
  Income matters where people can afford to leave a city, not in small
  places.
- **Zones.** Madrid is among the 1 % lowest of Spain on weekend and holiday
  nights and draws 90 % of its weekend visitors from other communities. Naut
  Aran is among the 1 % highest on every night type, busiest in winter.

## Limits

- Foreign tourists are not in MITMA's overnight data: islands and the
  Mediterranean coast are underestimated.
- MITMA's placement of nights changes over time in some zones. Hoyo de
  Manzanares sits at 0.43–0.45 from January to March and near 0.9 from April,
  with the same residents. Compare night types and seasons, not only the
  level of one zone.
- Daytime presence drifts, mostly at weekend dawn in nightlife districts.
  Departures from Madrid Centro at 3–7 h include people who were not counted
  as sleeping there.
- The zone analysis covers GAU-level zones. Any other polygon (the exam's
  query polygon) needs a query on the district tables; it is not in the page.

[Table catalog](tables/README.md) · [Code map](code-map.md) · [Sprint 3 analysis (BQ1, BQ2)](sprint3.md)
