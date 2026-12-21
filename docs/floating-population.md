# BQ3 · Floating population

Who sleeps where, and how it differs from who lives there. Built by
[`floating_population.py`](../scripts/floating_population.py) and shown by
[`render_floating_report.py`](../scripts/render_floating_report.py).
[ADR 014](decisions/014-floating-population.md) · [Runbook](runbook.md)

## Questions

**Main question.** Which zones of Spain have many more (or many fewer) people
sleeping in them than residents, and on which nights?

| # | Secondary question | Gold table | Report section |
|---|---|---|---|
| 1 | Where does the population grow or shrink at night? | [`gold_floating_patterns`](tables/gold_floating_patterns.md), [`gold_floating_population`](tables/gold_floating_population.md) | Ratio map, night-by-night map, rankings, case studies |
| 2 | Where do the visitors come from? | [`gold_floating_origins`](tables/gold_floating_origins.md) | Origin arcs, origin shares, top provinces |
| 3 | How do weekdays and weekends differ? | `gold_floating_patterns` (`day_of_week` basis) | Weekday vs weekend scatter, day-of-week heatmap |
| 4 | Which zones empty? | `gold_floating_patterns` | Lowest ratios on weekend and holiday nights |
| 5 | How many people are there by day and by night? | [`gold_daytime_presence`](tables/gold_daytime_presence.md) | Hourly profiles, 12:00 map and rankings |
| 6 | Does it depend on the size or income of the place? | `gold_floating_patterns` + `silver_zone_metrics` | Medians by size and income quintile, scatter |

Whether zones with floating population are also badly served (with BQ2) is
left for later.

## Metric

`presence_ratio = people sleeping in the zone / MITMA residents of the zone`.

- Residents and people present come from the same MITMA panel (residents of
  Spain only, 47.3 million people per night).
- A night is dated by the morning after: Saturday's row is Friday night.
- A visitor lives in another zone of the same level, so a visitor to a
  municipality may come from the next municipality.
- Daytime presence = people who slept there + domestic arrivals − departures,
  hour by hour.

## Results · 1 January – 30 April 2023 (120 nights)

Report: `data/reports/2023-01-01_2023-04-30/floating_population/index.html`.

- **National.** On an average night 6.3 % of residents sleep outside their
  municipality. The peak was Holy Week: 17.5 % on 8 April (Friday night). The
  next highest are 7 and 9 April and New Year's night.
- **Receivers.** Ski resorts lead every weekend ranking. On weekend nights
  Biescas (Formigal, Panticosa) has 2.45 people per resident, Naut Aran
  (Baqueira) 2.14 and Alp (La Molina) 2.08. Noja (Cantabria) reaches 4.26 on
  holiday nights. Benidorm is at 1.12 on weekdays and 1.42 on holidays.
- **Origins.** Coastal and second-home destinations depend on one city:
  94 % of Noja's weekend visitors come from another community (57 % from
  Bizkaia), and 93 % of Escalona's (Toledo) come from outside Castilla-La
  Mancha. Alp's come from Barcelona (81 %). Naut Aran mixes Barcelona (35 %)
  and Madrid (20 %).
- **Weekends.** Rural municipalities gain people on Friday and Saturday
  nights. Most points of the weekday-vs-weekend scatter lie above the diagonal.
- **Emptying.** Holiday nights empty the large cities: Madrid 0.85,
  Barcelona 0.89, Valencia 0.88 and Sevilla 0.94 on average. Holy Week emptied
  Valencia to 0.79 on 9 April. Well-off suburbs (Tres Cantos, Boadilla,
  Pozuelo, about 0.90) and university cities (Santiago 0.93) empty at weekends.
- **Events.** Fallas raised Valencia to 1.12 on 19 March (96,000 more people
  than residents). Sevilla's Holy Week does not show as a gain (0.90 on
  9 April): residents leave and foreign visitors are not counted.
- **Day and night.** On weekdays the business districts of Madrid fill by
  day: Chamartín 1.45 and Salamanca 1.47 times their night population at the
  peak. Parla falls to 0.76 at 12:00.
- **Size and income.** The median weekend ratio is 1.07 for municipalities of
  1,000–5,000 residents and 0.96 above 100,000. It is 1.04–1.05 in the three
  lower income quintiles and 1.00 in the highest one.

## Limits

- Foreign tourists are not in MITMA's overnight data: islands and the
  Mediterranean coast are underestimated.
- Some zones have a fixed bias on every night type: Hoyo de Manzanares stays
  near 0.56, and four small groups publish residents but nobody sleeping
  there. Compare night types, not only the level.
- Daytime presence drifts, mostly at weekend dawn in nightlife districts.
  Departures from Madrid Centro at 3–7 h include people who were not counted
  as sleeping there.

[Table catalog](tables/README.md) · [Code map](code-map.md) · [Sprint 3 analysis (BQ1, BQ2)](sprint3.md)
