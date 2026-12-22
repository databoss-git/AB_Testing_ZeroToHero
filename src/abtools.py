"""Validated statistical helpers used by the checkout experiment."""
from __future__ import annotations

import numpy as np
from scipy import stats
from statsmodels.stats.power import NormalIndPower
from statsmodels.stats.proportion import proportion_effectsize


def _validate_alpha(alpha: float) -> None:
    if not np.isfinite(alpha) or not 0 < alpha < 1:
        raise ValueError("alpha must be finite and strictly between 0 and 1")


def sample_size_per_group(p_base, mde_abs, alpha=0.05, power=0.80):
    """Return users needed in EACH group for a two-sided absolute lift."""
    _validate_alpha(alpha)
    if not np.isfinite(p_base) or not 0 < p_base < 1:
        raise ValueError("p_base must be finite and strictly between 0 and 1")
    if not np.isfinite(mde_abs) or mde_abs <= 0 or p_base + mde_abs >= 1:
        raise ValueError("mde_abs must be positive and keep p_base + mde_abs below 1")
    if not np.isfinite(power) or not 0 < power < 1:
        raise ValueError("power must be finite and strictly between 0 and 1")
    effect = proportion_effectsize(p_base + mde_abs, p_base)
    n = NormalIndPower().solve_power(
        effect_size=effect, alpha=alpha, power=power, alternative="two-sided"
    )
    if not np.isfinite(n) or n <= 0:
        raise RuntimeError("Sample-size solver returned an invalid result")
    return int(np.ceil(n))


def srm_test(observed, expected_share):
    """Chi-square goodness-of-fit test against the planned allocation."""
    observed = np.asarray(observed, dtype=float)
    shares = np.asarray(expected_share, dtype=float)
    if observed.ndim != 1 or shares.ndim != 1 or observed.size != shares.size:
        raise ValueError("observed and expected_share must be 1-D arrays of equal length")
    if observed.size < 2 or not np.isfinite(observed).all() or (observed < 0).any():
        raise ValueError("observed must contain at least two finite non-negative counts")
    if observed.sum() <= 0:
        raise ValueError("observed counts must have a positive total")
    if not np.isfinite(shares).all() or (shares <= 0).any():
        raise ValueError("expected shares must be finite and strictly positive")
    if not np.isclose(shares.sum(), 1.0, atol=1e-10):
        raise ValueError("expected shares must sum to 1")
    expected = observed.sum() * shares
    if (expected <= 0).any():
        raise ValueError("expected counts must be positive")
    return stats.chisquare(observed, expected)


def two_prop_test(conv_c, n_c, conv_t, n_t, alpha=0.05):
    """Pooled two-proportion z-test p-value and unpooled Wald CI."""
    _validate_alpha(alpha)
    values = np.asarray([conv_c, n_c, conv_t, n_t], dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("conversion counts and sample sizes must be finite")
    if n_c <= 0 or n_t <= 0 or int(n_c) != n_c or int(n_t) != n_t:
        raise ValueError("sample sizes must be positive integers")
    if conv_c < 0 or conv_t < 0 or int(conv_c) != conv_c or int(conv_t) != conv_t:
        raise ValueError("conversion counts must be non-negative integers")
    if conv_c > n_c or conv_t > n_t:
        raise ValueError("conversion counts cannot exceed sample sizes")
    p_c, p_t = conv_c / n_c, conv_t / n_t
    diff = p_t - p_c
    pooled = (conv_c + conv_t) / (n_c + n_t)
    se_pool = np.sqrt(pooled * (1 - pooled) * (1 / n_c + 1 / n_t))
    z = 0.0 if se_pool == 0 and diff == 0 else (diff / se_pool if se_pool else np.inf)
    p_value = 1.0 if not np.isfinite(z) and diff == 0 else float(2 * stats.norm.sf(abs(z)))
    se = np.sqrt(p_c * (1 - p_c) / n_c + p_t * (1 - p_t) / n_t)
    z_crit = stats.norm.ppf(1 - alpha / 2)
    return dict(
        p_c=p_c, p_t=p_t, diff=diff,
        rel_lift=(diff / p_c if p_c else None), z=z,
        p_value=p_value, ci_low=diff - z_crit * se,
        ci_high=diff + z_crit * se, se=se,
    )


def bootstrap_diff_mean(x_c, x_t, n_boot=2000, seed=7, alpha=0.05):
    """Percentile bootstrap CI for mean(treatment) - mean(control).

    ``fraction_bootstrap_le_zero`` is a descriptive bootstrap fraction, not a
    calibrated hypothesis-test p-value.
    """
    _validate_alpha(alpha)
    if not isinstance(n_boot, (int, np.integer)) or n_boot < 100:
        raise ValueError("n_boot must be an integer >= 100")
    x_c = np.asarray(x_c, dtype=float)
    x_t = np.asarray(x_t, dtype=float)
    for name, values in (("x_c", x_c), ("x_t", x_t)):
        if values.ndim != 1 or values.size == 0:
            raise ValueError(f"{name} must be a non-empty 1-D array")
        if not np.isfinite(values).all():
            raise ValueError(f"{name} must contain only finite values")
    rng = np.random.default_rng(seed)
    diffs = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        sample_c = x_c[rng.integers(0, len(x_c), len(x_c))]
        sample_t = x_t[rng.integers(0, len(x_t), len(x_t))]
        diffs[b] = sample_t.mean() - sample_c.mean()
    lo, hi = np.quantile(diffs, [alpha / 2, 1 - alpha / 2])
    return dict(
        diff=float(x_t.mean() - x_c.mean()), ci_low=float(lo), ci_high=float(hi),
        fraction_bootstrap_le_zero=float((diffs <= 0).mean()), boot=diffs,
    )


def aa_peeking_sim(p, n_per_day, days, sims=2000, alpha=0.05, seed=11):
    """Simulate false positives from final-only vs repeated daily A/A tests."""
    _validate_alpha(alpha)
    if not np.isfinite(p) or not 0 < p < 1:
        raise ValueError("p must be finite and strictly between 0 and 1")
    for name, value in (("n_per_day", n_per_day), ("days", days), ("sims", sims)):
        if not isinstance(value, (int, np.integer)) or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
    rng = np.random.default_rng(seed)
    a = rng.binomial(n_per_day, p, size=(sims, days)).cumsum(1)
    b = rng.binomial(n_per_day, p, size=(sims, days)).cumsum(1)
    n = n_per_day * np.arange(1, days + 1)
    pool = (a + b) / (2 * n)
    denom = np.sqrt(pool * (1 - pool) * 2 / n)
    z = np.divide(b / n - a / n, denom, out=np.zeros_like(pool), where=denom > 0)
    significant = 2 * stats.norm.sf(np.abs(z)) < alpha
    return dict(
        fpr_final_only=float(significant[:, -1].mean()),
        fpr_daily_peek=float(significant.any(1).mean()),
        first_false_win_day=np.where(significant.any(1), significant.argmax(1) + 1, 0),
    )
