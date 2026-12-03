# `gold_day_assignments`

Daily network summaries and their calendar and cluster labels.

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by (`zone_level`, `date`). |
| Inputs | [`silver_fact_trips`](silver_fact_trips.md) |
| Transformation | • Fit two k-means clusters per level on each day's hourly profile shape.<br>• Label each day with its cluster, calendar type, day of the week, total trips and peak hour.<br>[Clustering](../../scripts/silver_to_gold.py) |
| Storage | Unpartitioned Parquet in DuckLake. |
| Validation | Each expected day receives one label, its total matches the domestic Silver trips, and each level has two clusters. [Gold validation](../../scripts/silver_to_gold.py) |
| Used by | [`gold_hourly_demand`](gold_hourly_demand.md) and the BQ1 report. |

## Columns

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive reporting window |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios`, `GAU` |
| `date` | DATE | Calendar day |
| `day_type` | ENUM `day_type` | Calendar label: `weekday` / `weekend` / `holiday` |
| `day_of_week` | ENUM `day_of_week` | `monday` … `sunday` |
| `cluster_id` | INTEGER | K-means cluster for the day's hourly shape (two per level) |
| `total_trips` | DOUBLE | Daily trips between Spanish zones |
| `peak_hour` | BIGINT | Hour with the most trips |

## Inspect the data

```sql
SELECT date, day_type, cluster_id, total_trips, peak_hour
FROM lake.main.gold_day_assignments
WHERE period_start = DATE '2023-03-06' AND period_end = DATE '2023-03-12' AND zone_level = 'municipios'
ORDER BY date;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
