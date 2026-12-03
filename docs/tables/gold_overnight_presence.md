# `gold_overnight_presence`

People staying overnight in each Spanish district versus people living there, per night (BQ3 prototype).

| Property | Detail |
|---|---|
| Grain and key | One row per (`period_start`, `period_end`, `date`, `district_id`). |
| Inputs | [`silver_fact_overnight`](silver_fact_overnight.md), [`silver_dim_zone`](silver_dim_zone.md). |
| Transformation | • Sum people by overnight district and by residence district.<br>• Full-join the two sides; a missing side counts as 0.<br>• Keep Spanish districts only.<br>[Silver to Gold step](../../scripts/silver_to_gold.py) (`overnight_presence`) |
| Storage | Unpartitioned Parquet in DuckLake. |
| Validation | `people_present` adds up to the Silver people staying in Spanish districts over the window. [Gold checks](../../scripts/silver_to_gold.py) |
| Used by | A starting point for BQ3; the report does not use it yet. |

## Columns

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Analysis window |
| `date` | DATE | Night date |
| `district_id` | VARCHAR | Spanish district |
| `people_present` | DOUBLE | People who stay overnight in the district |
| `people_by_residence` | DOUBLE | People who live in the district, wherever they stay |
| `net_overnight_people` | DOUBLE | Present minus residents: positive in tourist and work destinations |

## Inspect the data

```sql
SELECT date, district_id, people_present, people_by_residence, net_overnight_people
FROM lake.main.gold_overnight_presence
WHERE period_start = DATE '2023-03-06' AND period_end = DATE '2023-03-12'
ORDER BY net_overnight_people DESC
LIMIT 10;
```

[Table catalog](README.md) · [Silver to Gold step](../../scripts/silver_to_gold.py)
