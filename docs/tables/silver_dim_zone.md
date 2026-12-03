# `silver_dim_zone`

MITMA districts, the grain of every Silver fact, with a key to each larger zone.

| Property | Detail |
|---|---|
| Grain and key | One row per district `zone_id`. |
| Inputs | [`bronze_mitma_zone_names`](bronze_mitma_zone_names.md), [`bronze_mitma_zone_geometries`](bronze_mitma_zone_geometries.md), [`bronze_mitma_zone_mapping`](bronze_mitma_zone_mapping.md), [`bronze_ine_provinces`](bronze_ine_provinces.md) |
| Transformation | • Pair each district's polygon and centroid and attach its name.<br>• Take the municipality, GAU and province of the district from the MITMA relation file, and the community from the INE province list.<br>• Flag foreign zones (`is_foreign`) and add an `externo` row.<br>[Dimension SQL](../../scripts/bronze_to_silver.py) |
| Storage | Unpartitioned Parquet. Geometry coordinates are EPSG:3042. |
| Validation | Checks unique keys, geometry coverage where applicable, and valid municipality, GAU, province and community links. [Silver reference checks](../../scripts/bronze_to_silver.py) |
| Used by | Silver fact joins, the Gold `zone_levels` grouping and regional holidays. |

## Columns

3,910 rows: 3,792 districts (including the 49 unpopulated lands), 117 foreign zones from the geometries and a hand-added `externo` with no geometry.

| Column | Type | Description |
|---|---|---|
| `zone_id` | VARCHAR | District code (PK) |
| `zone_name` | VARCHAR | Name; for foreign zones, the code itself |
| `municipality_id` | VARCHAR | MITMA municipality of the district (`municipio_mitma`). FK → `silver_dim_municipality` |
| `gau_id` | VARCHAR | MITMA GAU of the district (`gau_mitma`). FK → `silver_dim_gau` |
| `province_code` | VARCHAR | First 2 digits of `municipio_ine` in the mapping (not from the ID). `NULL` for foreign zones and the 49 unpopulated lands. FK → `silver_dim_province` |
| `ccaa_code` | VARCHAR | Community of the province, from INE `CODAUTO`. `NULL` when the province is `NULL`. FK → `silver_dim_ccaa` |
| `is_foreign` | BOOLEAN | `true` for `FR*`, `PT*`, `externo` |
| `geom` | GEOMETRY | Polygon, EPSG:3042 |
| `centroid` | GEOMETRY | Centroid, EPSG:3042 |

Foreign zones and `externo` have the same ID at every MITMA level, so their `municipality_id` and `gau_id` are their own `zone_id`.

## Inspect the data

Trips leaving each municipality on 6 March, grouped from districts:

```sql
SELECT z.municipality_id, sum(t.trips) AS trips
FROM lake.main.silver_fact_trips t
JOIN lake.main.silver_dim_zone z ON z.zone_id = t.origin_zone_id
WHERE t.trip_datetime >= TIMESTAMP '2023-03-06' AND t.trip_datetime < TIMESTAMP '2023-03-07'
GROUP BY z.municipality_id
ORDER BY trips DESC
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py) · [ADR 005](../decisions/005-district-grain-silver.md)
