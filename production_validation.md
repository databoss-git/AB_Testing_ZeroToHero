# Production-readiness validation report



**Validation date:** 2026-12-22

**Project:** Northvale Home one-page checkout A/B test

**Dataset:** supplied synthetic CSV snapshot; not regenerated



## Work completed



- Rebuilt `notebooks/checkout_ab_test.ipynb` from canonical `notebooks/checkout_ab_test.py` and added paired Jupytext metadata.

- Re-executed all 47 notebook cells successfully. No code cell was left unexecuted and no cell emitted an execution error.

- Added input contracts in `src/data_validation.py` for required fields, nulls, unique starter/order identities, one-order-per-starter unit of analysis, order-to-starter referential integrity, timestamp ordering, valid device/variant values, payment counters, and reconciled order values.

- Added parameter and sample validation to statistical helpers in `src/abtools.py`.

- Added atomic writes for generated JSON and memo artifacts.

- Added `outputs/run_manifest.json` with source/module/input SHA-256 hashes, runtime versions, row counts, and random seeds.

- Hardened memo generation so it refuses to consume facts from a stale source/module/input snapshot.

- Added a validator that checks artifact presence, source/notebook cell parity, executed notebook status, manifest hashes, and the preserved dataset baseline.

- Added 18 unit tests covering statistical helper behavior and data contracts.

- Protected the data generator against accidental overwrite; `--force` is now required to replace existing CSVs.

- Removed the stale `outputs/preregistration.json` output. The retrospective `experiment_design_specification.json` is the current artifact; the original baseline snapshot remains preserved under `audit/baseline/`.



## Validation results



| Check | Result |

|---|---|

| Python compilation | PASS |

| Notebook execution | PASS — 47 cells, no errors |

| Generated facts | PASS — 254 keys |

| Generated charts | PASS — 6 chart datasets |

| Artifact/provenance/baseline validator | PASS |

| Unit tests | PASS — 18 passed |

| Deterministic facts/charts/memo on repeat run | PASS — identical hashes |

| Generator overwrite protection | PASS — refused overwrite; CSV hashes unchanged |

| Supplied data hashes vs `audit/baseline/data.sha256` | PASS — all 4 CSVs match |



## Decision-relevant findings



- Observed-extract conversion: 46.7% control vs 51.3% treatment; +4.59 percentage points.

- Device-level observed-extract contrasts: desktop +3.97 pp; mobile −0.91 pp.

- Historical-device-weighted sensitivity estimate: +1.02 pp (95% CI −0.04 to +2.09 pp).

- Capped revenue-per-starter guardrail: not met on desktop or mobile.

- Share of starters with at least one payment failure: +3.05 pp treatment-control.

- Desktop observed allocation SRM: week 2 p = 1.48e-09; cumulative alert first crossed on 2026-11-05.

- A/A simulation: 5.15% final-only false-positive rate vs 21.05% with daily unadjusted peeking.



**Recommendation:** Do not ship based on this experiment. Run a confirmatory experiment with balanced allocation by device, complete assignment logging, explicit payment-failure criteria, and a timestamped pre-launch analysis plan.



## Material limitation



The supplied experiment extract does not contain sessions removed by the upstream CAPTCHA process. Therefore the available-record analysis cannot reconstruct the complete randomized assignment population. The notebook retains all records it receives, but the historical `itt_*` fact-key prefix must not be interpreted as proof of a full-population ITT estimate. Observed SRM may reflect post-assignment filtering or ingestion loss as well as assignment-system problems.



## Environment note



Notebook execution and all project tests passed in the validation environment. `pip check` reported one unrelated pre-existing environment conflict: installed `moviepy 2.2.1` requires `pillow<12`, while the environment has `pillow 12.3.0`. Pillow/moviepy are not project dependencies and this conflict did not affect the analysis, notebook execution, or tests.
