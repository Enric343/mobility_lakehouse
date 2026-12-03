# 008. Logical ENUM contracts and physical DuckLake tables

Since [012](012-python-step-scripts.md) the logical model is the DDL in `scripts/create_tables.py` and the `ENUM` domains are in `scripts/common.py`; the rule is unchanged.

## Context and problem

In the review of the Silver design, the professor asked for the trip activity
to be an `ENUM` type, not a dimension table (ADR 007). He also asked to keep the
design separate from the implementation: DuckLake cannot store `ENUM` or
enforce keys, but the model should still say that a column takes a finite set
of values, and every constraint DuckLake does support should be declared.

We tested DuckLake 1.5.6 and 2.0.0: `ENUM` and `CHECK` are rejected, keys are
not enforced, and `NOT NULL` is enforced. Our tables were created with
`CREATE TABLE … AS FROM contract LIMIT 0`, which keeps the column types but
drops `NOT NULL`, so no `NOT NULL` was enforced in Silver or Gold.

## Decision

- `sql/schema/silver.sql` and `sql/schema/gold.sql` are the logical contracts.
  They declare `ENUM` types, primary and foreign keys and `NOT NULL`, and run in
  an in-memory DuckDB schema (`memory.silver_contract`, `memory.gold_contract`).
- `scripts/lakehouse/catalog.py` creates each DuckLake table from the contract
  columns with explicit DDL: `ENUM` columns become `VARCHAR` and `NOT NULL` is
  kept. Partitioning and load records stay in `ducklake.sql` and
  `gold_ducklake.sql`.
- Each `ENUM` domain is checked by the validation queries, which read the values
  from the contract with `enum_range`. Keys are checked as before.
- `trip_activity` replaces `silver_dim_activity`. Gold declares `zone_level`,
  `pattern_basis` and `day_type`.

## Alternatives considered

- **Keep `silver_dim_activity` (ADR 007).** It enforces the same domain, but the
  model shows an entity where the design has a type.
- **Write the DuckLake DDL by hand.** It is simple to read, but every column
  would be defined twice and the two definitions could drift apart.
- **`CHECK` constraints for the domains.** DuckLake rejects them.

## Reasons for the decision

- The diagrams and contracts show the design: a finite set of values and the
  keys that tie tables together.
- The physical tables get every constraint DuckLake can enforce, from one
  definition.
- The domain lives in a single place, the `ENUM` in the contract. The checks
  read it from there.

## Trade-offs and consequences

- The domain checks run as queries, once per daily file for Silver and once per
  build for Gold, like the key checks.
- Tables use `CREATE TABLE IF NOT EXISTS`, so catalogs created before this change
  keep their old columns without `NOT NULL` and an unused `silver_dim_activity`.
  Rebuild them.
- ADR 004 still holds for the physical storage: categorical columns are
  `VARCHAR` in Parquet.

Supersedes [007](007-activity-dimension.md). Supplements [004](004-silver-column-types.md).
