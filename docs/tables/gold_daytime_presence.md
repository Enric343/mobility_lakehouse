# `gold_daytime_presence`

Estimated people in each zone hour by hour, per day type (BQ3).

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by (`zone_level`, `zone_id`, `day_type`, `hour_of_day`). Every Spanish zone of the three MITMA levels has 24 hours; provinces and communities are not built. |
| Inputs | [`silver_fact_trips`](silver_fact_trips.md), the nightly `people_present` of [`gold_floating_population`](gold_floating_population.md). |
| Transformation | • Per day and hour, sum domestic trips that enter (arrivals) and leave (departures) each zone; trips inside the zone are left out.<br>• People at the end of hour h = people who slept there + arrivals − departures from 00:00 to h.<br>• Average over the days of each `day_type`.<br>[Floating population step](../../scripts/floating_population.py) (`daytime_presence`) |
| Storage | Partitioned by `period_start`, `period_end`, `zone_level`. |
| Validation | At every level, day and hour, the people in all zones equal the people who slept in Spain: domestic trips move people without creating or losing anyone. [Gold checks](../../scripts/floating_population.py) |
| Used by | The hourly profiles, the hour-by-hour district map and the zone analysis (GAU level) of the BQ3 report. |

## Columns

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive reporting window |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios`, `GAU` |
| `zone_id` | VARCHAR | Zone of that level |
| `day_type` | ENUM `day_type` | Calendar type of the day, with the zone's regional holidays |
| `hour_of_day` | BIGINT | 0–23; the trips that start in that hour |
| `days` | BIGINT | Days of the type in the window (loaded days only) |
| `avg_night_people` | DOUBLE | People who slept in the zone (the night ending that morning) |
| `avg_arrivals`, `avg_departures` | DOUBLE | Domestic trips entering and leaving in the hour |
| `avg_people_present` | DOUBLE | Estimated people in the zone at the end of the hour |

## Inspect the data

```sql
SELECT hour_of_day, avg_night_people, avg_people_present
FROM lake.main.gold_daytime_presence
WHERE period_start = DATE '2023-03-06' AND period_end = DATE '2023-03-12'
  AND zone_level = 'distritos' AND zone_id = '2807901' AND day_type = 'weekday'
ORDER BY hour_of_day;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py) · [ADR 014](../decisions/014-floating-population.md)
