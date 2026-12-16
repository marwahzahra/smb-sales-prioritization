"""Design a sales test of the ranked call list, then simulate how its readout would look.

Design
- Unit of randomization: the sales rep (so reps don't mix the two ways of working).
- The uncontacted prospect pool is split at random into two halves, one per arm, so both arms
  start from equally good accounts. Treatment reps work the top of their half by score; control
  reps work accounts picked the current way, modelled here as a random draw from their half.
- Primary metric: share of worked accounts that sign. Secondary: weekly orders added.
- Team size is fixed (8 reps per arm, one quarter). The script reports the smallest lift that
  design can detect at 5% two-sided significance and 80% power, after a design effect for
  accounts clustered within reps, and compares it with the lift the model predicts.

The readout uses the simulated ground truth (hidden.prospect_truth), which the model never saw.
It shows how a real result would be read; it is not a real result.
"""
import argparse
import json
import math
from pathlib import Path

import duckdb
import numpy as np
from scipy.stats import norm

SEED = 7
ACCOUNTS_PER_REP = 120   # same capacity assumption as score.py
ICC = 0.02               # assumed correlation of outcomes within a rep's book
REPS_PER_ARM = 8         # assumption: a 16-rep SMB pod split in two
ALPHA, POWER = 0.05, 0.80


def n_per_arm(p0: float, p1: float) -> float:
    """Accounts per arm for a two-sided two-proportion z-test (no clustering)."""
    za, zb = norm.ppf(1 - ALPHA / 2), norm.ppf(POWER)
    pbar = (p0 + p1) / 2
    num = (za * math.sqrt(2 * pbar * (1 - pbar)) + zb * math.sqrt(p0 * (1 - p0) + p1 * (1 - p1))) ** 2
    return num / (p1 - p0) ** 2


def main(db: str, results: Path) -> None:
    con = duckdb.connect(db)
    calls = con.execute("select * from main.mart_call_list order by call_rank").df()
    truth = con.execute("select * from hidden.prospect_truth").df().set_index("camis")
    p0 = float(con.execute("select avg(case when signed then 1.0 else 0 end) "
                           "from main.stg_outreach_history").fetchone()[0])
    design_effect = 1 + (ACCOUNTS_PER_REP - 1) * ICC

    k = REPS_PER_ARM * ACCOUNTS_PER_REP
    half_a = calls.sample(frac=0.5, random_state=SEED).sort_values("call_rank")
    half_b = calls.drop(half_a.index)
    p1_pred = float(half_a.p_sign.iloc[:k].mean())
    # smallest detectable treatment sign rate for this design (bisection)
    lo, hi = p0 + 1e-6, 0.99
    for _ in range(100):
        mid = (lo + hi) / 2
        if n_per_arm(p0, mid) * design_effect <= k:
            hi = mid
        else:
            lo = mid
    p1_mde = hi
    def power_at(p1, n_eff):
        """Power of the two-sided two-proportion test with n_eff accounts per arm."""
        za = norm.ppf(1 - ALPHA / 2)
        pbar = (p0 + p1) / 2
        z = (abs(p1 - p0) * math.sqrt(n_eff) - za * math.sqrt(2 * pbar * (1 - pbar))) / \
            math.sqrt(p0 * (1 - p0) + p1 * (1 - p1))
        return float(norm.cdf(z))

    power_rep_level = power_at(p1_pred, k / design_effect)
    power_account_level = power_at(p1_pred, k)

    chosen = dict(reps_per_arm=REPS_PER_ARM, accounts_per_arm=k, predicted_treatment_sign_rate=p1_pred,
                  minimum_detectable_treatment_sign_rate=p1_mde,
                  accounts_needed_per_arm_for_predicted_lift=math.ceil(n_per_arm(p0, p1_pred) * design_effect))

    # --- Simulated readout -------------------------------------------------------------------
    rng = np.random.default_rng(SEED)
    treat = half_a.iloc[:k].camis
    control = half_b.camis.sample(n=k, random_state=SEED)  # current way, approximated as random
    def outcome(ids):
        t = truth.loc[ids.to_numpy()]
        signed = rng.random(len(t)) < t.true_p_sign.to_numpy()
        return signed, np.where(signed, t.true_orders_if_signed.to_numpy(), 0.0)
    s_t, o_t = outcome(treat)
    s_c, o_c = outcome(control)
    rt, rc = s_t.mean(), s_c.mean()
    se = math.sqrt(rt * (1 - rt) / k + rc * (1 - rc) / k) * math.sqrt(design_effect)
    diff = rt - rc
    reps = chosen["reps_per_arm"]
    out = {
        "baseline_sign_rate_current_way": round(p0, 4),
        "design": {
            "randomization_unit": "sales rep",
            "accounts_per_rep_per_quarter": ACCOUNTS_PER_REP,
            "assumed_intra_rep_correlation": ICC,
            "design_effect": round(design_effect, 3),
            "alpha_two_sided": ALPHA,
            "power": POWER,
            "reps_per_arm": reps,
            "accounts_per_arm": k,
            "predicted_treatment_sign_rate": round(chosen["predicted_treatment_sign_rate"], 4),
            "predicted_lift_pp": round((chosen["predicted_treatment_sign_rate"] - p0) * 100, 2),
            "minimum_detectable_treatment_sign_rate": round(chosen["minimum_detectable_treatment_sign_rate"], 4),
            "minimum_detectable_lift_pp": round((chosen["minimum_detectable_treatment_sign_rate"] - p0) * 100, 2),
            "accounts_needed_per_arm_for_predicted_lift": chosen["accounts_needed_per_arm_for_predicted_lift"],
            "power_at_predicted_lift_rep_randomized": round(power_rep_level, 3),
            "power_at_predicted_lift_if_accounts_randomized_within_reps": round(power_account_level, 3),
            "duration": "one quarter",
        },
        "simulated_readout": {
            "note": "Outcomes drawn from simulated ground truth. Illustrates how to read the test.",
            "treatment_sign_rate": round(float(rt), 4),
            "control_sign_rate": round(float(rc), 4),
            "difference_pp": round(float(diff) * 100, 2),
            "ci95_pp": [round(float(diff - 1.96 * se) * 100, 2), round(float(diff + 1.96 * se) * 100, 2)],
            "treatment_signed_merchants": int(s_t.sum()),
            "control_signed_merchants": int(s_c.sum()),
            "weekly_orders_added_per_rep_treatment": round(float(o_t.sum() / reps), 1),
            "weekly_orders_added_per_rep_control": round(float(o_c.sum() / reps), 1),
        },
    }
    (results / "test_design.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="build/warehouse.duckdb")
    ap.add_argument("--build", default="build")
    ap.add_argument("--results", default="results")
    a = ap.parse_args()
    main(a.db, Path(a.results))
