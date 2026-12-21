# `gold_floating_origins`

Where the visitors of each zone live, per night type (BQ3).

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by (`zone_level`, `zone_id`, `day_type`, `residence_province_code`). |
| Inputs | [`silver_fact_overnight`](silver_fact_overnight.md), [`silver_dim_zone`](silver_dim_zone.md), [`silver_holidays`](silver_holidays.md). |
| Transformation | • Keep people sleeping in a zone other than their residence zone at that level.<br>• Sum them by the province of the residence district.<br>• Average over all nights of the `day_type` (a night without visitors counts as zero).<br>[Floating population step](../../scripts/floating_population.py) (`visitor_origins`) |
| Storage | Unpartitioned Parquet in DuckLake. |
| Validation | The origins of a zone add up to its `avg_visitors` in [`gold_floating_patterns`](gold_floating_patterns.md) and their shares to 1. [Gold checks](../../scripts/floating_population.py) |
| Used by | The origin arcs map, the origin chart and the top origin provinces of the BQ3 report. |

## Columns

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive reporting window |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios`, `GAU` |
| `zone_id` | VARCHAR | Zone where the visitors slept |
| `day_type` | ENUM `day_type` | Night type, with the zone's regional holidays |
| `residence_province_code` | VARCHAR | Province where the visitors live |
| `origin_scope` | ENUM `origin_scope` | `same_province`, `same_community` or `other_community` |
| `avg_visitors` | DOUBLE | Visitors from that province per night |
| `visitor_share` | DOUBLE | Share of the zone's visitors of that night type |

## Inspect the data

```sql
SELECT residence_province_code, origin_scope, avg_visitors, visitor_share
FROM lake.main.gold_floating_origins
WHERE period_start = DATE '2023-03-06' AND period_end = DATE '2023-03-12'
  AND zone_level = 'municipios' AND zone_id = '25025_AM' AND day_type = 'weekend'
ORDER BY avg_visitors DESC;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py) · [ADR 014](../decisions/014-floating-population.md)
