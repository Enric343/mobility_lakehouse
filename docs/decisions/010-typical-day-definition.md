# 010. Typical day: day-of-week patterns, time bands and both axes

Since [012](012-python-step-scripts.md) the rules are in `scripts/silver_to_gold.py` (`calendar_rules`, `cluster_days`).

## Context and problem

In the design review the professor asked how a typical day is defined. A
classifier would use the day of the week (a Monday differs from a Friday) and
whether the day is a holiday. He also pointed out that mobility has two axes,
where people travel (origin–destination pairs) and when (hours), and that
planners usually summarise the day in peak and interpeak periods. Gold only
grouped days by calendar type (weekday, weekend, holiday) and by k-means
cluster, and only per hour.

## Decision

- **Day of the week.** A third pattern basis, `day_of_week`, groups days by
  `monday` … `sunday`. A holiday is its own `holiday` pattern, whatever weekday
  it falls on. OD tables use the holidays of the origin's community; network
  profiles use national holidays.
- **Both axes.** Gold keeps the full OD × hour tensor (`gold_typical_day_patterns`)
  for the spatial and temporal axes together, the network hourly profiles
  (`gold_hourly_demand`) for the temporal axis, and an OD matrix per time band
  (`gold_time_band_patterns`) for the spatial axis at a fixed period of the day.
- **Time bands.** Taken from the weekday network profile of the sample week:
  `morning_peak` 07–09, `interpeak` 10–12, `midday_peak` 13–15 (the lunch trip
  home, the highest hour of the day), `evening_peak` 16–20 and `night` 21–06.
- **Missing rows.** MITMA does not publish small flows. In the typical-day
  tables a day of the pattern without a published flow counts as zero
  (ADR 006), because the question is how much moves, and leaving the day out
  would inflate the median of rare pairs.

## Alternatives considered

- **Only calendar type and clusters.** They mix Monday with Friday, which have
  different evening profiles.
- **Choose one axis.** Dropping the hourly tensor loses the when; dropping the
  band matrices makes every spatial question sum 24 hours by hand.
- **Three classic bands (AM peak, PM peak, interpeak).** They miss the Spanish
  lunch peak, which is the largest in the data.
- **Missing days ignored.** The mean and median of a pair seen once would be its
  single published value.

## Reasons for the decision

- Day of week and holiday are the features the professor named, and they are
  cheap to derive from the date and `silver_holidays`.
- Precomputed band matrices answer "which pairs carry the peak" quickly, which
  is what the polygon analysis at the end of the course needs.

## Trade-offs and consequences

- Gold OD storage grows: three pattern bases instead of two, plus the band
  table. A short window gives `day_of_week` patterns of one day each; the basis is
  meant for windows of several weeks.
- The bands are fixed in `sql/silver_to_gold/day_type.sql`. If a longer window
  shows different peaks, change them there and record it in a new ADR.
- Treating unpublished days as zero underestimates small flows below the MITMA
  threshold; `observed_days` shows how many days were published.

Builds on [003](003-sample-gold-analysis.md) and [006](006-medians-for-skewed-measures.md).
