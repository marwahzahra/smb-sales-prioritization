"""Export the call list, an audit of the data, and the chart."""
import argparse
import json
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402


def main(db: str, results: Path) -> None:
    con = duckdb.connect(db)
    q = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    calls = con.execute("select * from main.mart_call_list order by call_rank").df()
    calls.round({"p_sign": 4, "orders_if_signed": 1, "expected_weekly_orders": 2}).to_csv(
        results / "call_list.csv", index=False)

    audit = {
        "source": "NYC DOHMH Restaurant Inspection Results (NYC Open Data 43nn-pn8j), 2026-12-16",
        "listings_in_snapshot": q("select count(*) from raw.nyc_restaurants"),
        "active_restaurants": q("select count(*) from main.stg_restaurants"),
        "not_yet_inspected_new": q("select count(*) from main.stg_restaurants where not_yet_inspected"),
        "chain_locations_routed_to_enterprise": q("select count(*) from main.int_restaurant_base where is_chain"),
        "simulated_share_live_on_platform": round(q("select avg(case when on_platform then 1.0 else 0 end) "
                                                    "from main.stg_platform_status"), 4),
        "smb_prospects": q("select count(*) from main.fct_prospects"),
        "prospects_contacted_before": q("select count(*) from main.fct_prospects where contacted_before"),
        "call_list_accounts": len(calls),
        "call_list_by_borough": calls.borough.value_counts().to_dict(),
        "top_500_by_borough": calls.head(500).borough.value_counts().to_dict(),
        "top_500_newly_opened_share": round(float(calls.head(500).not_yet_inspected.mean()), 4),
        "call_list_newly_opened_share": round(float(calls.not_yet_inspected.mean()), 4),
    }
    (results / "audit.json").write_text(json.dumps(audit, indent=2))

    ev = json.loads((results / "model_eval.json").read_text())
    cov = pd.read_csv(results / "coverage_curve.csv")
    dec = pd.DataFrame(ev["holdout_by_decile"])

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2))
    a1.bar(dec.decile, dec.sign_rate * 100, color="#d4502b")
    a1.axhline(ev["past_sign_rate"] * 100, color="#555", ls="--", lw=1)
    a1.text(10.4, ev["past_sign_rate"] * 100 + 0.6, "average", ha="right", fontsize=9, color="#555")
    a1.set_xticks(range(1, 11))
    a1.set_xlabel("Score decile on held-out past outreach (1 = highest)")
    a1.set_ylabel("Share that signed (%)")
    a1.set_title("Higher-scored merchants signed more often", fontsize=11, loc="left")

    a2.plot(cov.reps, cov.share_of_value_ranked * 100, color="#d4502b", lw=2, label="Work the ranked list")
    a2.plot(cov.reps, cov.share_of_value_unranked * 100, color="#888", lw=2, ls="--", label="Work accounts unranked")
    a2.set_xlabel(f"Reps working {ev['rep_accounts_per_quarter_assumption']} accounts each for a quarter")
    a2.set_ylabel("Share of expected new weekly orders (%)")
    a2.set_ylim(0, 102)
    a2.set_title("Ranking reaches the value with fewer reps", fontsize=11, loc="left")
    a2.legend(frameon=False, fontsize=9, loc="lower right")
    for ax in (a1, a2):
        ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(results / "prioritization.png", dpi=150)
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="build/warehouse.duckdb")
    ap.add_argument("--results", default="results")
    a = ap.parse_args()
    main(a.db, Path(a.results))
