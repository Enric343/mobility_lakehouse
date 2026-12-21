# `silver_fact_overnight`

Typed person counts by residence district and sleeping zone.

| Property | Detail |
|---|---|
| Grain and key | One row per (`date`, `residence_district_id`, `overnight_zone_id`). Both zones are districts. |
| Inputs | [`bronze_mitma_overnight_daily`](bronze_mitma_overnight_daily.md) |
| Transformation | • Cast `fecha` → `DATE` and `personas` → `DOUBLE`.<br>• Rename the source zone codes to English keys.<br>• Keep the source grain: one Bronze row stays one Silver row (no aggregation).<br>[Overnight transformation](../../scripts/bronze_to_silver.py) |
| Storage | Parquet partitioned by `date`. |
| Validation | Checks both zone references and reconciles the row count and total persons to the Bronze day. [Silver checks](../../scripts/bronze_to_silver.py) |
| Used by | [`gold_floating_population`](gold_floating_population.md), [`gold_floating_origins`](gold_floating_origins.md) |

## Columns

One source observation stays one Silver row (the count is preserved from Bronze). Only the MITMA district file is loaded; group both zones through [`silver_dim_zone`](silver_dim_zone.md) for other levels.

| Column | Type | Description |
|---|---|---|
| `date` | DATE | Night date (from Bronze `fecha`) |
| `residence_district_id` | VARCHAR | District where people live, from Bronze `zona_residencia`. FK → `silver_dim_zone` |
| `overnight_zone_id` | VARCHAR | District where they slept, from Bronze `zona_pernoctacion`. FK → `silver_dim_zone` |
| `people` | DOUBLE | Number of people, from Bronze `personas` |

## Inspect the data

```sql
SELECT date, residence_district_id, overnight_zone_id, people
FROM lake.main.silver_fact_overnight
WHERE date = DATE '2023-03-06'
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
