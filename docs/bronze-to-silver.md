# Bronze to Silver transformations

Silver brings MITMA mobility and geography, INE geography and statistics, and
BOE holidays into one consistent model at MITMA district level. Municipality
and GAU values are not stored again, because they are sums of districts
([ADR 005](decisions/005-district-grain-silver.md)). Use the first table to locate the function
in [`bronze_to_silver.py`](../scripts/bronze_to_silver.py) for a specific output. The sections below explain the changes in grain, key
rules, and what the loader checks before committing.

| Silver table | Bronze inputs | Transformation |
|---|---|---|
| [Trips](tables/silver_fact_trips.md) | Daily MITMA trips | `trips_query` |
| [Overnight stays](tables/silver_fact_overnight.md) | Daily MITMA overnight stays | `overnight_query` |
| [Communities](tables/silver_dim_ccaa.md) and [provinces](tables/silver_dim_province.md) | INE province and community list | `dimensions` |
| [Municipalities](tables/silver_dim_municipality.md) | MITMA municipal names and geometries, INE DIRCE, MITMA correspondence | `municipal_businesses`, `dimensions` |
| [GAU](tables/silver_dim_gau.md) | MITMA GAU names and geometries | `dimensions` |
| [Districts](tables/silver_dim_zone.md) | MITMA district names, geometries, INE-to-MITMA correspondence and INE province list | `dimensions` |
| [Holidays](tables/silver_holidays.md) | BOE calendar records | `holidays` |
| [District metrics](tables/silver_zone_metrics.md) | INE ADRH, MITMA correspondence | `ine_values`, `zone_metrics` |

## Daily MITMA facts

![Silver fact transformations showing trips aggregated across traveller profiles, overnight grain preserved, and both checked before commit.](diagrams/flows/silver-facts.svg)

Both SQL files receive their Bronze source table as the `$source_table`
parameter from the batch loader, so one file serves every date. Only the
district files are loaded.

**Trips.** `fecha = '20230306'` and `periodo = '08'` become the timestamp
`2023-03-06 08:00:00`. The query groups by that timestamp, origin district,
destination district, and both activities, then sums `viajes` as a `DOUBLE`. Distance,
study flags, residence, income band, age, sex, and `viajes_km` stay available in
Bronze. Published trip volumes contribute even if age or sex is suppressed.
An OD-hour missing from the source stays absent. [Trip SQL](../scripts/bronze_to_silver.py)

**Overnight stays.** The query casts `fecha` to `DATE` and `personas` to
`DOUBLE`. One source observation stays one Silver row. `zona_residencia`
becomes `residence_district_id`, which joins to the district zone dimension.
`zona_pernoctacion` becomes `overnight_zone_id`, also a district. Both columns
are foreign keys to `silver_dim_zone`. [Overnight SQL](../scripts/bronze_to_silver.py)

The two layers commit separately ([ADR 012](decisions/012-python-step-scripts.md)).

- **Bronze** (`load_bronze.py`) reads each daily file and checks its column set,
  the file date, the hours, the numbers and duplicate source keys. MITMA
  repeats some keys with an `externo` or foreign end with different values (for
  example on 1 January 2023); those are kept and summed in Silver. The rows and
  the total commit with a `mobility_loads` row of layer `bronze`.
- **Silver** (`bronze_to_silver.py`) reads that Bronze day and checks that the
  total equals the Bronze total, that every zone exists in `silver_dim_zone`
  and, for trips, that both activities belong to the `trip_activity` `ENUM`.
  Trips can have fewer Silver rows after aggregation; overnight stays keep the
  same row count. The facts commit with a `mobility_loads` row of layer `silver`.

A failed check stops the step before its commit and leaves no load record, so
the next run retries the file. [Bronze loader](../scripts/load_bronze.py) · [Silver loader](../scripts/bronze_to_silver.py)

## Geography and holidays

![Silver reference lineage linking INE provinces, MITMA zone features and mappings, BOE holidays, INE indicators and the fixed MITMA activity codes to their Silver tables.](diagrams/flows/silver-reference.svg)

- **Communities and provinces.** The INE list provides `CODAUTO` and `CPRO`.
  The community dimension keeps each community once, and the province
  dimension keeps each province once. The province does not point to its
  community: districts carry both codes. Codes stay as text to keep leading
  zeros. [Dimension SQL](../scripts/bronze_to_silver.py)
