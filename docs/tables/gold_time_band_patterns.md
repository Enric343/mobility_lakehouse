# `gold_time_band_patterns`

Typical OD matrices for each time band of the day, by calendar day type, day of the week or fitted cluster.

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by (`zone_level`, `pattern_basis`, `day_type`, `time_band`, `origin_zone_id`, `destination_zone_id`). |
| Inputs | Same daily OD rows and pattern labels as [`gold_typical_day_patterns`](gold_typical_day_patterns.md). |
| Transformation | • Sum each day's OD trips over the hours of the band ([ADR 010](../decisions/010-typical-day-definition.md)).<br>• Count a day of the pattern without a published flow as zero trips.<br>• Take the mean, median and quartiles over all `pattern_days`.<br>[Typical-day SQL](../../scripts/silver_to_gold.py) · [Bands](../../scripts/silver_to_gold.py) |
| Storage | Parquet partitioned by window, `zone_level` and `pattern_basis`. |
| Validation | `avg_trips × pattern_days` matches the domestic Silver trips per level and basis. Quartiles are ordered and `observed_days` is between 1 and `pattern_days`. [Gold validation](../../scripts/silver_to_gold.py) |
| Used by | Spatial BQ1 questions at a fixed period of the day, such as the OD matrix of the morning peak. |

## Columns

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive reporting window |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios`, `GAU` |
| `pattern_basis` | ENUM `pattern_basis` | `calendar`, `day_of_week` or `cluster`; pick one per comparison |
| `day_type` | VARCHAR | Pattern within the basis, as in `gold_typical_day_patterns` |
| `time_band` | ENUM `time_band` | `night` 21–06, `morning_peak` 07–09, `interpeak` 10–12, `midday_peak` 13–15, `evening_peak` 16–20 |
| `origin_zone_id`, `destination_zone_id` | VARCHAR | Gold zone keys at `zone_level` |
| `avg_trips` | DOUBLE | Mean daily OD trips in the band over all days of the pattern, zero days included |
| `median_trips` | DOUBLE | Median of the same daily values |
| `p25_trips`, `p75_trips` | DOUBLE | First and third quartiles (linear interpolation) |
| `observed_days` | BIGINT | Days with a published flow in the band |
| `pattern_days` | BIGINT | Days of the pattern in the window, for this origin |

## Inspect the data

```sql
SELECT destination_zone_id, median_trips, p25_trips, p75_trips, observed_days, pattern_days
FROM lake.main.gold_time_band_patterns
WHERE period_start = DATE '2023-03-06' AND period_end = DATE '2023-03-12'
  AND zone_level = 'municipios' AND pattern_basis = 'calendar' AND day_type = 'weekday'
  AND time_band = 'morning_peak' AND origin_zone_id = '28079'
ORDER BY median_trips DESC
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
