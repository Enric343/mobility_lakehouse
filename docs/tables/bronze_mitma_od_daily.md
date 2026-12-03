# `bronze_mitma_od_daily`

Published daily trip flows as delivered by MITMA.

| Property | Detail |
|---|---|
| Grain and key | One published observation per date, hour, origin district, destination district, activity pair and traveller profile. |
| Inputs | MITMA daily `Viajes_distritos` CSV.gz. The municipal and GAU files are sums of districts and are not loaded ([ADR 005](../decisions/005-district-grain-silver.md)). |
| Transformation | • Read every source column as text (no casting).<br>• Add the `_source_file` / `_ingested_at` lineage.<br>• Keep source privacy markers (`NA`) visible.<br>[CSV staging](../../scripts/load_bronze.py) |
| Storage | Parquet partitioned by `fecha`. |
| Validation | Checks the source columns, dates, hours, source-grain duplicates between Spanish zones (keys with a foreign end can repeat) and nonnegative finite volumes. Zone IDs and activities are checked in Silver. [Daily trip checks](../../scripts/load_bronze.py) |
| Used by | [`silver_fact_trips`](silver_fact_trips.md) |

## Columns

All source columns are kept as published text (`VARCHAR`).

| Column | Description |
|---|---|
| `fecha` | Day `YYYYMMDD` |
| `periodo` | Hour `00`–`23` |
| `origen`, `destino` | District code; also foreign NUTS-3 (`FR*`, `PT*`) and `externo` |
| `distancia` | Distance band in km: `0.5-2`, `2-10`, `10-50`, `>50` |
| `actividad_origen`, `actividad_destino` | `casa`, `trabajo_estudio`, `frecuente`, `no_frecuente` |
| `estudio_origen_posible`, `estudio_destino_posible` | `si` / `no` |
| `residencia` | Province of residence (2 digits) |
| `renta` | Income band (thousand €): `<10`, `10-15`, `>15` |
| `edad` | `0-25`, `25-45`, `45-65`, `65-100`, `NA` |
| `sexo` | `hombre`, `mujer`, `NA` |
| `viajes` | Number of trips (expanded, decimal) |
| `viajes_km` | Total km of the row (trips × km) |

Plus `_source_file VARCHAR` and `_ingested_at TIMESTAMPTZ` (lineage, on every Bronze table).

## Inspect the data

```sql
SELECT fecha, periodo, origen, destino, viajes, _source_file
FROM lake.main.bronze_mitma_od_daily
WHERE fecha = '20230306'
LIMIT 10;
```

[Table catalog](README.md) · [Bronze DDL](../../scripts/create_tables.py)
