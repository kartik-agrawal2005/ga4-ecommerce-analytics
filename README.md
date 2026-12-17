# E-commerce conversion and customer retention analysis

**Where do shoppers drop out, who returns, and what should the store test first?**

Of 77,020 sessions with a product view, only **18.67%** went on to add an item to the cart. This was the largest loss by both count and percentage. Start by checking event tracking, then test a more visible add-to-cart button. The data shows where to investigate. It cannot explain why people left.

[Download the interactive dashboard](https://raw.githubusercontent.com/kartik-agrawal2005/ga4-ecommerce-analytics/main/dashboard.html) · [Power BI project](powerbi) · [SQL](sql/metrics.sql) · [Audit results](outputs/audit.json)

Save the HTML file and open it locally in a browser. All three tabs work offline. GitHub's file viewer shows the source code.

## What the data shows

The sample spans 1 November 2020 through 31 January 2021, with 4,295,584 events, 270,154 pseudonymous users and 360,129 sessions.

| Ordered step | Sessions | From prior step | Sessions lost |
|---|---:|---:|---:|
| Product view | 77,020 | — | — |
| Add to cart | 14,380 | 18.67% | 62,640 |
| Begin checkout | 5,187 | 36.07% | 9,193 |
| Purchase | 2,778 | 53.56% | 2,409 |

**Two conversion rates answer different questions.** Across all sessions, 4,848 recorded a purchase (1.35%). Among product-view sessions, 2,778 followed the full ordered path (3.61%). Purchases that skipped a recorded step still count toward overall conversion. Missing tracking also looks like drop-off.

**Returning sessions converted more often.** The rate was 3.07% for later sessions versus 0.77% for a user's first observed session. This comparison is descriptive. Device rates were closer together, at 1.32% for desktop and 1.39% for mobile. Google organic traffic had a 1.11% purchase rate versus 0.98% for Google CPC. Spend and reliable attribution are unavailable, so these rates alone cannot justify moving budget.

**Return visits were more common than repeat orders.** In the next full calendar week, 783 of 4,131 eligible buyers had a page view (18.95%) and 87 had a later identifiable purchase (2.11%). The two rates use the same denominator and are measured independently.

| Week after first observed purchase | Eligible buyers | Returned for a page view | Made a repeat purchase |
|---|---:|---:|---:|
| 1 | 4,131 | 783 | 87 |
| 2 | 3,784 | 382 | 43 |
| 3 | 3,579 | 251 | 49 |
| 4 | 3,434 | 166 | 22 |

Weeks run Monday through Sunday in UTC. The analysis drops incomplete acquisition and follow-up weeks, so each week in the [cohort data](outputs/cohorts.csv) must be interpreted with its own eligible population. A first observed purchase may belong to a long-standing customer.

## First experiment to propose

Randomly assign each eligible pseudonymous user once, at their first product view. Keep that assignment across visits. Compare the current page with a version that keeps the add-to-cart button visible while scrolling.

- **Primary metric** — fraction of assigned users who add an item after a product view in their first eligible session. The baseline is 10,062 of 61,252 users (16.43%). This differs from session-level progression.
- **Planning** — for a one percentage point absolute improvement, a two-sided test with 5% significance, 80% power and equal allocation needs approximately 22,073 independent users per arm. See the two-proportion normal approximation in [run.py](run.py). Recalculate using recent production traffic before launch.
- **Guardrails** — check purchase rate per assigned user, page load time and accidental additions measured by immediate removal. Instrument latency and removal before rollout. Verify exposure logging and allocation balance.
- **Decision** — predefine guardrail tolerances with product owners. Run through complete weekly cycles and the planned sample. Report the difference with a 95% confidence interval. Roll out only if the primary result supports an improvement and guardrails hold.

This is an experiment design. No live treatment or measured uplift is claimed.

## Reproduce the analysis

Use Python 3.12 and allow roughly 5 GB of disk space for the archive, CSV and temporary files.

```sh
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# On macOS or Linux use source .venv/bin/activate instead
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python run.py
```

1. The default run downloads the [flattened Kaggle export by hashiromer](https://www.kaggle.com/datasets/hashiromer/ga4-merchandise-store-flattened-bigquery) and verifies the CSV against the SHA-256 checksum in the script. If Kaggle requires a login, unzip version 1 into `data/` and rerun. The raw export stays local.
2. DuckDB reads the CSV as text to preserve IDs. [SQL](sql/metrics.sql) cleans records, deduplicates orders, sequences sessions, segments traffic and constructs weekly cohorts. Python and pandas verify stage counts, calculate experiment size and export aggregate CSV and JSON files.
3. [build.py](build.py) creates the self-contained HTML dashboard and Power BI project from those aggregates. Run `python build.py` alone to rebuild both without downloading raw data.
4. For the optional BigQuery route, execute [bigquery.sql](sql/bigquery.sql) in a Google Cloud project. Export all results as CSV with headers and run `python run.py --csv "data/export-*.csv"`. The included results were computed locally from the flattened extract. Compare row counts and audit output before assuming equivalence.

## Power BI

Open **powerbi/Store.pbip** in a recent Power BI Desktop version that supports PBIP and PBIR. Refresh the model after opening. The two Power Query tables embed aggregate rows, so no personal paths or credentials are required. Save a local PBIX copy if desired. Editing the report and then regenerating it replaces generated files, so keep a separate copy of any edits.

- **Overview** shows sessions, purchasing sessions and conversion by device, audience and acquisition source.
- **Conversion funnel** compares stage counts and progression rates across devices and customer groups.
- **Weekly retention** separates page views from repeat orders. Select a single age to compare cohorts. DAX suppresses totals across ages to avoid counting the same buyer repeatedly.

The report definitions were checked against Microsoft JSON schemas. Desktop rendering and model refresh still require a local Power BI check.

## Data quality and limits

[Google's GA4 sample documentation](https://developers.google.com/analytics/bigquery/web-ecommerce-demo-dataset) describes the source as obfuscated. Some values are placeholders, and consistency is limited. A pseudonymous ID may cover just one device. Results cannot be generalized to current store performance.

- Session keys combine user and session ID. All 4,295,584 rows passed key and timestamp checks. Dates matched UTC timestamps.
- Of 5,692 purchase events, 906 lacked a usable order ID. Deduplicating by user and order ID, with timestamp fallback for missing IDs, removed 320 records. Fifteen known IDs appeared for more than one user, so deduplicating globally would merge unrelated users.
- Purchases without an ID can start a cohort or establish conversion. A repeat requires a later order with an ID. This can undercount repeat purchases.
- There were 25,101 user-session-timestamp groups with tied funnel stages. Strict ordering yields 2,778 completions. Allowing ties raises that to 2,834. The main analysis uses the conservative definition.
- Initial acquisition source comes from traffic_source. Masked sources and self-referrals are separated. Attribution remains uncertain.
- [Tests](tests/test_metrics.py) cover tied and reversed steps, crossing session boundaries, missing IDs, duplicate orders and incomplete follow-up.
