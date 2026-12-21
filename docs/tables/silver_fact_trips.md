# `silver_fact_trips`

Typed and aggregated trip flows by OD-hour and activity.

| Property | Detail |
|---|---|
| Grain and key | One row per (`trip_datetime`, `origin_zone_id`, `destination_zone_id`, `origin_activity`, `destination_activity`). Zones are districts. |
| Inputs | [`bronze_mitma_od_daily`](bronze_mitma_od_daily.md) |
| Transformation | • Build `trip_datetime` from `fecha` + `periodo` (date + hour → `TIMESTAMP`).<br>• Drop the traveller-profile columns (distance, study, residence, income, age, sex).<br>• Sum `viajes` over each remaining origin × destination × activity pair.<br>[Trip transformation](../../scripts/bronze_to_silver.py) |
| Storage | Parquet partitioned by timestamp year, month and day. |
| Validation | Checks district references and the `trip_activity` domain for each day and keeps the Bronze total. [Silver checks](../../scripts/bronze_to_silver.py) |
| Used by | [`gold_typical_day_patterns`](gold_typical_day_patterns.md), [`gold_infrastructure_gaps`](gold_infrastructure_gaps.md) and [`gold_daytime_presence`](gold_daytime_presence.md) |

## Columns

Primary key is every column except `trips`; the source profile columns (distance, study, residence, income, age, sex) are dropped and their trips summed. Only the MITMA district file is loaded: municipality and GAU flows are the same trips grouped through [`silver_dim_zone`](silver_dim_zone.md).

| Column | Type | Description |
|---|---|---|
| `trip_datetime` | TIMESTAMP | Observation hour, built from Bronze `fecha` + `periodo` |
| `origin_zone_id`, `destination_zone_id` | VARCHAR | Origin and destination districts, from Bronze `origen`, `destino`. FK → `silver_dim_zone` |
| `origin_activity`, `destination_activity` | ENUM `trip_activity` | Activity at each end, from Bronze `actividad_origen`, `actividad_destino`: `casa`, `trabajo_estudio`, `frecuente`, `no_frecuente` |
| `trips` | DOUBLE | Number of trips, summed from Bronze `viajes` |

## Inspect the data

```sql
SELECT trip_datetime, origin_zone_id, destination_zone_id, trips
FROM lake.main.silver_fact_trips
WHERE trip_datetime >= TIMESTAMP '2023-03-06 00:00:00'
  AND trip_datetime <  TIMESTAMP '2023-03-07 00:00:00'
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
