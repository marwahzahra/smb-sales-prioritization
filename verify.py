"""Recompute the headline numbers without dbt, SQL or scikit-learn, and fail loudly on any mismatch.

Run after pipeline.py. Writes results/verification.json.
"""
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from statistics import NormalDist

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data/raw/nyc_restaurants_2026-12-16.csv"
R = ROOT / "results"
checks = []


def check(name, got, want, tol=0.0):
    ok = (abs(got - want) <= tol) if isinstance(want, (int, float)) else got == want
    checks.append({"check": name, "recomputed": got, "reported": want, "ok": bool(ok)})


audit = json.loads((R / "audit.json").read_text())
ev = json.loads((R / "model_eval.json").read_text())
td = json.loads((R / "test_design.json").read_text())

# 1. Real-data cleaning, redone in pandas -------------------------------------------------------
check("snapshot sha256", hashlib.sha256(RAW.read_bytes()).hexdigest(),
      "f48f7a0d8aa2f995a3953fffb231b906c4b333204702a8980bfaba49e6636121")
raw = pd.read_csv(RAW, dtype=str)
check("listings in snapshot", len(raw), audit["listings_in_snapshot"])
lat = pd.to_numeric(raw.latitude, errors="coerce")
lon = pd.to_numeric(raw.longitude, errors="coerce")
day = raw.last_inspection.str[:10]
active = raw[raw.boro.isin(["Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island"])
             & lat.notna() & (lat != 0) & lon.notna() & (lon != 0) & raw.zipcode.notna()
             & ((day >= "2024-12-16") | (day == "1900-01-01"))].copy()
check("active restaurants", len(active), audit["active_restaurants"])
check("not yet inspected (new)", int((active.last_inspection.str[:10] == "1900-01-01").sum()),
      audit["not_yet_inspected_new"])


def key(row):
    k = re.sub(" +", " ", re.sub("[^A-Za-z0-9 ]", "", str(row.dba) if pd.notna(row.dba) else "").upper())
    return k if k else "CAMIS " + row.camis


active["key"] = active.apply(key, axis=1)
active["locations"] = active.groupby("key").camis.transform("size")
check("chain locations", int((active.locations >= 3).sum()), audit["chain_locations_routed_to_enterprise"])

# 2. Prospect count from the simulated platform status -----------------------------------------
con = duckdb.connect(str(ROOT / "build/warehouse.duckdb"), read_only=True)
live = set(con.execute("select camis from raw.platform_status where on_platform").df().camis.astype(str))
pros = active[(active.locations < 3) & (~active.camis.isin(live))]
check("SMB prospects", len(pros), audit["smb_prospects"])
hist = con.execute("select * from raw.outreach_history").df()
check("past sign rate", round(float(hist.signed.mean()), 4), ev["past_sign_rate"])

# 3. Held-out ranking quality, recomputed by hand ------------------------------------------------
h = pd.read_csv(R / "holdout_predictions.csv")
ranks = h.p_sign.rank()
n1, n0 = int(h.signed.sum()), int((~h.signed).sum())
auc = (ranks[h.signed].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)  # Mann-Whitney U
check("holdout AUC", round(auc, 4), ev["holdout_auc_sign"], tol=1e-4)
h = h.sort_values("expected_weekly_orders", ascending=False).reset_index(drop=True)
for k in (10, 20, 30):
    got = h.realized_orders.iloc[: round(len(h) * k / 100)].sum() / h.realized_orders.sum()
    check(f"top {k}% capture", round(got, 4), ev["holdout_share_of_realized_orders_captured"][f"top_{k}pct"], 1e-4)

# 4. Call list and capacity ----------------------------------------------------------------------
c = pd.read_csv(R / "call_list.csv", dtype={"camis": str})
check("call list accounts", len(c), audit["call_list_accounts"])
check("call list unique merchants", int(c.camis.nunique()), len(c))
check("call list excludes live, chain and contacted", int(c.camis.isin(live | set(hist.camis.astype(str))
                                                                       | set(active[active.locations >= 3].camis)).sum()), 0)
cum = c.expected_weekly_orders.cumsum() / c.expected_weekly_orders.sum()
per = ev["rep_accounts_per_quarter_assumption"]
for target, name in ((0.5, "reps_to_cover_50pct_of_expected_orders"), (0.8, "reps_to_cover_80pct_of_expected_orders")):
    reps = next(r for r in range(1, 200) if cum.iloc[min(r * per, len(c)) - 1] >= target - 5e-5)
    check(name, reps, ev[name])

# 5. Test sizing, with the standard library's normal distribution --------------------------------
d = td["design"]
p0 = td["baseline_sign_rate_current_way"]
nd = NormalDist()
za, zb = nd.inv_cdf(1 - d["alpha_two_sided"] / 2), nd.inv_cdf(d["power"])
p1 = d["minimum_detectable_treatment_sign_rate"]
pbar = (p0 + p1) / 2
n = (za * math.sqrt(2 * pbar * (1 - pbar)) + zb * math.sqrt(p0 * (1 - p0) + p1 * (1 - p1))) ** 2 / (p1 - p0) ** 2
check("MDE uses the whole arm", round(n * d["design_effect"]), d["accounts_per_arm"], tol=2)
check("design effect", round(1 + (d["accounts_per_rep_per_quarter"] - 1) * d["assumed_intra_rep_correlation"], 3),
      d["design_effect"])

failed = [x for x in checks if not x["ok"]]
(R / "verification.json").write_text(json.dumps({"checks": checks, "failed": len(failed)}, indent=2, default=str))
for x in checks:
    print(("PASS " if x["ok"] else "FAIL ") + x["check"], x["recomputed"], "vs", x["reported"])
sys.exit(1 if failed else 0)
