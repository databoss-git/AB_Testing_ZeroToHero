# Decision Memo: one-page checkout experiment

**Test window:** 27 October–9 November 2026
**Population:** 36,419 recorded checkout starters
(22,008 control; 14,411 treatment)
**Data:** Simulated dataset for the fictional company Northvale Home.

## Recommendation

**Do not ship the one-page checkout on the strength of this experiment.**
The overall observed-extract conversion contrast is positive, but the allocation mix
differed materially by device. The revenue-per-starter guardrail was not met on either device.
Run a confirmatory experiment with balanced allocation by device before
making a rollout decision.

## Primary outcome: checkout completion (observed-extract analysis)

Across all recorded starters, completion moved from
**46.7%** in control to **51.3%**
in treatment: **+4.59 pp**
(95% Wald CI +3.54 pp to +5.64 pp;
pooled two-proportion z-test p=9.721e-18).

This contrast uses every checkout starter present in the supplied experiment
extract. The source data omits sessions removed by the upstream CAPTCHA
process, so the complete randomized assignment population cannot be
reconstructed. The notebook's historical `itt_*` fact-key prefix therefore
means all rows in this extract; it does not establish full-population ITT.

This is an unadjusted pooled contrast for the observed extract. Because device
composition differs between arms, it should not be interpreted as a
device-standardized causal effect. Read it alongside device-specific estimates
and allocation diagnostics below.

## Allocation and device results

Desktop represented **32.8%** of control
starters versus **54.6%** of treatment
starters. Since desktop and mobile have different baseline conversion rates,
this imbalance limits how confidently the pooled result can be generalized
to a balanced rollout.

- **Desktop observed-extract completion:** 55.5% to
  59.5%; +3.97 pp (95% CI +2.39 pp to +5.54 pp).
- **Mobile observed-extract completion:** 42.5% to
  41.6%; -0.91 pp (95% CI -2.34 pp to +0.53 pp).
- **Historical-device-weighted sensitivity estimate:**
  +1.02 pp
  (95% CI -0.04 pp to
  +2.09 pp).
  This is supplementary sensitivity analysis, not the primary observed-extract
  result or a replacement for a properly balanced experiment.

The desktop allocation diagnostic first crossed the notebook's cumulative
SRM alert threshold on **2026-11-05**. The planned desktop
split was 50/50 in both weeks. Observed-allocation SRM p-values were
0.1955 in week 1 and
1.476e-09 in week 2.

The SRM result identifies a mismatch in observed arm counts against the
planned allocation. It does not prove that the assignment service failed:
post-assignment CAPTCHA filtering or ingestion loss can also change observed
counts. A non-significant filtered-sample check would not establish that the
underlying assignment or measurement process had been repaired.

## Revenue and commercial guardrails

Revenue per checkout starter (RPV) uses revenue capped at the historical
buyer-revenue 99.5th percentile (**$735**).

The documented guardrail criterion requires the lower 95% CI bound for
treatment-minus-control RPV to be greater than **−3% of control capped RPV**.

| Device | Control capped RPV | Treatment capped RPV | Difference (95% CI) | Guardrail |
|---|---:|---:|---:|---|
| Desktop | $80.38 | $73.74 | -$6.65 (95% CI -$9.97 to -$3.20) | not met |
| Mobile | $51.23 | $46.01 | -$5.22 (95% CI -$7.65 to -$2.80) | not met |

The −3% guardrail margins are
-$2.41 for desktop and
-$1.54 for mobile.
These are observed-extract arm estimates using 2,000-replicate percentile
bootstrap intervals; heuristic-filtered RPV results are sensitivity analyses
only. A passing
confidence-interval rule is not proof of no commercial harm.

AOV is calculated among purchasers, so it is a buyer-level diagnostic,
not a per-starter guardrail. AOV relative change was
-19.7% on desktop and
-8.0% on mobile.

Order-level add-on attach (share of recorded orders with an add-on) moved from
18.6% to
2.8% on desktop, and from
19.7% to
2.4% on mobile.

## Payment safety and suspicious-session sensitivity

The share of starters with at least one payment failure was
**26.2%** in control and
**29.3%** in treatment:
+3.05 pp
(95% Wald CI +2.11 pp to
+4.00 pp).

No numerical payment-failure acceptance threshold was specified.
This result is therefore descriptive and is not labeled pass or fail.

A session heuristic flagged
90 control and
771 treatment starters.
It is a **suspicious-session heuristic**, not a verified bot, fraud,
or card-testing label.

The historical dataset's heuristic flag rate was
0.01%. However, historical records
had already passed through the prior CAPTCHA process. This rate cannot
estimate the false-positive rate among all genuine users.

Removing flagged sessions is sensitivity analysis only. The primary
analysis retains all recorded starters in the supplied extract; it cannot
restore upstream CAPTCHA-filtered records that are absent from the data.

## Statistical monitoring and limitations

- In the A/A simulation, final-only testing produced a
  4.3% false-positive rate, compared with
  21.4% when checking daily and stopping at
  the first nominally significant result. Avoid early ship decisions
  based on repeated unadjusted peeks.
- Week two is a continuation of this experiment, not an independent
  replication.
- Approximate daily RPV scaling is descriptive, based on observed average
  daily starters; it is not a causal forecast.
  - Desktop: -$7,169
    per day (95% CI
    -$10,748 to
    -$3,450).
  - Mobile: -$7,952
    per day (95% CI
    -$11,653 to
    -$4,265).
- The experiment design specification was generated during analysis.
  It is **not evidence of a timestamped, pre-launch preregistration**.

## Next experiment

1. Allocate 50/50 within desktop and mobile from the start. Document any
   safety ramp and define in advance whether ramp-period data are included.
2. Timestamp the experiment plan before launch: primary metric, guardrails,
   segments, sample size, duration, stopping rule, and analysis method.
3. Keep ITT as the primary analysis. Treat post-assignment heuristic filtering
   and historical reweighting as labeled sensitivity analyses.
4. Retain the revenue-per-starter guardrail. Set an explicit payment-failure
   alert threshold with Product and Payments. Size the test for the commercial
   metric: approximately **44,115 starters per
   group** for a 3% change under the historical-RPV calculation.
5. Re-test the revised checkout before rollout. Do not infer that a
   desktop-only launch is safe from conversion lift alone.
