# `reference_load`

Completion record of the 2023 reference tables, one row per layer.

| Property | Detail |
|---|---|
| Grain and key | One row per (`layer`, `reference_year`). |
| Inputs | The validated MITMA, INE and BOE reference tables of the layer. |
| Transformation | Records the layer, the year and the load time in the same transaction as the reference tables. [Bronze loader](../../scripts/load_bronze.py) · [Silver loader](../../scripts/bronze_to_silver.py) |
| Storage | Unpartitioned Parquet in DuckLake. |
| Validation | Written after the reference checks of the layer pass. |
| Used by | Reruns skip the reference tables already loaded; Silver requires the Bronze row. |

## Columns

| Column | Type | Description |
|---|---|---|
| `layer` | VARCHAR | `bronze` or `silver` |
| `reference_year` | INTEGER | Loaded reference year (2023) |
| `loaded_at` | TIMESTAMPTZ | Commit time |

## Inspect the data

```sql
SELECT layer, reference_year, loaded_at
FROM lake.main.reference_load;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
