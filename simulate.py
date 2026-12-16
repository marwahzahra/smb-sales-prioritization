"""Simulate the data only DoorDash has: which restaurants are already on the platform,
and how past outreach went. Every parameter is written out here so the method can be checked.

Inputs : warehouse table int_restaurant_base (built by dbt from the real NYC listings)
Outputs: raw.platform_status, raw.outreach_history (visible to the model)
         hidden.prospect_truth (true sign probability and order volume for every prospect;
         used only to simulate the sales-test readout, never by the model)
"""
import argparse
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

SEED = 2026
CONTACT_SHARE = 0.35  # share of prospects contacted in the prior period


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def main(db: str, build: Path) -> None:
    rng = np.random.default_rng(SEED)
    con = duckdb.connect(db)
    b = con.execute("select * from main.int_restaurant_base order by camis").df()

    high = (b.delivery_affinity == "high").astype(float)
    med = (b.delivery_affinity == "medium").astype(float)
    z_den = np.log1p(b.restaurants_within_500m)
    z_den = (z_den - z_den.mean()) / z_den.std()
    new = b.not_yet_inspected.astype(float)
    manhattan = (b.borough == "Manhattan").astype(float)
    staten = (b.borough == "Staten Island").astype(float)

    # 1) Platform status for every active restaurant. Chains are almost always live already.
    logit_live = (0.4 + 0.8 * high + 0.3 * med + 0.4 * z_den - 1.0 * new
                  + 0.3 * manhattan - 0.4 * staten + 2.0 * b.is_chain.astype(float))
    on_platform = rng.random(len(b)) < sigmoid(logit_live)
    status = pd.DataFrame({"camis": b.camis, "on_platform": on_platform})

    zip_share = status.assign(zipcode=b.zipcode).groupby("zipcode").on_platform.mean()
    share = b.zipcode.map(zip_share)

    # 2) Ground truth for prospects (independent, not live).
    pros = (~on_platform) & (~b.is_chain)
    u = rng.normal(0, 0.7, len(b))  # what a sales rep would know but the data does not show
    p_sign = sigmoid(-2.4 + 0.9 * high + 0.4 * med + 0.45 * z_den + 0.8 * new
                     + 2.0 * (share - share.mean()) + u)
    mu = 3.1 + 0.35 * high + 0.15 * med + 0.2 * z_den + 0.25 * manhattan
    orders_if_signed = np.exp(mu + rng.normal(0, 0.55, len(b)))

    truth = pd.DataFrame({"camis": b.camis, "true_p_sign": p_sign,
                          "true_orders_if_signed": orders_if_signed})[pros]

    # 3) Prior outreach: a random share of prospects was contacted.
    contacted = truth.sample(frac=CONTACT_SHARE, random_state=SEED)
    signed = rng.random(len(contacted)) < contacted.true_p_sign.to_numpy()
    history = pd.DataFrame({
        "camis": contacted.camis.to_numpy(),
        "signed": signed,
        "weekly_orders": np.where(signed, contacted.true_orders_if_signed.round(1), np.nan),
    })

    con.execute("create schema if not exists raw")
    con.register("s", status)
    con.register("h", history)
    con.execute("create or replace table raw.platform_status as select * from s")
    con.execute("create or replace table raw.outreach_history as select * from h")
    con.register("t", truth)
    con.execute("create schema if not exists hidden")
    con.execute("create or replace table hidden.prospect_truth as select * from t")
    print(f"restaurants {len(b):,} | live {on_platform.mean():.1%} | prospects {pros.sum():,} "
          f"| contacted {len(history):,} | signed {signed.mean():.1%}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="build/warehouse.duckdb")
    ap.add_argument("--build", default="build")
    a = ap.parse_args()
    main(a.db, Path(a.build))
