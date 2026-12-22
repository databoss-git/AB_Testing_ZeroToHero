"""
Northvale Home - simulated checkout data generator.

The company is fictional and this data is simulated. Every problem planted in
it is one you will meet on the job:
  1. Mobile was ramped slowly (10% treatment in week 1, 50% in week 2).
  2. Card-testing bots: the old checkout has a CAPTCHA that flags bots, and the
     data pipeline drops flagged sessions. The new one-page checkout has no
     CAPTCHA, so its bots stay in the data.
  3. One huge bulk order (a "whale") lands in the control group.
  4. The one-page checkout removed the add-on step (protection plans etc.).

Run:  python generator/make_data.py --force
      (refuses to overwrite existing CSVs unless --force is supplied)
"""
import argparse
import os
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

SEED = int(os.environ.get("SEED", 2034))
rng = np.random.default_rng(SEED)
OUT = Path(__file__).resolve().parents[1] / "data"

HIST_START, HIST_DAYS = pd.Timestamp("2026-09-27"), 30   # old checkout only
EXP_START, EXP_DAYS = pd.Timestamp("2026-10-27"), 14     # the A/B test
BOTS_START = pd.Timestamp("2026-11-01")                   # bot wave begins

BASE_DAILY = 2500                     # people who start checkout per day
DOW = [0.92, 0.90, 0.95, 1.00, 1.08, 1.18, 1.05]   # Mon..Sun
MOBILE_SHARE = 0.60

# true completion rates (humans)
CONV = {("control", "desktop"): 0.550, ("control", "mobile"): 0.420,
        ("treatment", "desktop"): 0.580, ("treatment", "mobile"): 0.405}
ORDER_MEDIAN = {"desktop": 105.0, "mobile": 85.0}
ORDER_SIGMA = 0.75
ADDON_ATTACH = {"control": 0.20, "treatment": 0.03}
ADDON_PRICES = np.array([29.0, 39.0, 59.0])

BOT_DAILY = 180          # bot checkout attempts per day during the wave
BOT_SUCCESS = 0.80       # share of bot attempts that end in an order
CAPTCHA_CATCH = 0.90     # old checkout: share of bots flagged and dropped

_uid = 0
_oid = 0


def new_ids(n, prefix):
    global _uid
    ids = [f"{prefix}{i:07d}" for i in range(_uid, _uid + n)]
    _uid += n
    return ids


def new_order_ids(n):
    global _oid
    ids = [f"o{i:07d}" for i in range(_oid, _oid + n)]
    _oid += n
    return ids


def timestamps(day, n):
    # more traffic in the evening
    hours = rng.choice(24, size=n, p=_HOUR_P)
    secs = rng.integers(0, 3600, size=n)
    return day + pd.to_timedelta(hours, "h") + pd.to_timedelta(secs, "s")


_h = np.array([1, .6, .4, .3, .3, .5, 1, 2, 3, 4, 4.5, 5, 5.5, 5, 4.5, 4.5,
               5, 5.5, 6.5, 7.5, 8, 7, 5, 2.5])
_HOUR_P = _h / _h.sum()


def humans(day, n, variant_of):
    """Build n human checkout starts for one day."""
    device = np.where(rng.random(n) < MOBILE_SHARE, "mobile", "desktop")
    variant = variant_of(day, device)
    conv_p = np.array([CONV[(v, d)] for v, d in zip(variant, device)])
    converted = rng.random(n) < conv_p
    one_page = variant == "treatment"

    # time spent in checkout (seconds)
    med = np.where(device == "mobile", 160.0, 120.0) * np.where(one_page, 0.8, 1.0)
    med = np.where(converted, med, 60.0)
    sig = np.where(converted, 0.5, 0.9)
    secs = np.round(med * np.exp(sig * rng.standard_normal(n))).astype(int) + 5
    # returning buyers with saved cards can check out in seconds
    express = converted & (rng.random(n) < 0.03)
    secs = np.where(express, rng.integers(8, 25, n), secs)

    # payment attempts
    att_conv = rng.choice([1, 2, 3], size=n, p=[0.90, 0.08, 0.02])
    att_lost = rng.choice([0, 1, 2], size=n, p=[0.60, 0.35, 0.05])
    attempts = np.where(converted, att_conv, att_lost)
    failures = np.where(converted, attempts - 1, attempts)

    account_age = np.where(rng.random(n) < 0.25, 0,
                           np.round(rng.exponential(400, n)).astype(int))
    ip_net = [f"net_{x:05d}" for x in rng.integers(0, 60000, n)]

    starts = pd.DataFrame({
        "user_id": new_ids(n, "u"), "ts": timestamps(day, n), "variant": variant,
        "device": device, "account_age_days": account_age, "ip_net": ip_net,
        "checkout_seconds": secs, "payment_attempts": attempts,
        "payment_failures": failures, "_converted": converted,
    })

    # orders for converters
    buy = starts[starts["_converted"]].copy()
    k = len(buy)
    merch = np.array([ORDER_MEDIAN[d] for d in buy["device"]]) * np.exp(
        ORDER_SIGMA * rng.standard_normal(k))
    bulk = rng.random(k) < 0.002                       # natural big baskets
    merch = np.where(bulk, merch * rng.uniform(5, 15, k), merch)
    attach = rng.random(k) < np.array([ADDON_ATTACH[v] for v in buy["variant"]])
    addon = np.where(attach, rng.choice(ADDON_PRICES, k), 0.0)
    orders = pd.DataFrame({
        "order_id": new_order_ids(k), "user_id": buy["user_id"].values,
        "ts": buy["ts"].values + pd.to_timedelta(buy["checkout_seconds"].values, "s"),
        "merch_value": np.round(merch, 2), "addon_value": addon,
    })
    return starts, orders


