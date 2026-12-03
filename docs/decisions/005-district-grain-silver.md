# 005. Store mobility and population in Silver only at MITMA district level

## Context and problem

MITMA publishes every daily trips and overnight file three times: per district,
per municipality and per GAU. Silver loaded the three files and also
aggregated INE population and income to the three levels, identifying each zone
by (`zone_level`, `zone_id`).

Every MITMA municipality and every GAU is a group of whole districts. If the
municipal and GAU files are just the district file added up, Silver stores the
same trips and people three times, and every key and join carries a level.

We checked it for 2023-03-06, adding up the district file through the MITMA
relation file and comparing it with the published municipal and GAU files:

| Check | Result |
|---|---|
| Districts with more than one municipality, GAU or province | 0 |
| Municipalities with more than one GAU | 0 |
| Total trips per level | 135,595,000 at all three levels |
| Total overnight people per level | 47,307,399 at all three levels |
| Municipal trips by hour, origin, destination and activities | 4,683,041 keys, 0 different |
| GAU trips by hour, origin, destination and activities | 2,724,094 keys, 0 different |
| Municipal and GAU overnight stays by residence and overnight zone | 272,709 and 204,957 keys, 0 different |

Foreign zones and `externo` keep the same ID at every level, and the 49
unpopulated lands are their own municipality and GAU in the relation file. The
query that repeats the comparison is at the end of
`notebooks/exploration_bronze_silver.ipynb`.

## Decision

- Bronze ingests only the district trips and overnight files. Zone names and
  geometries are still ingested for the three levels.
- Silver facts and `silver_zone_metrics` have one district per row and no
  `zone_level` column. Both overnight zones are foreign keys to districts.
- `silver_dim_zone` has one row per district with foreign keys to the new
  `silver_dim_municipality` and `silver_dim_gau`, and to `silver_dim_province`
  and `silver_dim_ccaa`. Any level is a `GROUP BY` of districts.
- The dimensions are not chained: a province no longer points to its community,
  because each district has both.
- DIRCE businesses, published only per municipality, are columns of
  `silver_dim_municipality`. The official MITMA polygon and centroid of each
  municipality and GAU stay in their dimension.
- Gold keeps `zone_level`, because it publishes results per level. Its queries
  map districts to each level through the temporary `zone_levels` table.

This replaces the batch unit of [002](002-local-ducklake-batches.md): a daily
mobility batch is now one dataset and one date, not one dataset, level and date.

## Alternatives considered

- **Keep the three levels in Silver.** No grouping is needed in Gold, but the
  same data is stored three times and the keys need `zone_level`.
- **Keep the three files in Bronze and only districts in Silver.** Bronze would
  still copy every source file, but it doubles the downloads and Bronze storage
  for files that add nothing.
- **Chain the dimensions** (district → municipality → GAU, province →
  community). It avoids repeating parent codes in each district, but reaching
  a community would take several joins. With direct keys, one join from a
  district reaches any level.
- **Build municipal and GAU geometries by joining district polygons.** The
  shapes would be almost the same, but the centroid used for BQ2 distances
  could change.

## Reasons for the decision

- The municipal and GAU files are exact sums of the district file, so no
  information is lost.
- One grain makes keys and joins simpler and removes `zone_level` from Silver.
- Daily inputs fall from six to two files per day.
- The overnight residence, always a district, becomes a real foreign key, and
  BQ3 can be computed at any level by grouping both zones.

## Trade-offs and consequences

- Gold groups districts on every run. For the sample week, the build passed all
  ten checks and produced the same 39,131,720 OD-hour means as the three-file
  version.
- INE weighted means (income, age, Gini) are stored per district. A municipal
  mean recomputed from districts matches the section-weighted one, except where
  some sections of the municipality have no published value. Population, used
  by BQ2, is a sum and is exact.
- For the sample week the daily source archives go from 2.72 GB to 1.2 GB, the
  Parquet warehouse from 5.61 GB to 2.4 GB, and Silver trips from 115,561,162 to
  62,894,690 rows.
- Only one day was compared file by file. A different MITMA rule in other
  periods would show up in the Gold checks, which compare every level with the
  published daily total.
