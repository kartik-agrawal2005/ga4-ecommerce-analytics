"""Recompute the aggregate files from a CSV or the public flattened extract."""

import argparse, hashlib, json, urllib.request, zipfile, shutil
from pathlib import Path
import duckdb
from statistics import NormalDist
from math import sqrt, ceil

ROOT = Path(__file__).resolve().parent
CSV = "GA4_Google_merchendisestore_bigquery.csv"
HASH = "90fa1f9f2955fe5cb5ef305cf69c2e38bef6a223814111cbdc4d5aebcf9c23a0"
URL = "https://api.kaggle.com/v1/datasets/download/hashiromer/ga4-merchandise-store-flattened-bigquery"


def source():
    folder = ROOT / "data"
    folder.mkdir(exist_ok=True)
    target = folder / CSV
    if not target.exists():
        with urllib.request.urlopen(URL, timeout=200) as resp, open(
            folder / "download.zip", "wb"
        ) as out:
            shutil.copyfileobj(resp, out)
        with zipfile.ZipFile(folder / "download.zip") as z:
            z.extract(CSV, folder)
    with target.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != HASH:
            raise ValueError(
                "CSV differs from the pinned Kaggle v1 export. Check the version and integrity."
            )
    return str(target)


def analyze(db):
    db.execute("SET TimeZone='UTC'; SET threads=4; SET memory_limit='2400MB'")
    db.execute((ROOT / "sql/metrics.sql").read_text())

    def count(q):
        return db.execute(q).fetchall()[0][0]

    qa = {
        "inclusive_completions": count("select inclusive_completions from sensitivity"),
        "users_exposed": count("select users_exposed from planning"),
        "users_carted": count("select users_carted from planning"),
        "events": count("select count(*) from raw_events"),
        "missing_session_or_user": count(
            "select count(*) from raw_events where nullif(trim(uid),'') is null or nullif(trim(sid),'') is null"
        ),
        "excluded_rows": count("select count(*) from raw_events")
        - count("select count(*) from base"),
        "date_mismatches": count(
            "select count(*) from raw_events where event_date is distinct from strftime(to_timestamp(ts/1e6),'%Y%m%d')"
        ),
        "unique_ids": count("select count(distinct uid) from base"),
        "purchase_events": count("select count(*) from base where ev='purchase'"),
        "missing_order_ids": count(
            "select count(*) from base where ev='purchase' and order_id is null"
        ),
        "retained_orders": count("select count(*) from orders"),
        "buyers": count("select count(distinct uid) from orders"),
        "cross_user_order_ids": count(
            "select count(*) from (select order_id from orders where order_id is not null group by 1 having count(distinct uid)>1)"
        ),
        "tied_steps": count(
            """select count(*) from (select uid,sid,ts from base where ev in ('view_item','add_to_cart','begin_checkout','purchase') group by all having count(distinct ev)>1)"""
        ),
    }
    return (
        db.sql("select * from funnel order by all").df(),
        db.sql("select * from cohorts order by all").df(),
        qa,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", help="CSV path or glob for BigQuery extracts")
    args = parser.parse_args()
    db = duckdb.connect()
    db.execute("set threads=4; set memory_limit='2400MB'")
    db.execute(
        "create temp table raw_events as " + (ROOT / "sql/flatten.sql").read_text(),
        {"filename": args.csv or source()},
    )
    f, c, q = analyze(db)
    p = q["users_carted"] / q["users_exposed"]
    target = p + 0.01
    mid = (p + target) / 2
    norm = NormalDist()
    q["per_arm"] = ceil(
        (
            (
                norm.inv_cdf(0.975) * sqrt(2 * mid * (1 - mid))
                + norm.inv_cdf(0.8) * sqrt(p * (1 - p) + target * (1 - target))
            )
            / 0.01
        )
        ** 2
    )
    for cols in [
        ("visits", "views"),
        ("views", "carts"),
        ("carts", "checkouts"),
        ("checkouts", "completions"),
        ("purchases", "completions"),
    ]:
        assert (f[cols[0]] >= f[cols[1]]).all()
    assert (c.visitors <= c.buyers).all() and (c.repeaters <= c.buyers).all()
    out = ROOT / "outputs"
    out.mkdir(exist_ok=True)
    f.to_csv(out / "funnel.csv", index=False)
    c.to_csv(out / "cohorts.csv", index=False)
    print(q)
    print(f.groupby("device").sum(numeric_only=True).to_string())
    print(c.groupby("age").sum(numeric_only=True))
    (out / "audit.json").write_text(json.dumps(q, indent=2) + "\n")
    from build import generate

    generate()


if __name__ == "__main__":
    main()
