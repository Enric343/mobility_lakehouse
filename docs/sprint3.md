# Sprint 3 analysis guide

Gold is built for an inclusive window of loaded days, at three levels:
districts, municipalities and GAU. The DAG uses the sample week, 6–12 March
2023; every step also takes a start and end date. Open
`data/reports/<start>_<end>/index.html` (for the sample week
`data/reports/2023-03-06_2023-03-12/`) for the results and maps. The report is
self-contained and uses the MITMA zone polygons stored in Silver.

## BQ1 · Typical mobility day (`silver_to_gold.py`)

1. **Levels.** The temp table `zone_levels` lists each Spanish district once
   per level with the zone that contains it, so a join groups district trips
   into municipalities or GAU. Foreign zones and `externo` are left out there,
   so Gold covers trips within Spain only ([ADR 009](decisions/009-gold-spain-only.md)).
2. **Day labels.** Each day of each origin gets a calendar type (weekday,
   weekend, holiday) and a day-of-week pattern (`monday` … `sunday`, with
   holidays as their own `holiday` pattern). A regional holiday of the origin's
   community counts. Network profiles use a national holiday: a date observed
   by all 19 communities.
3. **Clusters.** k-means with two groups, per level, on each day's 24 hourly
   shares of trips (`cluster_days`, scikit-learn). Cluster 1 has the lower mean
   daily volume. MITMA publishes 23 hours on the spring daylight-saving day
   (no 02:00 on 2023-03-26); that hour counts as zero.
4. **Outputs**, for each pattern basis (calendar, day of week, cluster):
   - the OD × hour matrix (`gold_typical_day_patterns`): where and when;
   - the OD matrix of each time band (`gold_time_band_patterns`): where, for a
     period of the day;
   - the network hourly profile (`gold_hourly_demand`): when;
   - daily labels (`gold_day_assignments`) and average daily trips per origin
     (`gold_origin_demand`).
5. **Time bands** follow the weekday profile: `morning_peak` 07–09,
   `interpeak` 10–12, `midday_peak` 13–15 (the lunch trip home, the busiest hour),
   `evening_peak` 16–20 and `night` 21–06 ([ADR 010](decisions/010-typical-day-definition.md)).
6. **Mean, median and quartiles.** In the OD tables a day of the pattern
   without a published flow counts as zero, and each row has the mean, median
   and quartiles over `pattern_days`. OD flows have a long tail, so the median
   is the typical value ([ADR 006](decisions/006-medians-for-skewed-measures.md)).
   Use one pattern basis per query: the three describe the same trips.
7. **Scale.** The OD trips are aggregated one group of origins at a time
   (`hash(origin) % buckets`), so a long window does not need the full OD
   table in memory.

The report shows the network curves and tables once (they are the same at the
three levels), then per level: the share of trips inside the origin zone, the
largest weekday flows and a map of the weekend change in trips leaving each zone.

The step also builds `gold_overnight_presence` (people staying overnight versus
residents per district and night), a starting point for BQ3.

## BQ2 · Gravity model and gaps (`gravity_model.py`)

The model is a hypothesis: a zone sends more trips the more people and income
it has, attracts more the more businesses it has, and trips fall with distance
([ADR 011](decisions/011-log-linear-gravity-model.md)). It is fitted separately
at each level ([ADR 013](decisions/013-gravity-three-levels.md)).

1. **Masses** (`zone_masses`). Population sums the districts; income per person
   is their population-weighted mean. Businesses come from DIRCE per
   municipality: a GAU sums its municipalities, and a district gets its
   municipality's count multiplied by its share of the population.
2. **Pairs** (`candidate_pairs`). Directed pairs of different zones with
   positive origin population and income and destination businesses.
   Distances are great-circle kilometres between centroids, transformed from
   EPSG:3042. A pair's actual volume is its mean daily trips over every day of
   the window.
3. **Fit** (`fit`). `ln T = ln k + α·ln P_o + δ·ln Y_o + β·ln E_d − γ·ln d` by
   least squares (numpy) on the pairs with a published flow. Pairs never
   published stay out: `ln 0` is undefined and MITMA hides small flows.
4. **Calibration.** `ln k` is moved to the 75th percentile of the residuals.
   The estimate is the volume of a pair as well connected as the best quarter,
   with the same masses and distance. A ratio below 1 is a shortfall.
5. **Ranking** (`gaps_and_ranking`). Each origin's `service_ratio` is the
   median ratio of its published pairs. Pair volumes follow a power law, so a
   ratio of summed trips would be set by the few largest flows. Pair coverage
   is the share of eligible destinations with a published flow.
6. **Test case.** The report checks the model on the Cantabrian coast
   (municipalities): Bilbao against Santander, Oviedo and Gijón along the
   mountains, and Pamplona and Vitoria-Gasteiz to the south.

The maps and ratios point to where to investigate. Censoring, business counts
(estimated for districts) and centroid distances all influence a ratio, so
attributing a gap to transport infrastructure needs evidence from the network
itself.

## Follow the work in the repository

| Step | Code |
|---|---|
| Run the steps in order | `dags/mobility_sprint3.py` |
| Typical day: SQL, k-means, checks and commit | `scripts/silver_to_gold.py` |
| Gravity model: masses, pairs, fit, ranking, checks and commit | `scripts/gravity_model.py` |
| Read Gold and draw the charts and maps | `scripts/render_report.py` |

[Run the pipeline](runbook.md#run-sprint-3) · [Gold table cards](tables/README.md#gold) · [Verification](progress.md)
