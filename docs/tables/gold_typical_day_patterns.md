# `gold_typical_day_patterns`

Typical hourly OD matrices by calendar day type, day of the week or fitted cluster.

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by (`zone_level`, `pattern_basis`, `day_type`, `hour_of_day`, `origin_zone_id`, `destination_zone_id`). |
| Inputs | [`silver_fact_trips`](silver_fact_trips.md), [`silver_holidays`](silver_holidays.md) and [`gold_day_assignments`](gold_day_assignments.md) labels from the same run. |
| Transformation | • Group origin and destination districts into the zone level (`zone_levels`), leaving out trips with a foreign end ([ADR 009](../decisions/009-gold-spain-only.md)).<br>• Sum activities into each daily OD-hour total.<br>• Label each day by calendar type, day-of-week pattern (holidays apart) and cluster ([ADR 010](../decisions/010-typical-day-definition.md)).<br>• Count a day of the pattern without a published flow as zero trips.<br>• Take the mean, median and quartiles over all `pattern_days` ([ADR 006](../decisions/006-medians-for-skewed-measures.md)).<br>• Use one `pattern_basis` per comparison.<br>[Typical-day SQL](../../scripts/silver_to_gold.py) |
| Storage | Parquet partitioned by window, `zone_level` and `pattern_basis`. |
| Validation | `avg_hourly_trips × pattern_days` matches the domestic Silver trips per level and basis. Quartiles are ordered and `observed_days` is between 1 and `pattern_days`. [Gold validation](../../scripts/silver_to_gold.py) |
| Used by | BQ1 OD comparisons and downstream queries. For a fixed period of the day use [`gold_time_band_patterns`](gold_time_band_patterns.md). |

## Columns

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive reporting window |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios`, `GAU` |
| `pattern_basis` | ENUM `pattern_basis` | `calendar`, `day_of_week` or `cluster`; pick one per comparison |
| `day_type` | VARCHAR | Pattern within the basis: `weekday` / `weekend` / `holiday`; `monday` … `sunday` / `holiday`; or `cluster_1` / `cluster_2` |
| `hour_of_day` | BIGINT | 0–23 |
| `origin_zone_id`, `destination_zone_id` | VARCHAR | Silver zone keys |
| `avg_hourly_trips` | DOUBLE | Mean daily OD-hour trips over all days of the pattern, zero days included |
| `median_hourly_trips` | DOUBLE | Median of the same daily values; use it for the typical day |
| `p25_hourly_trips`, `p75_hourly_trips` | DOUBLE | First and third quartiles (linear interpolation) |
| `observed_days` | BIGINT | Days with a published flow |
| `pattern_days` | BIGINT | Days of the pattern in the window, for this origin (the denominator) |

A median of 0 with a positive mean means the flow appears on fewer than half of
the days: it is not a typical daily flow.

## Inspect the data

```sql
SELECT day_type, hour_of_day, destination_zone_id, median_hourly_trips, p25_hourly_trips, p75_hourly_trips,
       avg_hourly_trips, observed_days, pattern_days
FROM lake.main.gold_typical_day_patterns
WHERE period_start = DATE '2023-03-06' AND period_end = DATE '2023-03-12'
  AND zone_level = 'municipios' AND pattern_basis = 'calendar'
  AND origin_zone_id = '28079'
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
