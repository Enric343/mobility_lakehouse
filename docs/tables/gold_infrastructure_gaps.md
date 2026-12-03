# `gold_infrastructure_gaps`

Observed and estimated mean daily trips for eligible directed pairs of zones, at each level.

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by (`zone_level`, `origin_zone_id`, `destination_zone_id`). One set of pairs per level. |
| Inputs | [`silver_fact_trips`](silver_fact_trips.md), [`silver_zone_metrics`](silver_zone_metrics.md), [`silver_dim_zone`](silver_dim_zone.md), [`silver_dim_municipality`](silver_dim_municipality.md), [`silver_dim_gau`](silver_dim_gau.md), [`gold_gravity_calibration`](gold_gravity_calibration.md) |
| Transformation | • Group district trips, population and income into the level's zones through `silver_dim_zone`.<br>• Businesses: DIRCE per municipality; a GAU sums its municipalities; a district gets its municipality's count × its population share ([ADR 013](../decisions/013-gravity-three-levels.md)).<br>• Build eligible pairs with positive origin population and income, destination businesses and centroid distance.<br>• Average each pair's trips over every day of the window → `actual_daily_trips`.<br>• Estimate a well-connected pair with the fitted log-linear model ([ADR 011](../decisions/011-log-linear-gravity-model.md)).<br>• Leave `actual_daily_trips` and the ratio null where no flow is published.<br>[Gravity step](../../scripts/gravity_model.py) (`zone_masses`, `candidate_pairs`, `gaps_and_ranking`) |
| Storage | Parquet partitioned by (`period_start`, `period_end`, `zone_level`). |
| Validation | Checks unique directed pairs, positive masses and distances, that each estimate follows the fitted coefficients, and unpublished-flow handling. [Gold validation](../../scripts/gravity_model.py) |
| Used by | [`gold_gravity_zone_ranking`](gold_gravity_zone_ranking.md) and the BQ2 report, including the Cantabrian test case. |

## Columns

Directed pairs of zones of one level. Eligible pairs with no published flow keep `actual_daily_trips` and the ratio null.

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive window for trips and calibration |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios` or `GAU` |
| `origin_zone_id`, `destination_zone_id` | VARCHAR | Directed domestic pair |
| `origin_population` | DOUBLE | Sum of `silver_zone_metrics.population` over the origin's districts |
| `origin_income_per_person` | DOUBLE | Population-weighted mean of the districts' `mean_income_per_person` |
| `destination_businesses` | DOUBLE | Businesses at the destination (estimated for districts, see above) |
| `distance_km` | DOUBLE | Great-circle distance between centroids |
| `actual_daily_trips` | DOUBLE | Published trips of the pair divided by the days of the window |
| `estimated_daily_trips` | DOUBLE | `exp(log_k + α ln P + δ ln Y + β ln E − γ ln d)` with the coefficients of `gold_gravity_calibration` for the same level |
| `actual_to_estimated_ratio` | DOUBLE | Actual / estimated; below 1 is less than a well-connected pair |

## Inspect the data

```sql
SELECT destination_zone_id, distance_km, actual_daily_trips, estimated_daily_trips, actual_to_estimated_ratio
FROM lake.main.gold_infrastructure_gaps
WHERE period_start = DATE '2023-03-06' AND period_end = DATE '2023-03-12'
  AND zone_level = 'municipios' AND origin_zone_id = '48020'
  AND actual_daily_trips IS NOT NULL
ORDER BY actual_daily_trips DESC
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
