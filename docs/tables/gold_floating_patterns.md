# `gold_floating_patterns`

Average floating population of each zone per period and night type (BQ3).

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by (`zone_level`, `zone_id`, `season`, `season_year`, `pattern_basis`, `pattern`). |
| Inputs | The nightly rows of [`gold_floating_population`](gold_floating_population.md) and the zone calendar. |
| Transformation | • Put every night of the window in four periods: its season of that year, its season over all years, its calendar year and the whole window.<br>• Label it as a calendar type (`calendar`) and as a weekday or `holiday` (`day_of_week`).<br>• Average people over all nights of the period and pattern; a night without a row counts as zero.<br>• `presence_ratio` divides the people present by the residents as the nightly ratio does (without districts missing their at-home row); the median and maximum use the nightly ratios.<br>[Floating population step](../../scripts/floating_population.py) (`floating_patterns`) |
| Storage | Unpartitioned Parquet in DuckLake. |
| Validation | Each period and basis covers every night of every zone and keeps the people present. [Gold checks](../../scripts/floating_population.py) |
| Used by | The GAU ratio map, weekday versus weekend scatter, day-of-week heatmap, emptying map and tables, size and income charts, and zone analysis of the BQ3 report. |

## Periods

| `season` | `season_year` | Nights |
|---|---|---|
| `winter`, `spring`, `summer`, `autumn` | `2023`, or `2022/2023` for a winter | That season of one year (winter is December to February) |
| `winter`, `spring`, `summer`, `autumn` | `all` | That season in every year of the window |
| `year` | `2023` | One calendar year |
| `year` | `all` | The whole window |

A window that covers part of a season or year gives a partial period: check `nights`.

## Columns

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive reporting window |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios`, `GAU`, `provincias`, `comunidades` |
| `zone_id` | VARCHAR | Zone of that level |
| `season` | ENUM `season` | `winter`, `spring`, `summer`, `autumn` or `year` |
| `season_year` | VARCHAR | Year of the period, or `all` |
| `pattern_basis` | ENUM `pattern_basis` | `calendar` or `day_of_week` |
| `pattern` | VARCHAR | A `day_type` value, or a `day_of_week` value or `holiday` |
| `nights` | BIGINT | Nights of the pattern in the period |
| `ratio_nights` | BIGINT | Nights with a `presence_ratio` |
| `avg_residents`, `avg_people_present`, `avg_visitors`, `avg_residents_away` | DOUBLE | Means per night |
| `presence_ratio` | DOUBLE | People present / residents, as the nightly ratio; null if no night has one |
| `median_presence_ratio`, `max_presence_ratio` | DOUBLE | Median and highest nightly ratio |
| `peak_date` | DATE | Night of the highest ratio |

## Inspect the data

```sql
SELECT zone_id, avg_residents, avg_people_present, presence_ratio, peak_date
FROM lake.main.gold_floating_patterns
WHERE period_start = DATE '2023-01-01' AND period_end = DATE '2023-12-31'
  AND zone_level = 'GAU' AND season = 'summer' AND season_year = '2023'
  AND pattern_basis = 'calendar' AND pattern = 'weekend' AND avg_residents >= 1000
ORDER BY presence_ratio DESC
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py) · [ADR 014](../decisions/014-floating-population.md) · [ADR 015](../decisions/015-floating-population-seasons-flows.md)
