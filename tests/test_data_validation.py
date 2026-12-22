import pandas as pd
import pytest

from src.data_validation import validate_data


@pytest.fixture
def valid_tables():
    starts = pd.DataFrame(
        {
            "user_id": ["u1", "u2"],
            "ts": pd.to_datetime(["2026-10-27 10:00:00", "2026-10-27 11:00:00"]),
            "device": ["desktop", "mobile"],
            "account_age_days": [10, 20],
            "ip_net": ["net1", "net2"],
            "checkout_seconds": [90, 120],
            "payment_attempts": [1, 2],
            "payment_failures": [0, 1],
            "variant": ["control", "treatment"],
        }
    )
    orders = pd.DataFrame(
        {
            "order_id": ["o1"],
            "user_id": ["u1"],
            "ts": pd.to_datetime(["2026-10-27 10:02:00"]),
            "merch_value": [100.0],
            "addon_value": [10.0],
            "total_value": [110.0],
        }
    )
    return starts, orders


def test_valid_experiment_tables_pass(valid_tables):
    validate_data(*valid_tables, prefix="experiment")


def test_duplicate_starters_are_rejected(valid_tables):
    starts, orders = valid_tables
    starts = pd.concat([starts, starts.iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate checkout starter"):
        validate_data(starts, orders, "experiment")


def test_orphan_order_is_rejected(valid_tables):
    starts, orders = valid_tables
    orders.loc[0, "user_id"] = "missing"
    with pytest.raises(ValueError, match="no checkout starter"):
        validate_data(starts, orders, "experiment")


def test_order_before_start_is_rejected(valid_tables):
    starts, orders = valid_tables
    orders.loc[0, "ts"] = pd.Timestamp("2026-10-27 09:59:00")
    with pytest.raises(ValueError, match="precede"):
        validate_data(starts, orders, "experiment")


def test_unreconciled_order_value_is_rejected(valid_tables):
    starts, orders = valid_tables
    orders.loc[0, "total_value"] = 999.0
    with pytest.raises(ValueError, match="do not reconcile"):
        validate_data(starts, orders, "experiment")


def test_multiple_orders_per_starter_are_rejected(valid_tables):
    starts, orders = valid_tables
    second = orders.iloc[[0]].copy()
    second["order_id"] = "o2"
    second["ts"] = second["ts"] + pd.Timedelta(minutes=1)
    orders = pd.concat([orders, second], ignore_index=True)
    with pytest.raises(ValueError, match="more than one order"):
        validate_data(starts, orders, "experiment")
