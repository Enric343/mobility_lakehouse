# `mobility_loads`

Ledger of committed daily MITMA files, one row per layer.

| Property | Detail |
|---|---|
| Grain and key | One row per (`layer`, `dataset`, `observation_date`). Only district files are loaded. |
| Inputs | A validated daily file in Bronze, or its validated Silver facts. |
| Transformation | Records the source file, the rows and the total trips or people written to the layer, and the commit time. [Bronze loader](../../scripts/load_bronze.py) · [Silver loader](../../scripts/bronze_to_silver.py) |
| Storage | Unpartitioned Parquet in DuckLake. |
| Validation | Written in the same transaction as the layer's rows, after its checks pass. The Silver total must equal the Bronze total of the same day. |
| Used by | Reruns skip recorded files; Silver reads the Bronze row count and total; the Gold steps check that every day of the window is in Silver. |

## Columns

| Column | Type | Description |
|---|---|---|
| `layer` | VARCHAR | `bronze` or `silver` |
| `dataset` | VARCHAR | `viajes` or `pernoctaciones` |
| `observation_date` | DATE | Day the file covers |
| `source_file` | VARCHAR | Source file, relative to `data/raw/` |
| `row_count` | BIGINT | Rows written to the layer |
| `total` | DOUBLE | Trips or people written to the layer |
| `loaded_at` | TIMESTAMPTZ | Commit time |

## Inspect the data

```sql
SELECT layer, source_file, row_count, total
FROM lake.main.mobility_loads
WHERE dataset = 'viajes'
  AND observation_date = DATE '2023-03-06';
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
