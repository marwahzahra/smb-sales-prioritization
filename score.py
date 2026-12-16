"""Score prospects by expected weekly orders, check the ranking on held-out outreach,
and size how many reps it takes to cover the value.

expected weekly orders = P(sign) x weekly orders if signed
"""
import argparse
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

SEED = 2026
REP_ACCOUNTS_PER_QUARTER = 120  # assumption: accounts one rep can work properly in a quarter


def features(df: pd.DataFrame, ref: pd.DataFrame) -> pd.DataFrame:
    """Model inputs. `ref` supplies the standardisation constants (training data)."""
    log_den = np.log1p(df.restaurants_within_500m)
    ref_den = np.log1p(ref.restaurants_within_500m)
    return pd.DataFrame({
        "affinity_high": (df.delivery_affinity == "high").astype(float),
        "affinity_medium": (df.delivery_affinity == "medium").astype(float),
        "density_500m": (log_den - ref_den.mean()) / ref_den.std(),
        "newly_opened": df.not_yet_inspected.astype(float),
        "zip_platform_share": df.zip_platform_share.astype(float),
        "manhattan": (df.borough == "Manhattan").astype(float),
        "brooklyn": (df.borough == "Brooklyn").astype(float),
        "queens": (df.borough == "Queens").astype(float),
        "bronx": (df.borough == "Bronx").astype(float),
    }, index=df.index)


class Scorer:
    def fit(self, hist: pd.DataFrame):
        self.ref = hist
        X = features(hist, hist)
        self.sign = LogisticRegression(C=10.0, max_iter=2000).fit(X, hist.signed.astype(int))
        s = hist[hist.signed]
        Xs = features(s, hist)
        y = np.log(s.weekly_orders)
        self.vol = LinearRegression().fit(Xs, y)
        resid = y - self.vol.predict(Xs)
        self.smear = float(np.mean(np.exp(resid)))  # Duan smearing back-transform
        return self

    def predict(self, df: pd.DataFrame) -> pd.DataFrame:
        X = features(df, self.ref)
        p = self.sign.predict_proba(X)[:, 1]
        orders = np.exp(self.vol.predict(X)) * self.smear
        return pd.DataFrame({"camis": df.camis.to_numpy(), "p_sign": p,
                             "orders_if_signed": orders, "expected_weekly_orders": p * orders})


def main(db: str, results: Path) -> None:
    con = duckdb.connect(db)
    pros = con.execute("select * from main.fct_prospects order by camis").df()
    hist = pros[pros.contacted_before].copy()
    hist["signed"] = hist.signed.astype(bool)
    hist["realized_orders"] = hist.weekly_orders.fillna(0.0)

    # --- 1. Honest check: fit on 70% of past outreach, evaluate on the other 30% -------------
    train, test = train_test_split(hist, test_size=0.3, random_state=SEED, stratify=hist.signed)
    m = Scorer().fit(train)
    pred = m.predict(test).set_index("camis").join(test.set_index("camis")[["signed", "realized_orders"]])
    pred = pred.sort_values("expected_weekly_orders", ascending=False).reset_index()
    auc = roc_auc_score(pred.signed, pred.p_sign)
    n = len(pred)
    total = pred.realized_orders.sum()
    capture = {f"top_{k}pct": float(pred.realized_orders.iloc[: round(n * k / 100)].sum() / total)
               for k in (10, 20, 30)}
    pred["decile"] = np.minimum(pred.index * 10 // n, 9) + 1
    by_decile = pred.groupby("decile").agg(accounts=("camis", "size"), sign_rate=("signed", "mean"),
                                           predicted_sign_rate=("p_sign", "mean"),
                                           realized_orders_per_account=("realized_orders", "mean"))
    pred[["camis", "p_sign", "orders_if_signed", "expected_weekly_orders", "signed",
          "realized_orders"]].to_csv(results / "holdout_predictions.csv", index=False)

    # --- 2. Score every uncontacted prospect with a model refit on all past outreach ----------
    final = Scorer().fit(hist)
    todo = pros[~pros.contacted_before]
    scores = final.predict(todo)
    con.register("sc", scores)
    con.execute("create schema if not exists raw")
    con.execute("create or replace table raw.prospect_scores as select * from sc")

    coefs = dict(zip(features(hist, hist).columns, final.sign.coef_[0].round(3)))

    # --- 3. Capacity: reps needed to cover the expected value --------------------------------
    ranked = scores.sort_values("expected_weekly_orders", ascending=False).expected_weekly_orders
    cum = ranked.cumsum().to_numpy() / ranked.sum()
    rows = []
    for reps in range(1, 61):
        k = min(reps * REP_ACCOUNTS_PER_QUARTER, len(ranked))
        rows.append({"reps": reps, "accounts_covered": k,
                     "share_of_value_ranked": round(float(cum[k - 1]), 4),
                     "share_of_value_unranked": round(k / len(ranked), 4)})
    cov = pd.DataFrame(rows)
    cov.to_csv(results / "coverage_curve.csv", index=False)

    def reps_for(target):
        hit = cov[cov.share_of_value_ranked >= target]
        return int(hit.reps.iloc[0]) if len(hit) else None

    out = {
        "past_outreach_accounts": int(len(hist)),
        "past_sign_rate": round(float(hist.signed.mean()), 4),
        "holdout_accounts": int(n),
        "holdout_auc_sign": round(float(auc), 4),
        "holdout_share_of_realized_orders_captured": {k: round(v, 4) for k, v in capture.items()},
        "holdout_by_decile": by_decile.round(4).reset_index().to_dict(orient="records"),
        "sign_model_coefficients": coefs,
        "uncontacted_prospects_scored": int(len(scores)),
        "rep_accounts_per_quarter_assumption": REP_ACCOUNTS_PER_QUARTER,
        "reps_to_cover_50pct_of_expected_orders": reps_for(0.5),
        "reps_to_cover_80pct_of_expected_orders": reps_for(0.8),
    }
    (results / "model_eval.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: v for k, v in out.items() if k != "holdout_by_decile"}, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="build/warehouse.duckdb")
    ap.add_argument("--results", default="results")
    a = ap.parse_args()
    main(a.db, Path(a.results))
