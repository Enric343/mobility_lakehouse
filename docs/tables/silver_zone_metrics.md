# `silver_zone_metrics`

2023 population, income and age metrics by MITMA district.

| Property | Detail |
|---|---|
| Grain and key | One row per populated district `zone_id`. The snapshot is fixed to 2023. |
| Inputs | [`bronze_ine_adrh`](bronze_ine_adrh.md), [`bronze_mitma_zone_mapping`](bronze_mitma_zone_mapping.md) |
| Transformation | • Map each populated INE census section to a MITMA district.<br>• Sum population per district; compute income, Gini and demographics as population-weighted means.<br>• Take the median income as the section median below which half of the district population lives.<br>[Section mapping](../../scripts/bronze_to_silver.py) · [Metrics SQL](../../scripts/bronze_to_silver.py) |
| Storage | Unpartitioned Parquet in DuckLake. |
| Validation | Checks district references, section assignments, published indicators and the population total. [Silver reference checks](../../scripts/bronze_to_silver.py) |
| Used by | [`gold_infrastructure_gaps`](gold_infrastructure_gaps.md) for the municipal population `P_i`. |

## Columns

3,742 populated districts, 47,972,964 people. INE values are taken per census section and aggregated to MITMA districts via `bronze_mitma_zone_mapping`. Weighted means ignore sections with no value in both numerator and denominator. Business counts are in [`silver_dim_municipality`](silver_dim_municipality.md), because DIRCE is only published per municipality.

| Column | Type | Description |
|---|---|---|
| `zone_id` | VARCHAR | District. PK, FK → `silver_dim_zone` |
| `population` | DOUBLE | Sum of section population (table 30832) |
| `mean_income_per_person` | DOUBLE | Table 30824, mean weighted by section population |
| `median_income_per_consumption_unit` | DOUBLE | Table 30824, population-weighted median of the section medians (approximation) |
| `pct_income_wages`, `pct_income_pensions`, `pct_income_unemployment` | DOUBLE | Table 30825, weighted mean |
| `gini` | DOUBLE | Table 37677, weighted mean (approximation) |
| `mean_age`, `pct_over_65` | DOUBLE | Table 30832, weighted mean |

For a larger zone, sum `population` and weight the means by `population` over its districts. Population is exact; a weighted mean can differ slightly from the section-level one when some sections have no published value. The median can't be combined from districts: for a larger zone, repeat the weighted median over its sections, or read it as an indication only. [ADR 006](../decisions/006-medians-for-skewed-measures.md)

## Inspect the data

Population and mean income per municipality:

```sql
SELECT z.municipality_id, sum(m.population) AS population,
       sum(m.mean_income_per_person * m.population)
           / sum(m.population) FILTER (WHERE m.mean_income_per_person IS NOT NULL) AS mean_income_per_person
FROM lake.main.silver_zone_metrics m
JOIN lake.main.silver_dim_zone z USING (zone_id)
GROUP BY z.municipality_id
ORDER BY population DESC
LIMIT 10;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py) · [Mapping and aggregation rules](../bronze-to-silver.md#population-income-and-businesses)
