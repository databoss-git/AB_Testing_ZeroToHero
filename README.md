# One-page checkout A/B test: an end-to-end analysis project

> **Northvale Home is fictional and the data is simulated.** The project demonstrates a realistic experiment workflow, including allocation diagnostics, repeated peeking, a suspicious-session heuristic, revenue outliers, device imbalance, and a decision memo.

## Project structure

```text
generator/make_data.py              seeded synthetic-data generator
data/                               immutable analysis inputs
src/abtools.py                      validated statistical helpers
src/data_validation.py              input contracts and integrity checks
src/make_memo.py                    memo builder (facts.json is the sole numeric source)
notebooks/checkout_ab_test.py        canonical notebook source (Jupytext percent)
notebooks/checkout_ab_test.ipynb     paired, executable notebook
outputs/facts.json                  machine-readable analysis facts
outputs/charts.json                 chart data
outputs/run_manifest.json           input/source hashes and runtime provenance
outputs/experiment_design_specification.json
memo.md                             generated decision memo
tests/                              unit tests for statistical and data-validation helpers
scripts/validate_outputs.py          end-to-end artifact/provenance checks
audit/baseline/                     immutable reference snapshots, if supplied
```

## Environment setup

Use Python 3.10+ (the project was verified on Python 3.13) and install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

For Conda, activate the desired environment first, then run the same `pip install` command.

## Run the analysis safely

The checked-in CSVs are the analysis inputs. **Do not run the generator unless you intentionally want to replace them.** The generator refuses to overwrite existing files by default; `--force` is required for destructive regeneration.

The `.py` file is the canonical notebook source. Rebuild the paired `.ipynb` from it before executing, so an older notebook cannot silently regenerate stale outputs:

```bash
jupytext --to ipynb --output notebooks/checkout_ab_test.ipynb notebooks/checkout_ab_test.py
jupyter nbconvert --to notebook --execute --inplace \
  --ExecutePreprocessor.kernel_name=python3 \
  --ExecutePreprocessor.timeout=600 \
  notebooks/checkout_ab_test.ipynb
python src/make_memo.py
python scripts/validate_outputs.py
pytest -q
```

Run from the project root. The notebook validates source tables before analysis and writes JSON artifacts atomically. `run_manifest.json` records the analysis source hash, input CSV hashes, row counts, runtime versions, and random seeds. The output validator checks those hashes and verifies that any supplied baseline data hashes still match.

## Regenerate synthetic data (destructive)

Only do this when intentionally creating a new dataset. Existing CSVs are protected unless `--force` is explicitly passed:

```bash
python generator/make_data.py --force
```

After regeneration, rerun the full analysis workflow. The regenerated data will no longer match a previously captured baseline hash unless the baseline is deliberately refreshed as a separate, reviewed action.

## Key findings

- Observed-extract conversion increased from 46.7% to 51.3%
  (+4.59 percentage points).
- Device allocation was materially imbalanced, limiting
  interpretation of the pooled conversion result.
- The capped revenue-per-starter guardrail was not met
  on either desktop or mobile.
- Payment failures increased by 3.05 percentage points.
- Order-level add-on attach rate declined sharply in treatment.
- Recommendation: do not ship; run a balanced confirmatory
  experiment with pre-specified guardrails and stopping rules.

See [the decision memo](memo.md) for the full analysis.

## Statistical interpretation notes

- The primary conversion analysis retains every checkout starter present in the supplied experiment extract. Upstream CAPTCHA-filtered records are not present in the source data, so this extract cannot reconstruct a pre-filter assignment population.
- The fast-checkout/payment-attempt rule is a suspicious-session heuristic, not verified bot or fraud ground truth. Filtering is sensitivity analysis only.
- Device-specific and pooled conversion estimates use a pooled two-proportion z-test p-value and an unpooled Wald confidence interval. Read them with the SRM and device-mix diagnostics.
- Capped revenue-per-starter intervals use a percentile bootstrap. The lower confidence-bound guardrail is a decision criterion, not proof of safety.
- AOV is buyer-level; add-on attach is order-level. Neither replaces revenue per checkout starter.
- Historical device weighting and heuristic filtering are sensitivity analyses, not substitutes for a balanced confirmatory experiment.
- The experiment design specification is retrospective documentation, not evidence of a timestamped pre-launch preregistration.

## Further reading

- Kohavi, Tang & Xu (2020), *Trustworthy Online Controlled Experiments*, Cambridge University Press.
- Crook, Frasca, Kohavi & Longbotham (2009), *Seven Pitfalls to Avoid when Running Controlled Experiments on the Web*, KDD.
- Fabijan et al. (2019), *Diagnosing Sample Ratio Mismatch in Online Controlled Experiments*, KDD.
- Evan Miller (2010), [How Not To Run an A/B Test](https://www.evanmiller.org/how-not-to-run-an-ab-test.html).
- Johari, Pekelis & Walsh, [Always Valid Inference: Bringing Sequential Analysis to A/B Testing](https://arxiv.org/abs/1512.04922).
- Yelp Engineering (2021), [Analyzing Experiments with Changing Cohort Allocations](https://engineeringblog.yelp.com/2021/07/analyzing-experiments-with-changing-cohort-allocations.html).
