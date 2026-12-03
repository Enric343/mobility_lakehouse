# `gold_gravity_calibration`

Coefficients and evidence of the log-linear gravity model, one fit per level.

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by `zone_level`. |
| Inputs | Eligible directed pairs of the level, from Silver trips, district metrics, businesses and centroids ([ADR 013](../decisions/013-gravity-three-levels.md)). |
| Transformation | • Fit `ln T = ln k + α ln P_o + δ ln Y_o + β ln E_d − γ ln d` by least squares on the pairs with a published flow.<br>• Move `ln k` to the `calibration_quantile` of the residuals, so the model describes a well-connected pair ([ADR 011](../decisions/011-log-linear-gravity-model.md)).<br>[Gravity step](../../scripts/gravity_model.py) (`fit`) |
| Storage | Unpartitioned Parquet in DuckLake. |
| Validation | Checks one row per level, finite coefficients, a positive distance decay, R² between 0 and 1, the fitted pair count and volume, and that the share of published pairs at or above the estimate is `1 − calibration_quantile`. [Gold validation](../../scripts/gravity_model.py) |
| Used by | [`gold_infrastructure_gaps`](gold_infrastructure_gaps.md) estimates and the BQ2 report. |

## Columns

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive reporting window |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios` or `GAU` |
| `log_k` | DOUBLE | Calibrated constant `ln k` used for the estimates |
| `alpha_population` | DOUBLE | Elasticity to origin population |
| `delta_income` | DOUBLE | Elasticity to origin income per person |
| `beta_businesses` | DOUBLE | Elasticity to destination businesses |
| `gamma_distance` | DOUBLE | Distance decay (trips fall as `d^−γ`) |
| `ols_log_k` | DOUBLE | Least-squares constant before calibration |
| `calibration_quantile` | DOUBLE | Residual quantile that sets `log_k` (0.75) |
| `r_squared` | DOUBLE | Share of the variance of `ln T` explained by the fit |
| `eligible_pairs` | BIGINT | Candidate directed pairs |
| `observed_pairs` | BIGINT | Pairs with positive published trips, used in the fit |
| `observed_daily_trips` | DOUBLE | Sum of their mean daily trips |

## Inspect the data

```sql
SELECT zone_level, alpha_population, delta_income, beta_businesses, gamma_distance, log_k, r_squared, observed_pairs
FROM lake.main.gold_gravity_calibration
WHERE period_start = DATE '2023-03-06' AND period_end = DATE '2023-03-12';
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
