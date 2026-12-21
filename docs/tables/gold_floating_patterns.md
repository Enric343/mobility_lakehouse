# `gold_floating_patterns`

Average floating population of each zone per night type (BQ3).

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by (`zone_level`, `zone_id`, `pattern_basis`, `pattern`). |
| Inputs | The nightly rows of [`gold_floating_population`](gold_floating_population.md) and the zone calendar. |
| Transformation | • Label every night of the window as a calendar type (`calendar`) and as a weekday or `holiday` (`day_of_week`).<br>• Average people over all nights of the pattern; a night without a row counts as zero.<br>• `presence_ratio` divides the averages; the median and maximum use the nightly ratios.<br>[Floating population step](../../scripts/floating_population.py) (`floating_patterns`) |
| Storage | Unpartitioned Parquet in DuckLake. |
| Validation | Each basis covers every night of every zone and keeps the people present. [Gold checks](../../scripts/floating_population.py) |
| Used by | The presence ratio map, rankings, weekday versus weekend scatter, day-of-week heatmap and size and income tables of the BQ3 report. |

## Columns

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive reporting window |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios`, `GAU` |
| `zone_id` | VARCHAR | Zone of that level |
| `pattern_basis` | ENUM `pattern_basis` | `calendar` or `day_of_week` |
| `pattern` | VARCHAR | A `day_type` value, or a `day_of_week` value or `holiday` |
| `nights` | BIGINT | Nights of the pattern in the window |
| `avg_residents`, `avg_people_present`, `avg_visitors`, `avg_residents_away` | DOUBLE | Means per night |
| `presence_ratio` | DOUBLE | `avg_people_present / avg_residents` |
| `median_presence_ratio`, `max_presence_ratio` | DOUBLE | Median and highest nightly ratio |
| `peak_date` | DATE | Night of the highest ratio |

## Inspect the data

```sql
SELECT zone_id, avg_residents, avg_people_present, presence_ratio, peak_date
FROM lake.main.gold_floating_patterns
WHERE period_start = DATE '2023-03-06' AND period_end = DATE '2023-03-12'
  AND zone_level = 'municipios' AND pattern_basis = 'calendar' AND pattern = 'weekend'
  AND avg_residents >= 1000
ORDER BY presence_ratio DESC
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py) · [ADR 014](../decisions/014-floating-population.md)
