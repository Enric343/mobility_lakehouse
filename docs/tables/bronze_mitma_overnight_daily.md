# `bronze_mitma_overnight_daily`

Published overnight counts by residence and sleeping location.

| Property | Detail |
|---|---|
| Grain and key | One observation per (`fecha`, `zona_residencia`, `zona_pernoctacion`). Both are districts. |
| Inputs | MITMA daily `Pernoctaciones_distritos` CSV.gz. The municipal and GAU files are sums of districts and are not loaded ([ADR 005](../decisions/005-district-grain-silver.md)). |
| Transformation | • Keep the source codes and person counts as text.<br>• Add the `_source_file` / `_ingested_at` lineage.<br>[CSV staging](../../scripts/load_bronze.py) |
| Storage | Parquet partitioned by `fecha`. |
| Validation | Checks the source columns, dates, unique residence-overnight pairs and published person counts. Zone references are checked in Silver. [Daily overnight checks](../../scripts/load_bronze.py) |
| Used by | [`silver_fact_overnight`](silver_fact_overnight.md) |

## Columns

All source columns are kept as published text (`VARCHAR`).

| Column | Description |
|---|---|
| `fecha` | Day `YYYYMMDD` |
| `zona_residencia` | Residence district |
| `zona_pernoctacion` | Overnight district |
| `personas` | Number of people (decimal) |

Plus `_source_file VARCHAR` and `_ingested_at TIMESTAMPTZ` (lineage, on every Bronze table).

## Inspect the data

```sql
SELECT zona_residencia, zona_pernoctacion, personas, _source_file
FROM lake.main.bronze_mitma_overnight_daily
WHERE fecha = '20230306'
LIMIT 10;
```

[Table catalog](README.md) · [Bronze DDL](../../scripts/create_tables.py)
