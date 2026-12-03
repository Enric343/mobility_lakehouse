# `silver_dim_province`

Province keys and names.

| Property | Detail |
|---|---|
| Grain and key | One row per `province_code`. |
| Inputs | [`bronze_ine_provinces`](bronze_ine_provinces.md) |
| Transformation | Maps INE `CPRO` and `Provincia` to the Silver province key and name. [Dimension SQL](../../scripts/bronze_to_silver.py) |
| Storage | Unpartitioned Parquet in DuckLake. |
| Validation | Checks unique province codes. [Silver reference checks](../../scripts/bronze_to_silver.py) |
| Used by | [`silver_dim_zone`](silver_dim_zone.md) |

## Columns

52 provinces. The province does not point to its community: each district has both `province_code` and `ccaa_code`.

| Column | Type | Description |
|---|---|---|
| `province_code` | VARCHAR | Province code, from INE `CPRO`. PK |
| `province_name` | VARCHAR | Province name, from INE `Provincia` |

## Inspect the data

```sql
SELECT p.province_name, count(*) AS districts
FROM lake.main.silver_dim_zone z JOIN lake.main.silver_dim_province p USING (province_code)
GROUP BY p.province_name
ORDER BY districts DESC
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py)
