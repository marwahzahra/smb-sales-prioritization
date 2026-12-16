# Which small restaurants should a delivery sales team call first?

*Built by Marwah Al Zahra with AI coding assistance.*

**Working a ranked call list, 9 reps reach half of the expected new weekly orders. Working the same accounts unranked takes about 21.** The list covers 5,131 real New York City restaurants that are independent, active and modelled as not yet on a delivery platform. Each is scored by expected weekly orders: the chance it signs multiplied by the orders it would bring. A one-quarter test with 8 reps per arm can detect the lift the model predicts, with 81% power.

![Sign rate by score decile on held-out outreach, and share of expected orders covered by rep count](results/prioritization.png)

On outreach the model never saw, the top-scored 10% of merchants signed at 32.5%, against 16.9% overall. They also brought 26% of all realized orders, about 2.6 times their share of accounts.

[Ranked call list](results/call_list.csv) · [Model evaluation](results/model_eval.json) · [Test design](results/test_design.json) · [Data audit](results/audit.json) · [Verification](results/verification.json)

## What is real and what is simulated

Only a delivery company has its platform and sales data, so the project is honest about the split.

| Input | Source |
|---|---|
| 31,483 restaurants: name, borough, ZIP, cuisine, coordinates, inspection status | **Real.** NYC Department of Health restaurant inspections, [NYC Open Data 43nn-pn8j](https://data.cityofnewyork.us/Health/DOHMH-New-York-City-Restaurant-Inspection-Results/43nn-pn8j), snapshot of December 16, 2026, checked by SHA-256 |
| Which restaurants are already on the platform | **Simulated** in [`simulate.py`](simulate.py) |
| Past outreach: who was contacted, who signed, weekly orders after signing | **Simulated** in [`simulate.py`](simulate.py), with every parameter written out |

Because sign-ups and orders are simulated, the numbers above show that the method works and how it would be read. They are not estimates of any company's results. With a team's real outreach history, the same pipeline would fit its own model.

## How it works

1. **Clean the listings (dbt, DuckDB).** Keep restaurants in the five boroughs with valid coordinates that were inspected in the last 24 months. Also keep the 3,934 permits not yet inspected; the Health Department marks these as new. That leaves 29,902 active restaurants.
2. **Route chains elsewhere.** A name at 3 or more NYC locations goes to a mid-market or enterprise team, not SMB sales. That removes 6,306 locations.
3. **Build features from real data.** Restaurants within 500 m, cuisine grouped by delivery affinity, whether the permit is new, borough, and the share of the ZIP already on the platform. The affinity tiers are an explicit assumption, listed in [`int_restaurant_base.sql`](dbt/models/intermediate/int_restaurant_base.sql).
4. **Score (Python).** A logistic regression predicts the chance of signing. A log-linear regression predicts weekly orders if signed. Expected weekly orders is the product of the two. Both are trained on 70% of past outreach and evaluated on the other 30%, then refit on all of it to score the 5,131 merchants nobody has called yet.
5. **Size coverage.** Assuming one rep can work 120 accounts a quarter, [`coverage_curve.csv`](results/coverage_curve.csv) shows the share of expected orders covered for 1 to 60 reps.
6. **Design the test.** See below.

Nineteen dbt tests check keys, accepted values, that no chain, live merchant or previously contacted merchant reaches the call list, and that every score is a valid probability.

## The sales test

- **Question:** Do reps who work the ranked list sign more merchants than reps who pick accounts the current way?
- **Randomize reps, not accounts,** so no rep mixes the two ways of working. The uncontacted pool is split at random into two halves, one per arm, so both arms start from equally good accounts.
- **Treatment:** 8 reps work the top 960 accounts of their half by score. **Control:** 8 reps work 960 accounts from their half picked the current way, modelled as random.
- **Primary metric:** share of worked accounts that sign. **Secondary:** weekly orders added per rep.
- **Sizing:** 5% two-sided significance, 80% power, and a design effect of 3.38 for accounts clustered within reps (assumed intra-rep correlation 0.02). The smallest detectable lift is 9.7 points, against a predicted lift of 9.9 points, so power at the predicted lift is 81%. Randomizing accounts within each rep's book would raise power to nearly 100%, but reps would then work both lists and could carry habits across.

**Simulated readout.** Treatment signed 23.7% against 13.7% for control: a 10.0-point difference, with a 95% confidence interval of 3.7 to 16.4 points after the design effect. That adds about 1,269 weekly orders per treatment rep against 554 per control rep. The outcomes come from the simulated ground truth, which the model never saw. They show how a real readout would be read.

## Verification

[`verify.py`](verify.py) recomputes the headline numbers without dbt, SQL or scikit-learn. It redoes the cleaning and chain rule in pandas, recomputes the held-out AUC as a Mann-Whitney statistic, recomputes order capture and rep coverage from the exported files, and checks the test sizing with Python's standard-library normal distribution. All 18 checks match. CI runs the pipeline and the checks on every push.

## Limits

- Sign-ups, orders and platform status are simulated. The model recovers relationships the simulation built in, so its accuracy here says nothing about real merchants.
- Held-out AUC is 0.67 because the simulation includes merchant traits the data cannot see, as real sales data would.
- The top of the list is 97% Manhattan. Real territory books would need geographic balancing, or a cap per rep.
- Delivery-affinity tiers and the 120-accounts-per-rep capacity are assumptions. Change them in the code to test sensitivity.
- Restaurants not yet inspected have no cuisine recorded, so they fall in the lowest affinity tier.
- The chain rule uses exact normalised names. It misses chains whose locations trade under different names.

## Reproduce

Use Python 3.11 or newer.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python pipeline.py
python verify.py
```

The NYC snapshot is in [`data/raw`](data/raw). The pipeline checks its SHA-256 before running. NYC Open Data is free to use under the [NYC Open Data terms of use](https://opendata.cityofnewyork.us/overview/#termsofuse).

## Layout

```
data/raw/          NYC restaurant snapshot (real)
dbt/models/        staging, intermediate and mart models, plus tests
simulate.py        platform status and past outreach (simulated)
score.py           sign and order models, held-out evaluation, coverage
test_design.py     sales test sizing and simulated readout
report.py          call list, audit and chart
verify.py          independent recomputation of every headline number
```
