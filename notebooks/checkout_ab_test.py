# ---
# jupyter:
#   jupytext:
#     formats: ipynb,py:percent
#     text_representation:
#       extension: .py
#       format_name: percent
#       format_version: '1.3'
#       jupytext_version: 1.19.8
#   kernelspec:
#     display_name: Python 3 (ipykernel)
#     language: python
#     name: python3
# ---

# %% [markdown]
# # Northvale Home: one-page checkout A/B test
#
# > **The company is fictional and the data is simulated, but every problem in
# > it is one you will meet on the job.**
#
# **The ask (Dana, Product Manager, Oct 20):** "We built a one-page checkout.
# It's faster. Can you run a test and tell us if it's better?"
#
# "Better" is not a metric, so before touching data we turn the ask into a
# problem statement (see Chapter 1 below).

# %%
import json
import hashlib
import math
import os
import platform
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd


def find_project_root(start=None):
    """Find the repository root from the notebook kernel's working directory."""
    current = Path(start or Path.cwd()).resolve()
    candidates = (current, *current.parents)
    for candidate in candidates:
        if (candidate / "data").is_dir() and (candidate / "src" / "abtools.py").is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate project root (expected data/ and src/abtools.py). "
        "Start Jupyter from the project directory or one of its subdirectories."
    )


ROOT = find_project_root()
sys.path.insert(0, str(ROOT / "src"))
import abtools as ab  # noqa: E402
from data_validation import validate_data  # noqa: E402

DATA, OUT = ROOT / "data", ROOT / "outputs"
OUT.mkdir(parents=True, exist_ok=True)
FACTS, CHARTS = {}, {}


