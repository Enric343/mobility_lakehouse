# `silver_dim_gau`

MITMA GAU (large urban areas and groups of rural municipalities) with their official geometry.

| Property | Detail |
|---|---|
| Grain and key | One row per `gau_id`. |
| Inputs | [`bronze_mitma_zone_names`](bronze_mitma_zone_names.md), [`bronze_mitma_zone_geometries`](bronze_mitma_zone_geometries.md) |
| Transformation | Pair each GAU's polygon and centroid and attach its name. [Dimension SQL](../../scripts/bronze_to_silver.py) |
| Storage | Unpartitioned Parquet. Geometry coordinates are EPSG:3042. |
| Validation | Checks unique keys, geometry coverage and that each GAU has at least one district. [Silver reference checks](../../scripts/bronze_to_silver.py) |
| Used by | Gold results at `GAU` level, through [`silver_dim_zone`](silver_dim_zone.md). |

## Columns

2,204 rows: 2,086 GAU, 117 foreign zones and `externo`.

| Column | Type | Description |
|---|---|---|
| `gau_id` | VARCHAR | MITMA GAU code (PK) |
| `gau_name` | VARCHAR | Name; for foreign zones, the code itself |
| `is_foreign` | BOOLEAN | `true` for `FR*`, `PT*`, `externo` |
| `geom` | GEOMETRY | Official MITMA polygon, EPSG:3042 |
| `centroid` | GEOMETRY | Official MITMA centroid, EPSG:3042 |

## Inspect the data

```sql
SELECT g.gau_name, count(*) AS districts
FROM lake.main.silver_dim_zone z JOIN lake.main.silver_dim_gau g USING (gau_id)
GROUP BY g.gau_name
ORDER BY districts DESC
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
