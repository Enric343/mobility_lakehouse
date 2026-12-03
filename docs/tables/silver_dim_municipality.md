# `silver_dim_municipality`

MITMA municipalities with their official geometry and 2023 business counts.

| Property | Detail |
|---|---|
| Grain and key | One row per `municipality_id`. |
| Inputs | [`bronze_mitma_zone_names`](bronze_mitma_zone_names.md), [`bronze_mitma_zone_geometries`](bronze_mitma_zone_geometries.md), [`bronze_ine_dirce`](bronze_ine_dirce.md), [`bronze_mitma_zone_mapping`](bronze_mitma_zone_mapping.md) |
| Transformation | • Pair each municipality's polygon and centroid and attach its name.<br>• Add DIRCE 2023 counts, summing the INE municipalities in each MITMA municipality. Los Montesinos (`03903`) stays in its own zone.<br>[Business SQL](../../scripts/bronze_to_silver.py) · [Dimension SQL](../../scripts/bronze_to_silver.py) |
| Storage | Unpartitioned Parquet. Geometry coordinates are EPSG:3042. |
| Validation | Checks unique keys, geometry coverage, that each municipality has at least one district, and that business totals match DIRCE. [Silver reference checks](../../scripts/bronze_to_silver.py) |
| Used by | [`gold_infrastructure_gaps`](gold_infrastructure_gaps.md) (centroids and `E_j`) and the report maps. |

## Columns

2,736 rows: 2,618 municipalities, 117 foreign zones and `externo`. The businesses are stored here because DIRCE is only published per municipality and can't be split into districts.

| Column | Type | Description |
|---|---|---|
| `municipality_id` | VARCHAR | MITMA municipality code (PK) |
| `municipality_name` | VARCHAR | Name; for foreign zones, the code itself |
| `is_foreign` | BOOLEAN | `true` for `FR*`, `PT*`, `externo` |
| `geom` | GEOMETRY | Official MITMA polygon, EPSG:3042 |
| `centroid` | GEOMETRY | Official MITMA centroid, EPSG:3042 |
| `businesses_total` | INTEGER | DIRCE `Total` → `E_j` |
| `businesses_industry`, `businesses_construction`, `businesses_trade_transport_hospitality`, `businesses_services` | INTEGER | DIRCE groups. Empty = `NULL`, not 0 |

## Inspect the data

```sql
SELECT municipality_id, municipality_name, businesses_total
FROM lake.main.silver_dim_municipality
ORDER BY businesses_total DESC NULLS LAST
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
