# Currency Volatility - Does It Travel?

Code and reference data for the currency volatility project on data542.com. A daily AWS pipeline turns the European Central Bank's exchange rate history into volatility tables, and the forex page on data542.com and a Power BI report read those tables.

- Site: https://data542.com/forex/
- Power BI report: https://app.fabric.microsoft.com/view?r=eyJrIjoiOGIyZmVjMWYtYmU2MC00NTRlLWI5ZmMtYTliZjlmZGIzNDU1IiwidCI6ImI1ZDQ3ZjJkLWU5M2UtNDNkOC1hNWVhLTEyZDAyM2RiOGNkYSJ9

## How it runs

1. EventBridge starts the `fx-ingest` Lambda once a day (us-west-2).
2. The Lambda downloads `eurofxref-hist.zip` from the ECB and saves a dated copy under `fx/raw/`.
3. It builds the tables, checks them against the previous run, and stops without publishing if the checks fail.
4. It writes the tables to `s3://data542-lake/fx/` as gzip-encoded CSV, then writes `manifest.json` last.
5. CloudFront (distribution E3SMXZLBLLKTSJ) serves the folder at https://d3cvgm8x8vl6fr.cloudfront.net/fx/.

`manifest.json` shows `generated_at` and `latest_date`, which is the quickest way to see whether the last run worked.

## Folders

| Folder | What's in it |
| --- | --- |
| `pipeline/` | `lambda_function.py`, the `fx-ingest` Lambda. It uses only the standard library and boto3, so it deploys as a single file. |
| `reference/` | The two files the Lambda reads from S3. `currency_map.csv` lives at `fx/currency_map.csv`, and `euro_crosses_fred.csv` lives at `fx/backfill/euro_crosses_fred.csv`. |
| `video/` | Scripts for the explainer and map videos on the forex page. See `video/README.md`. |
| `powerbi/` | The report theme, the page text, and the world map shapes used by the Power BI report. |
| `prepare/` | `fx_prepare.py`, the first offline version of the build (Nov 28, 2026), before it moved into the Lambda. |
| `notebook-2022/` | The original 2022 notebook, The Euro on Forex, and the files it needs to run. |

The Power BI file itself (`Currency Volatility, Does It Travel.pbix`) is not in the repo.

## Tables

| File | What it holds |
| --- | --- |
| `fx_vol_daily.csv`, `fx_vol_weekly.csv`, `fx_vol_monthly.csv`, `fx_vol_yearly.csv` | Volatility of each currency against the euro. |
| `fx_relvol_daily.csv`, `fx_relvol_weekly.csv`, `fx_relvol_monthly.csv`, `fx_relvol_yearly.csv` | Each currency measured against all the other currencies together, so a move in the euro alone does not show up. |
| `fx_map_weekly.csv`, `fx_map_monthly.csv` | The relative tables by country, for the maps. They use the 21-day window. |

Volatility is the annualized standard deviation of daily log returns over rolling windows of 5, 21, 63, 126, and 252 trading days. The notes in `manifest.json` explain the splices (ROL to RON, TRL to TRY), the ISK and RUB gaps, and how the 0 to 1 columns are scaled.

`euro_crosses_fred.csv` fills in BRL, CNY, INR, MXN, MYR, and THB for the years before the ECB published them. It was built from the Federal Reserve's H.10 daily rates, and only the relative tables use it.

## Deploying a change to the Lambda

1. Zip `pipeline/lambda_function.py` so the file sits at the top level of the zip.
2. In the Lambda console, open `fx-ingest` and choose **Upload from > .zip file**.
3. The function reads two environment variables, `BUCKET` (default `data542-lake`) and `PREFIX` (default `fx/`).

If `currency_map.csv` or the back-fill file changes, upload the new copy to the same S3 key.

## History

The first commits restore `fx-ingest` versions 2 through 5 from the zip files that were uploaded to Lambda, with their original dates.
