# Table catalog

Each page describes one table's grain, provenance, transformations, persistence,
validation, columns and a short query. The persisted tables are in `lake.main`.
Attach the sample catalog read-only before running the examples. [Query setup](../runbook.md#query-the-local-lakehouse)

For all tables grouped by layer at a glance, open the
[overview diagram (draw.io)](../diagrams/schemas/tables_overview.drawio). Per-layer schema
diagrams with every column and type are in the [diagrams index](../diagrams/README.md).

The cards show the logical types. A column typed as an `ENUM` (`trip_activity`,
`zone_level`, `pattern_basis`, `day_type`, `day_of_week`, `time_band`, `season`, `flow_direction`, `flow_scope`) is stored as `VARCHAR` in DuckLake and
its values are checked before each commit. [ADR 008](../decisions/008-logical-enums-physical-types.md)

## Bronze

- [`bronze_mitma_od_daily`](bronze_mitma_od_daily.md). Published daily trip flows as delivered by MITMA.
- [`bronze_mitma_overnight_daily`](bronze_mitma_overnight_daily.md). Published overnight counts by residence and sleeping location.
- [`bronze_mitma_zone_names`](bronze_mitma_zone_names.md). Names attached to MITMA zone identifiers.
- [`bronze_mitma_zone_geometries`](bronze_mitma_zone_geometries.md). The spatial features of MITMA zones.
- [`bronze_mitma_zone_mapping`](bronze_mitma_zone_mapping.md). Correspondence between INE census geography and MITMA zones.
- [`bronze_ine_adrh`](bronze_ine_adrh.md). Published INE Atlas of Household Income indicators in source format.
- [`bronze_ine_dirce`](bronze_ine_dirce.md). Published INE business counts by territorial unit and activity.
- [`bronze_ine_provinces`](bronze_ine_provinces.md). The official province list with community codes.
- [`bronze_boe_holidays`](bronze_boe_holidays.md). The BOE 2023 holiday grid converted to rows.

## Silver

- [`silver_fact_trips`](silver_fact_trips.md). Typed and aggregated trip flows by district OD-hour and activity.
- [`silver_fact_overnight`](silver_fact_overnight.md). Typed person counts by residence district and sleeping district.
- [`silver_dim_ccaa`](silver_dim_ccaa.md). Autonomous communities and cities used in administrative and calendar joins.
- [`silver_dim_province`](silver_dim_province.md). Province keys and names.
- [`silver_dim_municipality`](silver_dim_municipality.md). MITMA municipalities with geometry and 2023 business counts.
- [`silver_dim_gau`](silver_dim_gau.md). MITMA GAU with geometry.
- [`silver_dim_zone`](silver_dim_zone.md). MITMA districts, the grain of every Silver fact, with keys to their municipality, GAU, province and community.
- [`silver_holidays`](silver_holidays.md). Published public holidays by autonomous community or city.
- [`silver_zone_metrics`](silver_zone_metrics.md). 2023 population, income and age metrics by MITMA district.

## Gold

- [`gold_typical_day_patterns`](gold_typical_day_patterns.md). Typical hourly OD matrices by calendar day type, day of the week or fitted cluster.
- [`gold_time_band_patterns`](gold_time_band_patterns.md). Typical OD matrices per time band (morning, interpeak, midday, evening, night).
- [`gold_day_assignments`](gold_day_assignments.md). Daily network summaries and their calendar, day-of-week and cluster labels.
- [`gold_hourly_demand`](gold_hourly_demand.md). Average hourly network demand by calendar type, day of the week or fit cluster.
- [`gold_origin_demand`](gold_origin_demand.md). Average daily trips departing each zone by calendar day type.
- [`gold_infrastructure_gaps`](gold_infrastructure_gaps.md). Observed and estimated mean daily trips for eligible directed pairs of zones, at each level.
- [`gold_gravity_zone_ranking`](gold_gravity_zone_ranking.md). Gravity comparison and publication coverage by origin zone, at each level.
- [`gold_gravity_calibration`](gold_gravity_calibration.md). Coefficients and evidence of the log-linear gravity model, one fit per level.
- [`gold_floating_population`](gold_floating_population.md). People sleeping in each zone versus its residents, per night (BQ3).
- [`gold_floating_patterns`](gold_floating_patterns.md). Average floating population of each zone per season or year and night type.
- [`gold_floating_flows`](gold_floating_flows.md). Visitors of each zone by province of residence, and its residents away by province where they slept.
- [`gold_daytime_presence`](gold_daytime_presence.md). Estimated people in each zone hour by hour, per day type.

## Load tracking

- [`mobility_loads`](mobility_loads.md). Ledger of committed daily MITMA files, per layer.
- [`reference_load`](reference_load.md). Completion record of the 2023 reference tables, per layer.

[Lakehouse map](../lakehouse.md) · [Schema overview](../lakehouse.md#schema-overview) · [Bronze to Silver guide](../bronze-to-silver.md)
