import numpy as np
import pytest

from src.abtools import (
    aa_peeking_sim,
    bootstrap_diff_mean,
    sample_size_per_group,
    srm_test,
    two_prop_test,
)


def test_sample_size_returns_positive_integer():
    result = sample_size_per_group(0.47, 0.02)
    assert isinstance(result, int)
    assert result > 0


@pytest.mark.parametrize(
    "args",
    [
        (0, 0.02, 0.05, 0.8),
        (0.99, 0.02, 0.05, 0.8),
        (0.4, 0, 0.05, 0.8),
        (0.4, 0.02, 1, 0.8),
    ],
)
def test_sample_size_rejects_invalid_inputs(args):
    with pytest.raises(ValueError):
        sample_size_per_group(*args)


def test_srm_test_matches_planned_split():
    statistic, p_value = srm_test([500, 500], [0.5, 0.5])
    assert statistic == pytest.approx(0)
    assert p_value == pytest.approx(1)


def test_srm_test_rejects_invalid_shares():
    with pytest.raises(ValueError):
        srm_test([10, 10], [0.4, 0.4])


def test_two_prop_test_returns_difference_and_ci():
    result = two_prop_test(50, 100, 60, 100)
    assert result["diff"] == pytest.approx(0.10)
    assert result["ci_low"] < result["diff"] < result["ci_high"]
    assert 0 <= result["p_value"] <= 1


def test_two_prop_test_rejects_invalid_counts():
    with pytest.raises(ValueError):
        two_prop_test(101, 100, 60, 100)


def test_bootstrap_is_reproducible_and_finite():
    control = np.arange(100, dtype=float)
    treatment = control + 2
    first = bootstrap_diff_mean(control, treatment, n_boot=300, seed=17)
    second = bootstrap_diff_mean(control, treatment, n_boot=300, seed=17)
    assert first["diff"] == pytest.approx(2)
    assert first["ci_low"] == pytest.approx(second["ci_low"])
    assert first["ci_high"] == pytest.approx(second["ci_high"])
    assert 0 <= first["fraction_bootstrap_le_zero"] <= 1


def test_bootstrap_rejects_empty_or_nonfinite_samples():
    with pytest.raises(ValueError):
        bootstrap_diff_mean([], [1, 2], n_boot=100)
    with pytest.raises(ValueError):
        bootstrap_diff_mean([1, np.nan], [1, 2], n_boot=100)


def test_aa_peeking_sim_is_reproducible():
    first = aa_peeking_sim(0.45, n_per_day=100, days=10, sims=300, seed=9)
    second = aa_peeking_sim(0.45, n_per_day=100, days=10, sims=300, seed=9)
    assert first["fpr_final_only"] == second["fpr_final_only"]
    assert first["fpr_daily_peek"] == second["fpr_daily_peek"]
    assert first["fpr_daily_peek"] >= first["fpr_final_only"]
