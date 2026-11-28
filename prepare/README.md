# Euro FX volatility rebuild

`fx_prepare.py` reads the ECB history file and writes two outputs.

    python3 fx_prepare.py eurofxref-hist.csv out_dir

Get the source from https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip (unzip it first).
The script also reads the older Kaggle layout used in euro_on_forex.

Outputs
- `fx_volatility.csv`: grain (D, M, Y), window, date, currency, vol_raw, vol_log, vol_norm_log.
  Day grain has 30, 90 and 252 day windows. Month and year grains use calendar periods.
  vol_norm_log is the z-score of log volatility within each currency, grain and window, over full history.
- `fx-data.js`: data for the 3D surface page. Copy it to `data542/forex/`.

`fx_currencies.csv` is the currency dimension for Power BI: name, region and economic grouping, each with a sort order.
The two groupings are the row-arrangement options. Relate it to `fx_volatility.csv` on currency.

Power BI heatmap
1. Get data from both CSVs. Relationship: fx_volatility[currency] many to one fx_currencies[currency].
2. Add a disconnected table `Arrangement` with two rows, Geography and Economic grouping, and a slicer on it.
3. Measure `Row Sort = IF(SELECTEDVALUE(Arrangement[Name]) = "Economic grouping", MAX(fx_currencies[bloc_order]), MAX(fx_currencies[region_order]))`.
4. Matrix visual: rows currency, columns date at the grain you filter to, values average of vol_norm_log, with conditional color formatting.
   Sort rows by Row Sort. Add slicers for grain and window, and a currency slicer for the viewer's selection.
