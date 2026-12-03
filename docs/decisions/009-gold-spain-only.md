# 009. Gold analyses cover trips within Spain only

Since [012](012-python-step-scripts.md) the filter is the temp table `zone_levels` in `scripts/silver_to_gold.py`.

## Context and problem

MITMA trips include French and Portuguese NUTS-3 zones and `externo` at one or
both ends. Silver keeps them flagged with `is_foreign`. The gravity model already
left them out, but the typical-day tables, the hourly profiles, the origin demand
and the day clustering counted them. The professor confirmed that the analyses
will only be asked about areas of Spain.

## Decision

Gold leaves out every trip with a foreign end. `sql/silver_to_gold/zone_levels.sql`
keeps only Spanish districts, so all Gold OD results drop those trips. Silver
does not change.

The Gold checks now compare against the daily total of Silver trips between
Spanish zones, instead of the published MITMA total.

## Alternatives considered

- **Keep foreign trips in Gold.** They add pairs and volume that no question uses,
  and foreign zones have no population or income to compare with.
- **Drop them in Silver.** That would lose source data that Silver is meant to
  keep, and make Bronze and Silver totals stop reconciling.

## Reasons for the decision

- One filter in one place gives every Gold table the same scope.
- Silver still reconciles to the published totals, and Gold reconciles to Silver.

## Trade-offs and consequences

- Gold daily volumes are 0.17–0.30% lower than the published MITMA totals in the sample week.
- Gold snapshots built before this change must be rebuilt; the model revision
  changes to `sprint3-v3`.
