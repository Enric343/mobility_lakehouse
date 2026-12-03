# 013. Fit the gravity model at the three zoning levels

Extends [011](011-log-linear-gravity-model.md), which fitted municipalities only.

## Context and problem

The report must analyse districts, municipalities and GAU. The gravity model
used businesses per municipality (`E`), because INE publishes DIRCE only per
municipality. A GAU is a group of whole municipalities, but a large city has
several districts and no business count for each one.

## Decision

- Fit `ln T = ln k + α ln P + δ ln Y + β ln E − γ ln d` separately at each
  level, each with its own exponents and `k` at the 75th residual percentile.
- Population `P` sums the districts; income `Y` is their population-weighted
  income per person. Distances use each level's own centroids.
- Businesses `E`: municipalities use DIRCE; a GAU sums its municipalities; a
  district gets its municipality's businesses multiplied by its share of the
  municipality's population.
- `gold_infrastructure_gaps.destination_businesses` becomes `DOUBLE`, and the
  three BQ2 tables hold one set of rows per level.

## Alternatives considered

- **Districts with the municipality's total businesses.** Every district of a
  city would get the whole city's businesses, so city districts would look far
  more attractive than they are.
- **No district model.** Exact masses, but no BQ2 answer at the finest level.
- **Another district mass (e.g. population at the destination).** Consistent
  data, but a different hypothesis per level and no comparison.

## Reasons for the decision

- The same equation at every level makes the exponents comparable.
- Splitting by population keeps the municipality total and needs no new source.

## Trade-offs and consequences

- District business counts are an estimate: a central business district gets
  fewer businesses than it has, a residential one more. District ratios are
  therefore less reliable than municipal ones.
- The sample week gives similar exponents at the three levels (distance
  elasticity 1.39, 1.51 and 1.63 from districts to GAU).
