"""Input-contract validation for the simulated checkout experiment datasets."""
from __future__ import annotations

import numpy as np
import pandas as pd


def validate_data(starts: pd.DataFrame, orders: pd.DataFrame, prefix: str) -> None:
    """Raise a descriptive error when source tables violate analysis assumptions."""
    if prefix not in {"history", "experiment"}:
        raise ValueError("prefix must be 'history' or 'experiment'")

    required_starts = {
        "user_id", "ts", "device", "account_age_days", "ip_net",
        "checkout_seconds", "payment_attempts", "payment_failures",
    }
    required_orders = {
        "order_id", "user_id", "ts", "merch_value", "addon_value", "total_value",
    }
    if prefix == "experiment":
        required_starts.add("variant")

    for label, frame, required in (
        ("starts", starts, required_starts),
        ("orders", orders, required_orders),
    ):
        missing = sorted(required - set(frame.columns))
        if missing:
            raise ValueError(f"{prefix} {label}: missing columns {missing}")
        if frame.empty:
            raise ValueError(f"{prefix} {label}: input is empty")
        null_columns = frame[list(required)].columns[frame[list(required)].isna().any()].tolist()
        if null_columns:
            raise ValueError(f"{prefix} {label}: null values in {null_columns}")
        if not pd.api.types.is_datetime64_any_dtype(frame["ts"]):
            raise TypeError(f"{prefix} {label}: ts must be parsed as datetime")
        if frame["ts"].isna().any():
            raise ValueError(f"{prefix} {label}: invalid timestamps")

    if starts["user_id"].duplicated().any():
        raise ValueError(f"{prefix}: duplicate checkout starter user_id values")
    if orders["order_id"].duplicated().any():
        raise ValueError(f"{prefix}: duplicate order_id values")
    if orders["user_id"].duplicated().any():
        raise ValueError(f"{prefix}: more than one order per checkout starter is outside this project's unit-of-analysis contract")
    if orders["user_id"].isna().any():
        raise ValueError(f"{prefix}: order user_id cannot be null")

    starter_times = starts.set_index("user_id")["ts"]
    orphaned = ~orders["user_id"].isin(starter_times.index)
    if orphaned.any():
        raise ValueError(f"{prefix}: {int(orphaned.sum())} orders have no checkout starter")
    order_start_times = orders["user_id"].map(starter_times)
    if (orders["ts"] < order_start_times).any():
        raise ValueError(f"{prefix}: one or more order timestamps precede their checkout start")

    if not starts["device"].isin(["desktop", "mobile"]).all():
        raise ValueError(f"{prefix}: unexpected device category")
    if prefix == "experiment" and not starts["variant"].isin(["control", "treatment"]).all():
        raise ValueError("experiment: unexpected variant category")
    if (starts["checkout_seconds"] <= 0).any():
        raise ValueError(f"{prefix}: checkout_seconds must be positive")
    if (
        (starts["payment_attempts"] < 0)
        | (starts["payment_failures"] < 0)
        | (starts["payment_failures"] > starts["payment_attempts"])
    ).any():
        raise ValueError(f"{prefix}: invalid payment attempt/failure counts")

    value_columns = ["merch_value", "addon_value", "total_value"]
    values = orders[value_columns].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError(f"{prefix}: order values must be finite and non-negative")
    mismatch = (
        orders["total_value"] - orders["merch_value"] - orders["addon_value"]
    ).abs() > 0.011
    if mismatch.any():
        raise ValueError(f"{prefix}: {int(mismatch.sum())} order totals do not reconcile")