def atomic_write_text(path, content):
    """Write a complete file atomically to avoid partially written artifacts."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def write_json(path, payload):
    atomic_write_text(path, json.dumps(payload, indent=2, allow_nan=False) + "\n")


def fact(key, value, nd=4):
    """Store a JSON-safe, finite fact; round only at the reporting boundary."""
    if isinstance(value, (float, np.floating)):
        if not math.isfinite(float(value)):
            raise ValueError(f"Fact {key!r} is not finite: {value!r}")
        value = float(value) if nd is None else round(float(value), nd)
    elif isinstance(value, (np.integer,)):
        value = int(value)
    elif isinstance(value, np.bool_):
        value = bool(value)
    elif isinstance(value, pd.Timestamp):
        value = value.isoformat()
    if not isinstance(value, (str, int, float, bool, type(None))):
        raise TypeError(f"Fact {key!r} has unsupported type: {type(value).__name__}")
    FACTS[key] = value
    return value


def load(prefix):
    starts_path = DATA / f"{prefix}_checkout_starts.csv"
    orders_path = DATA / f"{prefix}_orders.csv"
    if not starts_path.is_file() or not orders_path.is_file():
        raise FileNotFoundError(f"Missing {prefix} input CSV(s) under {DATA}")
    starts = pd.read_csv(starts_path, parse_dates=["ts"])
    orders = pd.read_csv(orders_path, parse_dates=["ts"])
    validate_data(starts, orders, prefix)
    revenue = orders.groupby("user_id")["total_value"].sum()
    starts["converted"] = starts["user_id"].isin(orders["user_id"]).astype(int)
    starts["revenue"] = starts["user_id"].map(revenue).fillna(0.0)
    starts["date"] = starts["ts"].dt.normalize()
    return starts, orders


hist, hist_orders = load("history")
exp, exp_orders = load("experiment")
print(len(hist), "history checkout starts |", len(exp), "experiment checkout starts")

# %% [markdown]
# ## Chapter 1: Brief
#
# Questions we asked Dana and Leo (Finance) before designing anything:
# * Who is in the test? -> everyone who **starts checkout** (that's where the change is).
# * What does "better" mean? -> Dana: more people finish checkout. Leo: more money per visitor.
# * Is anything allowed to get worse? -> no drop in revenue per visitor, no rise in payment failures.
# * When do we need an answer? -> before the **Nov 14 code freeze** (Black Friday is Nov 27).
#
# **Problem statement:** Does the one-page checkout increase the share of
# checkout starters who place an order, without lowering revenue per checkout
# starter or raising payment failures, so we can decide before Nov 14?

# %% [markdown]
# ## Chapter 2: Design (using the last 30 days of the old checkout)

# %%
base = hist.groupby("device")["converted"].mean()
fact("hist_days", int(hist["date"].nunique()))
fact("hist_daily_starts", hist.groupby("date").size().mean(), 0)
fact("hist_conv_all", hist["converted"].mean())
fact("hist_conv_desktop", base["desktop"])
fact("hist_conv_mobile", base["mobile"])
fact("hist_mobile_share", (hist["device"] == "mobile").mean())
buyers = hist[hist["converted"] == 1]
fact("hist_aov", hist_orders["total_value"].mean(), 2)
fact("hist_rpv", hist["revenue"].mean(), 2)
fact("hist_addon_attach", (hist_orders["addon_value"] > 0).mean())
print(pd.Series(FACTS))

# %% [markdown]
# **Metrics (agreed with Dana and Leo):**
# * Primary: checkout completion rate = orders / checkout starters (per user).
# * Guardrail: revenue per checkout starter (RPV), using historical p99.5
#   per-user revenue cap to limit whale sensitivity.
# * Diagnostic: average order value (AOV) among buyers.
# * Payment safety metric: share of checkout starters with at least one
#   payment failure (`payment_failures >= 1`).
# * No numerical payment-failure tolerance was specified in this simulation;
#   results are diagnostic and cannot be declared pass/fail against a threshold.
#
# **Sample size.** How many users per group to detect a +2 point lift in completion?

# %%
p0 = FACTS["hist_conv_all"]
n_needed = ab.sample_size_per_group(p0, 0.02)
fact("mde_abs", 0.02)
fact("n_per_group", n_needed)

# Cap is estimated from historical buyers, then applied to every starter.
# Non-buyers remain at zero revenue.
cap = float(np.quantile(buyers["revenue"], 0.995))
hist["revenue_capped"] = hist["revenue"].clip(upper=cap)
fact("revenue_cap", cap, 2)

# Estimate sample size for a 3% change in capped RPV.
# This aligns sizing with the capped RPV guardrail used later.
from statsmodels.stats.power import TTestIndPower  # noqa: E402
rpv_sd = hist["revenue_capped"].std()
rpv_mean = hist["revenue_capped"].mean()
n_rpv = int(np.ceil(TTestIndPower().solve_power(effect_size=0.03 * rpv_mean / rpv_sd,
                                                 alpha=0.05, power=0.8)))
fact("n_per_group_rpv_3pct", n_rpv)
fact("hist_rpv_capped_mean", rpv_mean, 2)
fact("hist_rpv_capped_sd", rpv_sd, 2)
print(n_needed, "users per group for +2pts completion |", n_rpv, "for a 3% RPV change")

# %% [markdown]
# **Ramp plan (Priya, engineering):** desktop 50/50 from day 1. Mobile starts at
# 10% treatment for week 1 (safety), then 50/50. Duration: 14 days (two full
# weekly cycles), Oct 27 - Nov 9.
#
# **Experiment design specification.**
#
# This artifact documents the simulated design assumptions during analysis.
# It is not evidence of a timestamped, pre-launch preregistration.

# %%
design_spec = {
    "artifact_status": (
        "retrospective documentation of simulated design assumptions; "
        "not evidence of a pre-launch preregistration"
    ),
    "primary_metric": "checkout completion rate (orders / checkout starters, per user)",
    "revenue_guardrail": (
        "capped revenue per checkout starter; per device, the 95% CI lower "
        "bound of treatment-control difference must exceed -3% of control RPV"
    ),
    "diagnostic_metrics": [
        "average order value among buyers",
        "share of checkout starters with >=1 payment failure "
        "(payment_failures >= 1)"
    ],
    "payment_failure_threshold": (
        "not specified; report estimates and confidence intervals without "
        "retrospective pass/fail classification"
    ),
    "alpha": 0.05, "power": 0.8, "mde_abs": 0.02,
    "duration": "14 days, 2026-10-27 to 2026-11-09, no early stopping",
    "segments_declared": ["device"],
    "allocation": {
        "desktop": "50/50 all days",
        "mobile": "10% treatment days 1-7, 50% days 8-14"
    },
    "revenue_cap": (
        f"per-starter revenue capped at {cap:.2f} "
        "(99.5th percentile of historical buyer revenue)"
    ),
    "srm_alert": "chi-square p < 0.001 against the planned allocation",
}
write_json(OUT / "experiment_design_specification.json", design_spec)
design_spec

# %% [markdown]
# ## Chapter 3: Launch and health checks (SRM)
#
# First thing every morning: is the split what we planned? A naive check
# against 50/50 overall:

# %%
counts = exp.groupby("variant").size()
chi2, p = ab.srm_test(counts[["control", "treatment"]], [0.5, 0.5])
fact("n_control_raw", counts["control"]); fact("n_treatment_raw", counts["treatment"])
fact("srm_naive_p", p, 12)
print(counts.to_dict(), "p =", p)

# %% [markdown]
# Alarm! ...but wait: the plan was never 50/50 overall, because of the mobile
# ramp. The SRM test must use the **planned** split for each segment and period.

# %%
exp["week"] = np.where(exp["date"] < pd.Timestamp("2026-11-03"), 1, 2)
plan = {("desktop", 1): 0.5, ("desktop", 2): 0.5, ("mobile", 1): 0.1, ("mobile", 2): 0.5}
rows = []
for (dev, wk), g in exp.groupby(["device", "week"]):
    c = g["variant"].value_counts()
    sh = plan[(dev, wk)]
    _, p = ab.srm_test([c.get("control", 0), c.get("treatment", 0)], [1 - sh, sh])
    rows.append(dict(device=dev, week=wk, control=c.get("control", 0),
                     treatment=c.get("treatment", 0), planned_t=sh,
                     observed_t=c.get("treatment", 0) / len(g), p=p))
srm_seg = pd.DataFrame(rows)
for r in srm_seg.itertuples():
    fact(f"srm_{r.device}_w{r.week}_p", r.p, 12)
    fact(f"srm_{r.device}_w{r.week}_obs_t", r.observed_t)
srm_seg

# %% [markdown]
# Desktop is broken in **both** weeks... day by day, when did it start?

# %%
dd = exp[exp["device"] == "desktop"].groupby(["date", "variant"]).size().unstack()
dd["treat_share"] = dd["treatment"] / (dd["control"] + dd["treatment"])
cum = dd[["control", "treatment"]].cumsum()
dd["cum_srm_p"] = [ab.srm_test([r.control, r.treatment], [0.5, 0.5])[1] for r in cum.itertuples()]
first_bad = dd[dd["cum_srm_p"] < 0.001].index.min()
fact("desktop_treat_share_before_nov1", dd.loc[:"2026-10-31", "treat_share"].mean())
fact("desktop_treat_share_from_nov1", dd.loc["2026-11-01":, "treat_share"].mean())
fact("srm_first_bad_day", str(first_bad.date()))
CHARTS["desktop_daily_split"] = dd.reset_index().assign(
    date=lambda d: d["date"].dt.strftime("%Y-%m-%d")).to_dict("records")
dd

# %% [markdown]
# ## Chapter 4: The peek (Marcus, VP Growth, day 3)
#
# "It's up 9%! Can we ship it today?"

# %%
d3 = exp[exp["date"] <= pd.Timestamp("2026-10-29")]
g = d3.groupby("variant")["converted"].agg(["sum", "size"])
peek = ab.two_prop_test(g.loc["control", "sum"], g.loc["control", "size"],
                        g.loc["treatment", "sum"], g.loc["treatment", "size"])
for k in ("p_c", "p_t", "diff", "rel_lift", "p_value"):
    fact(f"peek_d3_{k}", peek[k], 8)
peek

# %% [markdown]
# Two problems with that number:
# 1. **Peeking.** Checking every day and stopping at the first p < 0.05 makes
#    false winners far more common than 5%. Proof: an A/A test (both groups see
#    the *same* page) simulated 2,000 times.

# %%
aa = ab.aa_peeking_sim(p=p0, n_per_day=1250, days=14, sims=2000)
fact("aa_fpr_final_only", aa["fpr_final_only"])
fact("aa_fpr_daily_peek", aa["fpr_daily_peek"])
CHARTS["aa_first_false_win_day"] = np.bincount(aa["first_false_win_day"], minlength=15)[1:].tolist()
print(f"look once at the end: {aa['fpr_final_only']:.1%} false winners | "
      f"look every day: {aa['fpr_daily_peek']:.1%}")

# %% [markdown]
# 2. On day 3 mobile was still at 10% treatment, so the treatment group was
#    mostly desktop users, who convert more anyway. (We come back to this in Chapter 7.)

# %%
mix = d3.groupby(["variant", "device"]).size().unstack()
mix = mix.div(mix.sum(axis=1), axis=0)
fact("peek_d3_desktop_share_control", mix.loc["control", "desktop"])
fact("peek_d3_desktop_share_treatment", mix.loc["treatment", "desktop"])
mix

# %% [markdown]
# ## Chapter 5: Data cleanup
# ### 5a. The desktop SRM: what changed on Nov 1?
# Guardrail check: payment failures per checkout starter, desktop, by day.

# %%
pf = (exp[exp["device"] == "desktop"].groupby(["date", "variant"])["payment_failures"]
      .mean().unstack())
fact("payfail_desktop_t_before", pf.loc[:"2026-10-31", "treatment"].mean(), 3)
fact("payfail_desktop_t_after", pf.loc["2026-11-01":, "treatment"].mean(), 3)
fact("payfail_desktop_c_after", pf.loc["2026-11-01":, "control"].mean(), 3)
CHARTS["payfail_desktop_daily"] = pf.reset_index().assign(
    date=lambda d: d["date"].dt.strftime("%Y-%m-%d")).to_dict("records")
pf

# %% [markdown]
# Look at the users behind it: very fast checkouts with many payment attempts.

# %%
fast = exp[(exp["checkout_seconds"] < 15)]
print(fast.groupby("variant")[["payment_attempts", "account_age_days"]].describe().T)
print(fast.groupby("variant")["ip_net"].value_counts().head(12))

# %% [markdown]
# Available fields support a suspicious-session heuristic, not a confirmed
# fraud or card-testing label. The rule is applied identically to both arms.
#
# Historical data has already passed through the old CAPTCHA pipeline.
# Its flag rate is descriptive only; it cannot estimate the false-positive
# rate among all genuine users.

# %%
def is_suspicious_session(df):
    return (df["checkout_seconds"] < 15) & (df["payment_attempts"] >= 3)


fact("suspicious_rule_hist_flag_rate", is_suspicious_session(hist).mean(), 6)
exp["is_suspicious_session"] = is_suspicious_session(exp)

suspicious_by = (
    exp[exp["is_suspicious_session"]]
    .groupby(["variant", "device"])
    .size()
    .unstack(fill_value=0)
)
fact(
    "suspicious_sessions_treatment",
    int((exp["is_suspicious_session"] & (exp.variant == "treatment")).sum()),
)
fact(
    "suspicious_sessions_control",
    int((exp["is_suspicious_session"] & (exp.variant == "control")).sum()),
)
fact(
    "suspicious_session_orders",
    int(exp.loc[exp["is_suspicious_session"], "converted"].sum()),
)
fact(
    "suspicious_session_order_aov",
    exp_orders[
        exp_orders.user_id.isin(
            exp.loc[exp.is_suspicious_session, "user_id"]
        )
    ]["total_value"].mean(),
    2,
)
suspicious_by

# Heuristic-filtered data is used only for sensitivity analysis.
# It is not a ground-truth human/bot classification and is not the primary
# recorded analysis population. The source extract does not include pre-filter
# CAPTCHA removals, so this cannot be a complete randomized-population ITT.
sensitivity_data = exp[~exp["is_suspicious_session"]].copy()


# Compare SRM diagnostics before and after heuristic filtering.
# A non-significant result after filtering does not prove randomization was fixed.
srm_rows = []
for population_name, population in (
    ("itt", exp),
    ("filtered_sensitivity", sensitivity_data),
):
    for (dev, wk), group in population.groupby(["device", "week"]):
        counts = group["variant"].value_counts()
        _, p_value = ab.srm_test(
            [counts.get("control", 0), counts.get("treatment", 0)],
            [1 - plan[(dev, wk)], plan[(dev, wk)]],
        )
        srm_rows.append(
            dict(population=population_name, device=dev, week=wk, p_value=p_value)
        )
        fact(f"srm_{population_name}_{dev}_w{wk}_p", p_value, None)

srm_table = pd.DataFrame(srm_rows)
srm_table

# %% [markdown]
# ### 5b. Revenue outlier and common cap
#
# The cap was estimated from historical buyer revenue and is applied
# consistently to every experiment arm. It is a robustness treatment for
# extreme order values, not a claim that large orders are invalid.

# %%
top = exp.sort_values("revenue", ascending=False).head(5)[
    ["user_id", "variant", "device", "date", "revenue"]
]
fact("whale_value", top.iloc[0]["revenue"], 2)
fact("whale_variant", top.iloc[0]["variant"])
fact(
    "whale_share_of_control_desktop_revenue",
    top.iloc[0]["revenue"]
    / exp[
        (exp.variant == "control") & (exp.device == "desktop")
    ]["revenue"].sum(),
)
exp["revenue_capped"] = exp["revenue"].clip(upper=cap)
sensitivity_data["revenue_capped"] = sensitivity_data["revenue"].clip(upper=cap)

CHARTS["revenue_buyers_hist"] = dict(
    zip(
        ["counts", "edges"],
        [
            x.tolist()
            for x in np.histogram(
                exp.loc[exp.converted == 1, "revenue"].clip(upper=1500),
                bins=60,
            )
        ],
    )
)
top

# %% [markdown]
# ## Chapter 6: Primary results (all records in the experiment extract)
#
# Every recorded checkout starter remains in the primary analysis. The source
# extract does not include sessions removed by upstream CAPTCHA filtering, so
# this is not a complete randomized-population intention-to-treat estimate.
# Heuristic-filtered results are sensitivity analysis only.

# %%
def conv_result(df, prefix):
    grouped = df.groupby("variant")["converted"].agg(["sum", "size"])
    result = ab.two_prop_test(
        grouped.loc["control", "sum"],
        grouped.loc["control", "size"],
        grouped.loc["treatment", "sum"],
        grouped.loc["treatment", "size"],
    )
    for key in ("p_c", "p_t", "diff", "rel_lift", "p_value", "ci_low", "ci_high"):
        fact(f"{prefix}_{key}", result[key], None if key == "p_value" else 8)
    fact(f"{prefix}_n_c", grouped.loc["control", "size"])
    fact(f"{prefix}_n_t", grouped.loc["treatment", "size"])
    return result


itt_all = conv_result(exp, "itt_all")
filtered_all = conv_result(sensitivity_data, "filtered_all")

pd.DataFrame(
    {"Observed extract (primary)": itt_all, "Filtered sensitivity": filtered_all}
).T[["p_c", "p_t", "diff", "rel_lift", "p_value", "ci_low", "ci_high"]]

# %% [markdown]
# ## Chapter 7: Device segments and robustness
#
# Device-level estimates are useful because the observed arm mix differs by
# device. They are observed-extract arm contrasts, not a substitute for a
# complete randomized-population analysis. Interpret subgroup p-values cautiously.

# %%
seg = {
    dev: conv_result(exp[exp.device == dev], f"itt_{dev}")
    for dev in ("desktop", "mobile")
}
filtered_seg = {
    dev: conv_result(
        sensitivity_data[sensitivity_data.device == dev],
        f"filtered_{dev}",
    )
    for dev in ("desktop", "mobile")
}

pd.DataFrame(
    {
        **{f"Observed extract {dev}": result for dev, result in seg.items()},
        **{f"Filtered {dev}": result for dev, result in filtered_seg.items()},
    }
).T[["p_c", "p_t", "diff", "ci_low", "ci_high", "p_value"]]

# Device composition is reported to make allocation imbalance visible.
mix_itt = exp.groupby(["variant", "device"]).size().unstack(fill_value=0)
mix_itt = mix_itt.div(mix_itt.sum(axis=1), axis=0)
fact("itt_desktop_share_control", mix_itt.loc["control", "desktop"])
fact("itt_desktop_share_treatment", mix_itt.loc["treatment", "desktop"])
mix_itt

# %% [markdown]
# ### Device-weighted sensitivity estimate
#
# This is an additional standardization exercise, not the primary result
# and not a pre-specified analysis. Historical device shares provide fixed
# reference weights for both arms.

# %%
historical_weights = hist["device"].value_counts(normalize=True)
stratified_effect = sum(
    historical_weights[dev] * seg[dev]["diff"]
    for dev in ("desktop", "mobile")
)
stratified_se = np.sqrt(
    sum(
        (historical_weights[dev] * seg[dev]["se"]) ** 2
        for dev in ("desktop", "mobile")
    )
)
stratified_ci_low = stratified_effect - 1.96 * stratified_se
stratified_ci_high = stratified_effect + 1.96 * stratified_se
stratified_p = 2 * ab.stats.norm.sf(abs(stratified_effect / stratified_se))

fact("historical_device_weight_desktop", historical_weights["desktop"])
fact("historical_device_weight_mobile", historical_weights["mobile"])
fact("itt_historical_weighted_diff_sensitivity", stratified_effect, 8)
fact("itt_historical_weighted_ci_low_sensitivity", stratified_ci_low, 8)
fact("itt_historical_weighted_ci_high_sensitivity", stratified_ci_high, 8)
fact("itt_historical_weighted_p_sensitivity", stratified_p, 8)

print(
    "Historical-device-weighted sensitivity estimate: "
    f"{stratified_effect:+.4%} "
    f"[{stratified_ci_low:+.4%}, {stratified_ci_high:+.4%}]"
)

# %% [markdown]
# ### Week 2 robustness check
#
# Week 2 had a 50/50 allocation on both devices. It is still part of the
# same experiment, not an independent replication.

# %%
week2_itt = conv_result(exp[exp.week == 2], "itt_week2_all")
week2_itt_seg = {
    dev: conv_result(
        exp[(exp.week == 2) & (exp.device == dev)],
        f"itt_week2_{dev}",
    )
    for dev in ("desktop", "mobile")
}
week2_filtered = conv_result(
    sensitivity_data[sensitivity_data.week == 2],
    "filtered_week2_all",
)

pd.DataFrame(
    {
        "Week 2 observed extract overall": week2_itt,
        "Week 2 filtered sensitivity": week2_filtered,
        **{f"Week 2 observed extract {dev}": result for dev, result in week2_itt_seg.items()},
    }
).T[["p_c", "p_t", "diff", "ci_low", "ci_high", "p_value"]]

# %% [markdown]
# ### Payment safety diagnostic
#
# Binary definition: a checkout starter experienced at least one payment
# failure (`payment_failures >= 1`). Denominator: all checkout starters.
# This is not the fraction of payment attempts that failed.
#
# No numerical safety threshold was specified in the design specification.
# Report estimates and confidence intervals; do not retrospectively assign
# a pass/fail verdict.

# %%
def payment_failure_result(df, prefix):
    grouped = (
        df.assign(payment_failure_any=df["payment_failures"].ge(1))
        .groupby("variant")["payment_failure_any"]
        .agg(["sum", "size"])
    )
    result = ab.two_prop_test(
        grouped.loc["control", "sum"],
        grouped.loc["control", "size"],
        grouped.loc["treatment", "sum"],
        grouped.loc["treatment", "size"],
    )
    for key in ("p_c", "p_t", "diff", "p_value", "ci_low", "ci_high"):
        fact(f"{prefix}_{key}", result[key], None if key == "p_value" else 8)
    fact(f"{prefix}_n_c", grouped.loc["control", "size"])
    fact(f"{prefix}_n_t", grouped.loc["treatment", "size"])
    return result


payment_itt = payment_failure_result(exp, "payment_failure_itt")
payment_filtered = payment_failure_result(
    sensitivity_data, "payment_failure_filtered_sensitivity"
)
payment_itt_by_device = {
    dev: payment_failure_result(
        exp[exp.device == dev], f"payment_failure_itt_{dev}"
    )
    for dev in ("desktop", "mobile")
}
payment_filtered_by_device = {
    dev: payment_failure_result(
        sensitivity_data[sensitivity_data.device == dev],
        f"payment_failure_filtered_{dev}",
    )
    for dev in ("desktop", "mobile")
}

pd.DataFrame(
    {
        "Observed extract overall": payment_itt,
        "Filtered sensitivity overall": payment_filtered,
        **{f"Observed extract {dev}": result for dev, result in payment_itt_by_device.items()},
        **{
            f"Filtered {dev}": result
            for dev, result in payment_filtered_by_device.items()
        },
    }
).T[["p_c", "p_t", "diff", "ci_low", "ci_high", "p_value"]]

# %% [markdown]
# ### Revenue guardrails: capped revenue per checkout starter
#
# Revenue per starter includes zero revenue for non-converters.
# The primary guardrail uses all rows in the observed extract and the historical buyer
# revenue cap. AOV and add-on attach rate are diagnostics among buyers /
# orders, not substitutes for revenue per starter.

# %%
guard = {}
for dev in ("desktop", "mobile"):
    device_itt = exp[exp.device == dev]
    control = device_itt[device_itt.variant == "control"]
    treatment = device_itt[device_itt.variant == "treatment"]

    # AOV is the observed order value among buyers; do not apply the RPV cap.
    aov_c = control.loc[control.converted == 1, "revenue"].mean()
    aov_t = treatment.loc[treatment.converted == 1, "revenue"].mean()
    fact(f"aov_itt_{dev}_control", aov_c, 2)
    fact(f"aov_itt_{dev}_treatment", aov_t, 2)
    fact(f"aov_itt_{dev}_relative_change", aov_t / aov_c - 1)

    addon_c = (
        exp_orders[exp_orders.user_id.isin(control.user_id)]["addon_value"] > 0
    ).mean()
    addon_t = (
        exp_orders[exp_orders.user_id.isin(treatment.user_id)]["addon_value"] > 0
    ).mean()
    fact(f"addon_attach_itt_{dev}_control", addon_c)
    fact(f"addon_attach_itt_{dev}_treatment", addon_t)

    # Primary RPV: observed extract, capped revenue.
    capped_boot = ab.bootstrap_diff_mean(
        control["revenue_capped"], treatment["revenue_capped"], n_boot=2000
    )
    uncapped_boot = ab.bootstrap_diff_mean(
        control["revenue"], treatment["revenue"], n_boot=2000
    )

    fact(f"rpv_itt_capped_{dev}_control", control["revenue_capped"].mean(), 2)
    fact(f"rpv_itt_capped_{dev}_treatment", treatment["revenue_capped"].mean(), 2)
    fact(f"rpv_itt_capped_{dev}_diff", capped_boot["diff"], 2)
    fact(f"rpv_itt_capped_{dev}_ci_low", capped_boot["ci_low"], 2)
    fact(f"rpv_itt_capped_{dev}_ci_high", capped_boot["ci_high"], 2)

    fact(f"rpv_itt_uncapped_{dev}_diff", uncapped_boot["diff"], 2)
    fact(f"rpv_itt_uncapped_{dev}_ci_low", uncapped_boot["ci_low"], 2)
    fact(f"rpv_itt_uncapped_{dev}_ci_high", uncapped_boot["ci_high"], 2)

    # Filtered capped RPV is retained only as a sensitivity result.
    filtered_device = sensitivity_data[sensitivity_data.device == dev]
    filtered_control = filtered_device[filtered_device.variant == "control"]
    filtered_treatment = filtered_device[filtered_device.variant == "treatment"]
    filtered_boot = ab.bootstrap_diff_mean(
        filtered_control["revenue_capped"],
        filtered_treatment["revenue_capped"],
        n_boot=2000,
    )
    fact(f"rpv_filtered_capped_{dev}_diff", filtered_boot["diff"], 2)
    fact(f"rpv_filtered_capped_{dev}_ci_low", filtered_boot["ci_low"], 2)
    fact(f"rpv_filtered_capped_{dev}_ci_high", filtered_boot["ci_high"], 2)

    CHARTS[f"rpv_itt_capped_boot_{dev}"] = dict(
        zip(
            ["counts", "edges"],
            [x.tolist() for x in np.histogram(capped_boot["boot"], bins=50)],
        )
    )
    guard[dev] = dict(
        aov_control=aov_c,
        aov_treatment=aov_t,
        addon_control=addon_c,
        addon_treatment=addon_t,
        rpv_itt_capped_diff=capped_boot["diff"],
        rpv_itt_capped_ci=(capped_boot["ci_low"], capped_boot["ci_high"]),
        rpv_itt_uncapped_diff=uncapped_boot["diff"],
        rpv_filtered_capped_diff=filtered_boot["diff"],
        rpv_filtered_capped_ci=(
            filtered_boot["ci_low"],
            filtered_boot["ci_high"],
        ),
    )

pd.DataFrame(guard).T

# %% [markdown]
# Guardrail decision rule from the experiment design specification:
# the lower bound of the 95% bootstrap CI for observed-extract capped RPV difference
# must be greater than -3% of the control group's capped RPV.
# This is a confidence-interval decision criterion, not proof of safety.

# %%
for dev in ("desktop", "mobile"):
    control_rpv = exp.loc[
        (exp.device == dev) & (exp.variant == "control"),
        "revenue_capped",
    ].mean()
    ci_low = guard[dev]["rpv_itt_capped_ci"][0]
    margin = -0.03 * control_rpv

    # Decide using full precision; round only the reported facts.
    passed = bool(ci_low > margin)
    fact(f"rpv_itt_capped_{dev}_guardrail_margin", margin, 2)
    fact(f"rpv_itt_capped_{dev}_guardrail_pass", passed)

    print(
        dev,
        "margin", round(margin, 4),
        "95% CI lower bound", round(ci_low, 4),
        "PASS" if passed else "FAIL",
    )

# %% [markdown]
# ### Mobile minimum detectable effect (MDE)
#
# This is a post-experiment power diagnostic using the observed sample
# sizes and control conversion rate. It is not a retroactive change to the
# original sample-size target.

# %%
from statsmodels.stats.power import NormalIndPower  # noqa: E402

nc = FACTS["itt_mobile_n_c"]
nt = FACTS["itt_mobile_n_t"]
effect_size = NormalIndPower().solve_power(
    nobs1=nc,
    ratio=nt / nc,
    alpha=0.05,
    power=0.8,
)
control_rate = FACTS["itt_mobile_p_c"]
mobile_mde = control_rate - np.sin(
    np.arcsin(np.sqrt(control_rate)) - effect_size / 2
) ** 2

fact("mobile_itt_mde_80", mobile_mde, 4)
print(
    "Observed mobile sample could only reliably detect changes of about "
    f"{mobile_mde * 100:.2f} percentage points (80% power)."
)

# ## Chapter 8: Decision (see `memo.md`)
# Approximate daily scaling using all recorded checkout starters in the
# supplied experiment extract. These are descriptive, not causal forecasts.

# %%
for dev in ("desktop", "mobile"):
    daily_starters = (
        exp[exp.device == dev].groupby("date").size().mean()
    )
    fact(f"itt_{dev}_daily_starters", daily_starters, 0)

    for key in ("diff", "ci_low", "ci_high"):
        fact(
            f"itt_{dev}_change_orders_per_day_{key}",
            daily_starters * seg[dev][key],
            1,
        )
        fact(
            f"itt_{dev}_capped_rpv_change_per_day_{key}",
            daily_starters * FACTS[f"rpv_itt_capped_{dev}_{key}"],
            0,
        )

print({
    key: value
    for key, value in FACTS.items()
    if key.startswith((
        "itt_desktop_", "itt_mobile_"
    ))
    and (
        "per_day" in key or "daily_starters" in key
    )
})


# %% [markdown]
# ## Visualization dashboard
#
# All figures use the estimates and intervals computed above. No statistical
# test, confidence interval, or experiment decision is recalculated here.
# PNG files are retained as reproducible project artifacts.

# %%
import matplotlib
import matplotlib.pyplot as plt
from IPython.display import display

CHART_DIR = OUT / "charts"
CHART_DIR.mkdir(parents=True, exist_ok=True)


def save_figure(fig, filename):
    """Save a publication-quality PNG, display it in Jupyter, then close it."""
    path = CHART_DIR / filename
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    display(fig)
    plt.close(fig)
    return path


def add_rate_comparison(ax, results, title, ylabel):
    """Compare observed arm rates; effect intervals are shown separately."""
    labels = [label for label, _ in results]
    control_rates = [result["p_c"] for _, result in results]
    treatment_rates = [result["p_t"] for _, result in results]

    x = np.arange(len(labels))
    width = 0.36
    ax.bar(x - width / 2, control_rates, width, label="Control")
    ax.bar(x + width / 2, treatment_rates, width, label="Treatment")
    ax.set_xticks(x, labels)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.set_ylim(0, max(control_rates + treatment_rates) * 1.18)
    ax.yaxis.set_major_formatter(
        matplotlib.ticker.PercentFormatter(xmax=1)
    )
    ax.legend(frameon=False)


def add_effect_forest(ax, results, title):
    """Plot treatment-minus-control effects with the existing 95% CIs."""
    labels = [label for label, _ in results]
    effects = np.asarray([result["diff"] for _, result in results], dtype=float)
    lower = np.asarray([result["ci_low"] for _, result in results], dtype=float)
    upper = np.asarray([result["ci_high"] for _, result in results], dtype=float)
    y = np.arange(len(labels))

    ax.axvline(0, linewidth=1, linestyle="--")
    ax.errorbar(
        effects,
        y,
        xerr=np.vstack([effects - lower, upper - effects]),
        fmt="o",
        capsize=4,
    )
    ax.set_yticks(y, labels)
    ax.invert_yaxis()
    ax.set_xlabel("Treatment − control (percentage points)")
    ax.xaxis.set_major_formatter(
        matplotlib.ticker.PercentFormatter(xmax=1)
    )
    ax.set_title(title)
    ax.grid(axis="x", alpha=0.25)


# 1. Conversion: observed arm rates and treatment-control effect intervals.
conversion_results = [
    ("Overall", itt_all),
    ("Desktop", seg["desktop"]),
    ("Mobile", seg["mobile"]),
]

fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
add_rate_comparison(
    axes[0],
    conversion_results,
    "Checkout completion by arm",
    "Observed conversion rate",
)
add_effect_forest(
    axes[1],
    conversion_results,
    "Conversion effect with 95% CI",
)
fig.suptitle(
    "Conversion — observed extract; not full randomized-population ITT",
    y=1.03,
)
fig.tight_layout()
save_figure(fig, "01_conversion.png")


# 2. Desktop daily allocation and cumulative SRM diagnostics.
daily = pd.DataFrame(CHARTS["desktop_daily_split"]).copy()
daily["date"] = pd.to_datetime(daily["date"])
daily = daily.sort_values("date")

fig, axes = plt.subplots(2, 1, figsize=(11, 7), sharex=True)

axes[0].plot(
    daily["date"], daily["control"],
    marker="o", label="Control starters",
)
axes[0].plot(
    daily["date"], daily["treatment"],
    marker="o", label="Treatment starters",
)
axes[0].set_ylabel("Checkout starters")
axes[0].set_title("Desktop daily allocation counts")
axes[0].legend(frameon=False)
axes[0].grid(alpha=0.2)

axes[1].plot(
    daily["date"], daily["treat_share"],
    marker="o", label="Observed treatment share",
)
axes[1].axhline(
    0.5, linestyle="--", linewidth=1, label="Planned 50% share",
)
alert = daily["cum_srm_p"] < 0.001
if alert.any():
    axes[1].scatter(
        daily.loc[alert, "date"],
        daily.loc[alert, "treat_share"],
        marker="x",
        s=70,
        label="Cumulative SRM p < 0.001",
        zorder=3,
    )
axes[1].set_ylabel("Treatment share")
axes[1].yaxis.set_major_formatter(
    matplotlib.ticker.PercentFormatter(xmax=1)
)
axes[1].set_xlabel("Date")
axes[1].set_title("Desktop treatment share and cumulative SRM alert")
axes[1].legend(frameon=False)
axes[1].grid(alpha=0.2)
fig.autofmt_xdate()
fig.tight_layout()
save_figure(fig, "02_desktop_allocation_srm.png")


# 3. A/A simulation: distribution of the first false-win day.
aa_counts = np.asarray(CHARTS["aa_first_false_win_day"], dtype=int)
days = np.arange(1, len(aa_counts) + 1)

fig, ax = plt.subplots(figsize=(9, 4.8))
ax.bar(days, aa_counts)
ax.set_xlabel("First false-win day")
ax.set_ylabel("Number of simulations")
ax.set_title("A/A simulation — first false win under repeated daily peeking")
ax.set_xticks(days)
ax.grid(axis="y", alpha=0.2)
fig.tight_layout()
save_figure(fig, "03_aa_peeking_false_win.png")


# 4. Payment safety: binary starter-level definition, not attempt-level rate.
payment_results = [
    ("Overall", payment_itt),
    ("Desktop", payment_itt_by_device["desktop"]),
    ("Mobile", payment_itt_by_device["mobile"]),
]

fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
add_rate_comparison(
    axes[0],
    payment_results,
    "Starters with ≥1 payment failure",
    "Share of checkout starters",
)
add_effect_forest(
    axes[1],
    payment_results,
    "Payment-failure difference with 95% CI",
)
fig.suptitle(
    "Payment safety diagnostic — no pre-specified pass/fail threshold",
    y=1.03,
)
fig.tight_layout()
save_figure(fig, "04_payment_failure.png")


# 5. Buyer revenue distribution, clipped at the historical 99.5th percentile.
revenue_hist = CHARTS["revenue_buyers_hist"]
revenue_counts = np.asarray(revenue_hist["counts"])
revenue_edges = np.asarray(revenue_hist["edges"])

fig, ax = plt.subplots(figsize=(9, 4.8))
ax.stairs(revenue_counts, revenue_edges, linewidth=1.5)
ax.set_xlabel("Revenue per buyer")
ax.set_ylabel("Number of buyers")
ax.set_title(
    "Experiment buyer revenue distribution "
    "(values clipped at the historical 99.5th-percentile cap)"
)
ax.grid(axis="y", alpha=0.2)
fig.tight_layout()
save_figure(fig, "05_buyer_revenue_distribution.png")


# 6. Capped RPV bootstrap distributions and the pre-defined guardrail.
fig, axes = plt.subplots(1, 2, figsize=(13, 5))

for ax, device in zip(axes, ("desktop", "mobile")):
    hist_data = CHARTS[f"rpv_itt_capped_boot_{device}"]
    counts = np.asarray(hist_data["counts"])
    edges = np.asarray(hist_data["edges"])

    diff = float(FACTS[f"rpv_itt_capped_{device}_diff"])
    ci_low = float(FACTS[f"rpv_itt_capped_{device}_ci_low"])
    ci_high = float(FACTS[f"rpv_itt_capped_{device}_ci_high"])
    margin = float(FACTS[f"rpv_itt_capped_{device}_guardrail_margin"])

    ax.stairs(counts, edges, linewidth=1.5)
    ax.axvline(0, linestyle=":", linewidth=1.2, label="No difference")
    ax.axvline(
        margin,
        linestyle="--",
        linewidth=1.2,
        label="−3% control RPV margin",
    )
    ax.axvline(
        diff,
        linewidth=1.5,
        label="Observed bootstrap difference",
    )
    ax.axvspan(
        ci_low,
        ci_high,
        alpha=0.18,
        label="95% bootstrap CI",
    )
    ax.set_title(f"{device.title()} — capped RPV")
    ax.set_xlabel("Treatment − control revenue per starter")
    ax.set_ylabel("Bootstrap draws")
    ax.legend(frameon=False, fontsize=8)
    ax.grid(axis="y", alpha=0.2)

fig.suptitle(
    "Capped revenue per checkout starter — observed extract",
    y=1.02,
)
fig.tight_layout()
save_figure(fig, "06_capped_rpv_bootstrap.png")


CHART_FILES = sorted(CHART_DIR.glob("*.png"))
if len(CHART_FILES) != 6:
    raise RuntimeError(
        f"Expected 6 visualization PNG files; found {len(CHART_FILES)}"
    )


# %%
write_json(OUT / "facts.json", FACTS)
write_json(OUT / "charts.json", CHARTS)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


source_path = ROOT / "notebooks" / "checkout_ab_test.py"
input_paths = sorted(DATA.glob("*.csv"))
manifest = {
    "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    "project": "Northvale Home one-page checkout A/B test",
    "analysis_source": str(source_path.relative_to(ROOT)),
    "analysis_source_sha256": sha256_file(source_path),
    "analysis_modules": {
        "src/abtools.py": sha256_file(ROOT / "src" / "abtools.py"),
        "src/data_validation.py": sha256_file(ROOT / "src" / "data_validation.py"),
        "src/make_memo.py": sha256_file(ROOT / "src" / "make_memo.py"),
    },
    "input_files": {
        str(path.relative_to(ROOT)): sha256_file(path) for path in input_paths
    },
    "runtime": {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "matplotlib": matplotlib.__version__,
    },
    "row_counts": {
        "history_starters": int(len(hist)),
        "history_orders": int(len(hist_orders)),
        "experiment_starters": int(len(exp)),
        "experiment_orders": int(len(exp_orders)),
    },
    "fact_count": len(FACTS),
    "chart_count": len(CHARTS),
    "chart_files": {path.name: sha256_file(path) for path in CHART_FILES},
    "random_seeds": {"bootstrap": 7, "aa_simulation": 11},
}
write_json(OUT / "run_manifest.json", manifest)
print(len(FACTS), "facts written;", len(CHARTS), "charts written")
