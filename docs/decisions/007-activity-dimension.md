# 007. Constrain trip activities with a Silver dimension

Superseded by [008](008-logical-enums-physical-types.md).

## Context and problem

`silver_fact_trips.origin_activity` and `destination_activity` take one of four
MITMA values: `casa`, `trabajo_estudio`, `frecuente`, `no_frecuente`. The usual
way to restrict such a domain is an `ENUM`, but DuckLake rejects it
([ADR 004](004-silver-column-types.md)). Until now the loader only checked
that the activity was not empty, so an unexpected value would reach Silver.

## Decision

Add `silver_dim_activity` (`activity_code` PK, `activity_name`) with the four
values, and make both activity columns of `silver_fact_trips` foreign keys to
it. The rows are written in the reference load, because no source file lists
them. Each daily trips file is rejected if an activity is not in the dimension.

## Alternatives considered

- **`ENUM` type.** Not storable in DuckLake 1.5.6 (ADR 004).
- **Whitelist check in the trip validation only.** Same protection, but the
  allowed values would be hidden in a query instead of being part of the model,
  and there would be no place to describe each activity.
- **Integer surrogate key in the fact.** Smaller keys, but every query would need
  a join to read the activity, and Parquet already dictionary-encodes the text.

## Reasons for the decision

- It is the normalized equivalent of an `ENUM`: the domain is data in the model,
  visible in the schema and diagrams, and joinable.
- It keeps the source codes in the fact, so Bronze and Silver values match and
  existing queries do not change.
- DuckLake does not enforce keys, so the FK is checked like the zone keys: once
  per daily file before the commit.

## Trade-offs and consequences

- The four values are fixed in [dimension SQL](../../sql/bronze_to_silver/dimensions.sql).
  If MITMA adds an activity, daily loads fail until the dimension is extended.
- Catalogs whose reference load ran before this change have an empty
  `silver_dim_activity` and must be rebuilt before loading new days.
- The storage conclusions of ADR 004 still hold; this record only replaces its
  note that the activity domain was not enforced.

Supplements [004](004-silver-column-types.md).
