# `gold_gravity_zone_ranking`

Gravity comparison and publication coverage by origin zone, at each level.

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by (`zone_level`, `origin_zone_id`). |
| Inputs | [`gold_infrastructure_gaps`](gold_infrastructure_gaps.md) |
| Transformation | • Per origin, take the median of the published pairs' `actual_to_estimated_ratio` → `service_ratio` (a ratio of sums would follow the few largest flows).<br>• Keep the observed and estimated daily trips summed over the same pairs.<br>• Compute `pair_coverage` as observed ÷ eligible destinations.<br>• Rank the origins of each level by ascending `service_ratio` → `gap_rank`.<br>[Gravity step](../../scripts/gravity_model.py) (`gaps_and_ranking`) |
| Storage | Unpartitioned Parquet in DuckLake. |
| Validation | Checks unique origins and ranks per level and reconciles pair counts and comparable volumes. [Gold validation](../../scripts/gravity_model.py) |
| Used by | The BQ2 map, coverage plot and rankings. |

## Columns

One row per origin zone and level. A `service_ratio` below 1 means the origin's typical published pair falls short of a well-connected pair with the same masses and distance.

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive reporting window |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios` or `GAU` |
| `origin_zone_id` | VARCHAR | Origin zone |
| `origin_population` | DOUBLE | Origin population |
| `eligible_pairs` | BIGINT | Eligible destinations |
| `observed_pairs` | BIGINT | Eligible destinations with a published flow |
| `pair_coverage` | DOUBLE | `observed_pairs / eligible_pairs` |
| `actual_daily_trips` | DOUBLE | Mean daily trips over observed pairs |
| `estimated_daily_trips` | DOUBLE | Well-connected estimate over the same pairs |
| `service_ratio` | DOUBLE | Median pair ratio over the published pairs |
| `gap_rank` | BIGINT | Ascending rank by `service_ratio` within the level |

## Inspect the data

```sql
SELECT gap_rank, origin_zone_id, service_ratio, pair_coverage
FROM lake.main.gold_gravity_zone_ranking
WHERE period_start = DATE '2023-03-06' AND period_end = DATE '2023-03-12'
  AND zone_level = 'municipios' AND gap_rank IS NOT NULL
ORDER BY gap_rank
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
