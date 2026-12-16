"""Run the whole project end to end.

1. Load the real NYC restaurant snapshot into DuckDB and check its SHA-256.
2. dbt: clean listings and derive restaurant attributes.
3. Simulate platform status and past outreach (simulate.py).
4. dbt: features and the prospect table.
5. Score prospects and size rep capacity (score.py).
6. dbt: build the ranked call list and run every test.
7. Design the sales test and simulate its readout (test_design.py).
8. Export results and the chart.
"""
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data/raw/nyc_restaurants_2026-12-16.csv"
SHA256 = "f48f7a0d8aa2f995a3953fffb231b906c4b333204702a8980bfaba49e6636121"
BUILD = ROOT / "build"
DB = BUILD / "warehouse.duckdb"
RESULTS = ROOT / "results"


def run(*cmd, cwd=ROOT):
    print("$", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True,
                   env={**os.environ, "SMB_DB": str(DB), "DBT_PROFILES_DIR": str(ROOT / "dbt")})


def dbt(*args):
    run("dbt", *args, "--project-dir", str(ROOT / "dbt"), cwd=ROOT / "dbt")


def main():
    digest = hashlib.sha256(RAW.read_bytes()).hexdigest()
    if digest != SHA256:
        sys.exit(f"Snapshot checksum mismatch: {digest}")
    BUILD.mkdir(exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    if DB.exists():
        DB.unlink()
    con = duckdb.connect(str(DB))
    con.execute("create schema raw")
    con.execute(f"create table raw.nyc_restaurants as select * from read_csv('{RAW}', all_varchar=true)")
    con.close()

    py = sys.executable
    dbt("run", "--select", "stg_restaurants", "int_restaurant_base")
    run(py, "simulate.py", "--db", str(DB), "--build", str(BUILD))
    dbt("run", "--select", "stg_platform_status", "stg_outreach_history",
        "int_merchant_features", "fct_prospects")
    run(py, "score.py", "--db", str(DB), "--results", str(RESULTS))
    dbt("run", "--select", "mart_call_list")
    dbt("test")
    run(py, "test_design.py", "--db", str(DB), "--build", str(BUILD), "--results", str(RESULTS))
    run(py, "report.py", "--db", str(DB), "--results", str(RESULTS))


if __name__ == "__main__":
    main()
