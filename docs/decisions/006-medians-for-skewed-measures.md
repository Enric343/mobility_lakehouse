# 006. Report medians for skewed measures

## Context and problem

OD trips and income have long right tails: a few very large values pull the
mean far from what most zones or days look like.

- `gold_typical_day_patterns.avg_hourly_trips` was the mean over the days with
  a published flow only. A flow seen on one of five weekdays got its single
  value as the "typical" weekday value, so sparse flows were overstated.
- `silver_zone_metrics` only had the mean net income per person. INE also
  publishes the median income per consumption unit per census section
  (table 30824), which is less affected by very high incomes and accounts for
  household size.

## Decision

- **Typical day.** A day of the pattern without a published OD-hour flow counts
  as zero trips. Each row stores the mean, median, 25th and 75th percentiles over
  all days of the pattern (`pattern_days`), plus `observed_days`. The median is
  the typical value; the mean is kept because it adds up to the published total.
- **Income.** `silver_zone_metrics` adds `median_income_per_consumption_unit`.
  A median can't be summed or averaged, so the district value is the section
  median below which half of the district's population lives.
- The Gold model revision becomes `sprint3-v2`, so an existing Gold snapshot is
  rebuilt.

## Alternatives considered

- **Keep only the mean over observed days.** Simple, but it overstates sparse
  flows and hides the spread between days.
- **Mean including zero days only.** Correct total, but still pulled by unusual
  days such as a strike or a holiday bridge.
- **Population-weighted mean of the section medians.** Easy to compute, but it
  is a mean again and moves with extreme sections.
- **Store the income median only per section.** Exact, but Silver is at
  district grain ([ADR 005](005-district-grain-silver.md)).

## Reasons for the decision

- Mean and median side by side show whether a flow or a zone is skewed.
- Counting zero days gives every OD-hour of a pattern the same denominator, so
  the values can be compared and the mean still preserves the published total.
- The INE median is the official basis for poverty thresholds and does not need
  a new source.

## Trade-offs and consequences

- Gold ranks the daily values of each OD-hour with a window function to find
  the quartiles. A first version that collected the values into a list per
  OD-hour ran out of memory at 4 GB, because the list can't spill to disk.
- The district median income is an approximation, and it can't be combined into
  municipalities. For a larger zone, recompute it from the sections.
- Existing catalogs need a rebuild because two tables gain columns.
- Network profiles (`gold_hourly_demand`), origin volumes (`gold_origin_demand`)
  and the gravity coefficient still use means: they are totals with little
  spread between similar days, or a ratio of volumes.