- **Municipalities and GAU.** Polygons and centroids of each level are paired
  by `(zone_level, zone_id)` in Bronze and stored in their own dimension, so
  BQ2 uses the official MITMA municipal centroids. Names come from the MITMA
  names file, falling back to the ID where needed. DIRCE businesses are added
  to the municipalities (see below).
- **Districts.** Each district takes its municipality, GAU and province from the
  MITMA relation file (the province is the first two digits of the INE
  municipality code) and its community from the INE province list. Bronze
  checks that each district has exactly one municipality, GAU and province.
  French and Portuguese zones and `externo` are marked as foreign; they keep the
  same ID at every level, so they are their own municipality and GAU and have
  no province or community. Neither do the 49 unpopulated lands. The added
  `externo` row has no geometry. Geometries retain their EPSG:3042 coordinates. [Dimension SQL](../scripts/bronze_to_silver.py) · [Bronze reference checks](../scripts/load_bronze.py)
- **Activities.** MITMA trips use four activity codes (`casa`,
  `trabajo_estudio`, `frecuente`, `no_frecuente`) that no source file lists.
  The logical model declares them as the `trip_activity` `ENUM`. DuckLake
  stores the columns as `VARCHAR`, and trip files with any other value are
  rejected. [Logical model](../scripts/create_tables.py) · [ADR 008](decisions/008-logical-enums-physical-types.md)
- **Holidays.** Python first reshapes the BOE XML grid for Bronze. Silver keeps
  cells with a holiday mark, combines the year, Spanish month and leading day
  number into a date, then removes footnote markers from the BOE region label
  to look up its INE community code. The result is one date and region per row.
  [XML parser](../scripts/load_bronze.py) · [Holiday SQL](../scripts/bronze_to_silver.py)

## Population, income and businesses

### Parse and align census sections

1. Keep the 2023 section-level rows for the nine ADRH indicators used by the
   project. Keep population, mean net income per person, median income per
   consumption unit, wages, pensions, unemployment income, Gini, mean age and
   population aged 65 or over. The section ID is the first
   ten characters of the INE field.
2. Parse Spanish-formatted numbers. `2.908` becomes `2908`, and `40,8`
   becomes `40.8`. Empty strings, `.` and `..` become `NULL`. An unexpected
   numeric format fails the load.
3. For sections with a published population, match the exact correspondence
   first. Otherwise use the most common MITMA district for the same INE
   district, then for the same INE municipality. Count ties resolve by MITMA
   district ID. The explicit final fallback maps Usansolo (`48916`) to the
   Galdakao district (`48036`). This stages one district per section.

`ine_section_indicators`, `ine_section_values` and `section_zones` are temporary
intermediates. The persistent result stores one row per populated district.
`business_municipality_map`, `dirce_municipal_values` and
`municipality_businesses` are the DIRCE intermediates. [Section matching and number parsing](../scripts/bronze_to_silver.py)

### Aggregate each source at its own grain

**ADRH.** Sum population within each district. For rates and averages, weight
by the populations of sections that published the indicator. The denominator
excludes sections with a missing value. The Gini result is a weighted summary
of section Gini values. Medians can't be averaged: the district median income is
the section median below which half of the district's population lives, an
approximation of the true district median ([ADR 006](decisions/006-medians-for-skewed-measures.md)). A municipal value is computed in Gold from its
districts: exact for population, and very close for the weighted means.

**DIRCE.** Start from 2023 municipal rows and keep the total plus four broad
activities. Map each INE municipality to one MITMA municipality and add them
up. Keep Los Montesinos in its own MITMA municipality to avoid counting it
twice. The counts are stored in `silver_dim_municipality`, because the source
can't be split into districts. A GAU value is the sum of its municipalities.
[Business and district metrics SQL](../scripts/bronze_to_silver.py)

### Validate before publishing the reference snapshot

The reference checks cover duplicate keys, valid administrative and zone
references, that every municipality and GAU contains at least one district,
required indicators, and exactly one district per populated
section. They also reconcile population and business totals. The verified 2023
snapshot preserves 47,972,964 people in the districts and 3,205,679 published
businesses in the municipalities. The Bronze reference files and the Silver reference tables each commit in one
transaction with their `reference_load` row. [Bronze checks](../scripts/load_bronze.py) · [Silver checks](../scripts/bronze_to_silver.py) · [Verified counts](progress.md#sprint-2--ducklake-implementation-and-ingestion)

[Lakehouse map](lakehouse.md) · [Table catalog](tables/README.md) · [Silver DDL](../scripts/create_tables.py)
