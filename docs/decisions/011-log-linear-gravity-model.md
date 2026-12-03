# 011. Log-linear gravity model calibrated on well-connected pairs

Since [012](012-python-step-scripts.md) the fit is in `scripts/gravity_model.py`. Extended to the three zoning levels by [013](013-gravity-three-levels.md).

## Context and problem

BQ2 asks where transport infrastructure falls short. The Sprint 3 model fixed
the exponents (`population × businesses / distance²`) and fitted only `k` as a
ratio of sums, so a single large flow could set the scale for every pair. The
professor framed the model as a hypothesis: zones generate more trips the more
people and income they have and the closer they are. He asked us to fit it in
logarithms, decide whether `k` is one value or depends on zone metrics, calibrate
it on flows where infrastructure works, and read the shortfall elsewhere as a gap.

## Decision

- Fit by least squares, on municipality pairs with a published flow:
  `ln T = ln k + α·ln P_o + δ·ln Y_o + β·ln E_d − γ·ln d`.
  - `T`: mean daily trips over every day of the window.
  - `P_o`: origin population.
  - `Y_o`: origin mean income per person, the population-weighted mean of the
    INE district values.
  - `E_d`: destination businesses (DIRCE).
  - `d`: great-circle distance between centroids.
- **One `k` for the whole country.** The masses, income included, already let
  the expected volume depend on each zone. No land-use data is loaded, so `k`
  does not depend on it.
- **Calibrate on well-connected pairs.** The elasticities come from all
  published pairs; `ln k` is then moved to the 75th percentile of the
  residuals. An estimate is the volume of a pair as well served as the best
  quarter with the same masses and distance. A ratio below 1 is a shortfall.
- **Pairs never published** stay out of the fit and of the ratios: `ln 0` is
  undefined and MITMA hides small flows. They keep an estimate.
- **Origin ranking by the median pair ratio.** A ratio of summed trips is set
  by the few largest flows, which sit above the estimate; in the sample week
  only 29 of 2,562 origins fell below 1 that way.
- **Test case.** The report compares Bilbao with Santander, Oviedo and Gijón
  along the mountainous coast and with Pamplona and Vitoria-Gasteiz to the
  south.

## Alternatives considered

- **Fixed exponents (Sprint 3).** Simple, but the distance decay and the effect
  of each mass were assumed, not measured.
- **Least-squares constant (residual median).** Measures deviation from the
  average pair, which mixes well and badly served pairs in the reference.
- **Fit only on pairs chosen as well served beforehand.** There is no
  independent list of well-served pairs to choose from.
- **`k` per province or as a function of land use.** Province effects would
  absorb the regional gaps we want to find; land use needs a new source.
- **Poisson regression with zeros.** Uses unpublished pairs, but zeros there
  mean "below the publication threshold", not "no trips".

## Reasons for the decision

- Logarithms turn the multiplicative hypothesis into a linear fit whose
  coefficients are elasticities that can be read and compared.
- The quantile calibration is one number that follows the professor's idea of
  a reference "when infrastructure is good" and is easy to change.

## Trade-offs and consequences

- The 75th percentile is a modelling choice (`CALIBRATION_QUANTILE` in
  `scripts/lakehouse/gravity.py`). By construction a quarter of the published
  pairs sit at or above the estimate.
- Volumes are daily means, so windows of different length are comparable. The
  Gold gravity columns are renamed to `*_daily_trips` and the calibration table
  stores the coefficients.
- A low ratio is a candidate gap. Geography, publication censoring and the
  centroid distance can also lower it, so a gap still needs evidence from the
  transport network.

Supersedes the gravity fit of [003](003-sample-gold-analysis.md) (one coefficient matched by volume).