def bots(day, variant_of):
    n = rng.poisson(BOT_DAILY)
    device = np.where(rng.random(n) < 0.85, "desktop", "mobile")
    variant = variant_of(day, device)
    success = rng.random(n) < BOT_SUCCESS
    attempts = rng.integers(3, 13, n)
    starts = pd.DataFrame({
        "user_id": new_ids(n, "u"), "ts": timestamps(day, n), "variant": variant,
        "device": device, "account_age_days": 0,
        "ip_net": rng.choice([f"net_{x:05d}" for x in (11873, 11874, 40211, 40212, 52990, 7)], n),
        "checkout_seconds": np.round(6 * np.exp(0.4 * rng.standard_normal(n))).astype(int) + 1,
        "payment_attempts": attempts,
        "payment_failures": np.where(success, attempts - 1, attempts),
        "_converted": success,
    })
    # old checkout: CAPTCHA flags most bots and the pipeline drops them
    flagged = (starts["variant"] == "control") & (rng.random(n) < CAPTCHA_CATCH)
    starts = starts[~flagged]
    buy = starts[starts["_converted"]]
    orders = pd.DataFrame({
        "order_id": new_order_ids(len(buy)), "user_id": buy["user_id"].values,
        "ts": buy["ts"].values + pd.to_timedelta(buy["checkout_seconds"].values, "s"),
        "merch_value": rng.choice([4.99, 7.99], len(buy)), "addon_value": 0.0,
    })
    return starts, orders


def exp_variant(day, device):
    """Desktop 50/50 from day 1. Mobile ramp: 10% treatment in week 1, 50% after."""
    week1 = day < EXP_START + pd.Timedelta(days=7)
    p_t = np.where(device == "mobile", 0.10 if week1 else 0.50, 0.50)
    return np.where(rng.random(len(device)) < p_t, "treatment", "control")


def hist_variant(day, device):
    return np.array(["control"] * len(device))


def daily_n(day):
    return rng.poisson(BASE_DAILY * DOW[day.dayofweek])


def run(start, days, variant_of, with_bots):
    S, O = [], []
    for i in range(days):
        day = start + pd.Timedelta(days=i)
        s, o = humans(day, daily_n(day), variant_of)
        S.append(s); O.append(o)
        if with_bots and day >= BOTS_START:
            s, o = bots(day, variant_of)
            S.append(s); O.append(o)
    return pd.concat(S, ignore_index=True), pd.concat(O, ignore_index=True)


def main(force=False):
    OUT.mkdir(parents=True, exist_ok=True)
    expected_files = [
        OUT / "history_checkout_starts.csv",
        OUT / "history_orders.csv",
        OUT / "experiment_checkout_starts.csv",
        OUT / "experiment_orders.csv",
    ]
    existing = [path for path in expected_files if path.exists()]
    if existing and not force:
        names = ", ".join(path.name for path in existing)
        raise FileExistsError(
            f"Refusing to overwrite existing data files: {names}. "
            "Pass --force only when regeneration is intentional."
        )

    hs, ho = run(HIST_START, HIST_DAYS, hist_variant, with_bots=False)
    hs = hs.drop(columns=["variant", "_converted"])
    es, eo = run(EXP_START, EXP_DAYS, exp_variant, with_bots=True)
    es = es.drop(columns=["_converted"])

    # the whale: one office bulk order, control, desktop, Nov 5
    whale_uid = es[(es.variant == "control") & (es.device == "desktop")
                   & (es.ts.dt.date == pd.Timestamp("2026-11-05").date())
                   & es.user_id.isin(eo.user_id)].iloc[0].user_id
    eo.loc[eo.user_id == whale_uid, "merch_value"] = 38450.00

    # random-looking user ids (generation order must not leak who is a bot)
    for s, o in ((hs, ho), (es, eo)):
        ids = s["user_id"].unique()
        new = [f"u{x:08d}" for x in rng.choice(10**8, size=len(ids), replace=False)]
        m = dict(zip(ids, new))
        s["user_id"] = s["user_id"].map(m)
        o["user_id"] = o["user_id"].map(m)

    for df in (hs, es):
        df.sort_values("ts", inplace=True)
    for df in (ho, eo):
        df["total_value"] = (df["merch_value"] + df["addon_value"]).round(2)
        df.sort_values("ts", inplace=True)

    frames = {
        "history_checkout_starts.csv": hs,
        "history_orders.csv": ho,
        "experiment_checkout_starts.csv": es,
        "experiment_orders.csv": eo,
    }
    temporary = []
    try:
        for filename, frame in frames.items():
            fd, temp_name = tempfile.mkstemp(prefix=f".{filename}.", suffix=".tmp", dir=OUT)
            os.close(fd)
            temporary.append((Path(temp_name), OUT / filename))
            frame.to_csv(temp_name, index=False)
        for temp_path, final_path in temporary:
            os.replace(temp_path, final_path)
    except Exception:
        for temp_path, _ in temporary:
            temp_path.unlink(missing_ok=True)
        raise
    print("history:", len(hs), "starts,", len(ho), "orders")
    print("experiment:", len(es), "starts,", len(eo), "orders")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force", action="store_true",
        help="overwrite existing generated CSV files (destructive)",
    )
    args = parser.parse_args()
    main(force=args.force)
