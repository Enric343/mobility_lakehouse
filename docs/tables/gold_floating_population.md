# `gold_floating_population`

People sleeping in each Spanish zone versus its residents, per night (BQ3).

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by (`zone_level`, `zone_id`, `date`). Zones with nobody living or sleeping there that night have no row. |
| Inputs | [`silver_fact_overnight`](silver_fact_overnight.md), [`silver_dim_zone`](silver_dim_zone.md), [`silver_holidays`](silver_holidays.md). |
| Transformation | • Group the residence and overnight districts to the level.<br>• Count each row once for the residence zone (residents) and once for the overnight zone (people present).<br>• Residents at home: residence zone = overnight zone; visitors and residents away are the rest.<br>• Label the night with the zone's calendar type and its season.<br>• MITMA leaves out the residents-at-home row of some small districts on some nights. `presence_ratio` divides people present by residents without the rows that touch those districts; `missing_home_share` is their share of the zone's INE population.<br>[Floating population step](../../scripts/floating_population.py) (`nightly_presence`) |
| Storage | Partitioned by `period_start`, `period_end`, `zone_level`. |
| Validation | Every level keeps the Silver residents and the people sleeping in Spain per night; one row per zone and night; `home + away = residents`, `home + visitors = present`; the rows left out of the ratio stay under 1 % of each level's residents; `ENUM` domains. [Gold checks](../../scripts/floating_population.py) |
| Used by | [`gold_floating_patterns`](gold_floating_patterns.md), the national timeline, the case studies, the night-by-night map and the zone analysis of the BQ3 report. |

## Columns

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive reporting window |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios`, `GAU`, `provincias`, `comunidades` |
| `zone_id` | VARCHAR | Zone of that level |
| `date` | DATE | Night, dated by the morning after (Saturday = Friday night) |
| `day_type` | ENUM `day_type` | `weekday`, `weekend` or `holiday` of the date, with the zone's regional holidays |
| `day_of_week` | ENUM `day_of_week` | Weekday of the date |
| `season`, `season_year` | ENUM `season`, VARCHAR | Meteorological season of the date and its year (`2022/2023` for a winter) |
| `residents` | DOUBLE | MITMA residents of the zone, wherever they slept |
| `people_present` | DOUBLE | People who slept in the zone |
| `residents_home` | DOUBLE | Residents who slept in their own zone |
| `visitors` | DOUBLE | People present who live in another zone |
| `residents_away` | DOUBLE | Residents who slept in another zone or abroad |
| `net_floating_people` | DOUBLE | `people_present − residents` |
| `missing_home_share` | DOUBLE | Share of the zone's INE population without a published residents-at-home row (0–1) |
| `presence_ratio` | DOUBLE | `people_present / residents` without the rows that touch a district missing its at-home row; null if no resident is left |

## Inspect the data

```sql
SELECT date, day_type, residents, people_present, presence_ratio
FROM lake.main.gold_floating_population
WHERE period_start = DATE '2023-01-01' AND period_end = DATE '2023-12-31'
  AND zone_level = 'municipios' AND zone_id = '25025_AM' AND season = 'winter'
ORDER BY date;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py) · [ADR 014](../decisions/014-floating-population.md) · [ADR 015](../decisions/015-floating-population-seasons-flows.md)
