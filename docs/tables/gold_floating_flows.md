# `gold_floating_flows`

Where the visitors of each zone live, and where its residents sleep when away,
per period and night type (BQ3).

| Property | Detail |
|---|---|
| Grain and key | The inclusive window (`period_start`, `period_end`), followed by (`zone_level`, `zone_id`, `season`, `season_year`, `day_type`, `direction`, `province_code`). |
| Inputs | [`silver_fact_overnight`](silver_fact_overnight.md), [`silver_dim_zone`](silver_dim_zone.md), [`silver_holidays`](silver_holidays.md). |
| Transformation | • Keep people sleeping in a Spanish zone other than their residence zone at that level.<br>• `inbound`: sum them for the zone where they slept, by province of residence. `outbound`: for the residence zone, by province where they slept.<br>• Average over all nights of the period and `day_type` (a night without people counts as zero).<br>• `flow_scope` compares the province with the zone's own province and community.<br>[Floating population step](../../scripts/floating_population.py) (`people_flows`) |
| Storage | Partitioned by `period_start`, `period_end`, `zone_level`. |
| Validation | Inbound flows add up to `avg_visitors` of [`gold_floating_patterns`](gold_floating_patterns.md) and outbound ones stay within `avg_residents_away`; shares add up to 1; at each level the inbound and outbound totals are equal. [Gold checks](../../scripts/floating_population.py) |
| Used by | The two origin maps, scopes and pies of the BQ3 report, and the visitors and residents away of the zone analysis (whole window). |

## Columns

| Column | Type | Description |
|---|---|---|
| `period_start`, `period_end` | DATE | Inclusive reporting window |
| `zone_level` | ENUM `zone_level` | `distritos`, `municipios`, `GAU`, `provincias`, `comunidades` |
| `zone_id` | VARCHAR | Zone of that level |
| `season`, `season_year` | ENUM `season`, VARCHAR | Period, as in [`gold_floating_patterns`](gold_floating_patterns.md) |
| `day_type` | ENUM `day_type` | Night type, with the zone's regional holidays |
| `direction` | ENUM `flow_direction` | `inbound` (visitors of the zone) or `outbound` (its residents away) |
| `province_code` | VARCHAR | Province of residence (`inbound`) or where they slept (`outbound`) |
| `flow_scope` | ENUM `flow_scope` | `same_province`, `same_community` or `other_community`, relative to the zone |
| `avg_people` | DOUBLE | People per night |
| `people_share` | DOUBLE | Share of the zone's visitors (`inbound`) or Spanish residents away (`outbound`) |

Residents sleeping abroad have no `outbound` row. At province level every
visitor lives in another province, and at community level in another community.

## Inspect the data

```sql
SELECT direction, province_code, flow_scope, avg_people, people_share
FROM lake.main.gold_floating_flows
WHERE period_start = DATE '2023-01-01' AND period_end = DATE '2023-12-31'
  AND zone_level = 'GAU' AND zone_id = 'GAU Madrid'
  AND season = 'summer' AND season_year = '2023' AND day_type = 'weekend'
ORDER BY direction, avg_people DESC;
```

[Table catalog](README.md) · [Table definitions](../../scripts/create_tables.py) · [ADR 015](../decisions/015-floating-population-seasons-flows.md)
