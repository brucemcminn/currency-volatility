"""Build the prepared FX volatility table from the ECB eurofxref-hist file.

Standard library only so it runs unchanged inside a Lambda.

Pipeline:
  parse_hist     -> dates (ascending) and one list of rates per currency (None = no rate)
  splice         -> join redenominated currencies (ROL->RON, TRL->TRY) into one series
  build_table    -> rolling annualized volatility of daily log returns, per currency and window
  validate       -> safeguards before a new table is published
"""
import csv
import datetime as dt
import io
import json
import math
import zipfile

WINDOWS = (5, 21, 63, 126, 252)          # trading days: week, month, quarter, half year, year
ANNUALIZATION = 252                      # trading days per year used to annualize
VOL_FLOOR = 0.001                        # 0.1 percent annualized; keeps log defined for pegged currencies
NORM_LOW_PCT, NORM_HIGH_PCT = 5, 99      # percentile clip for the 0..1 normalized column
PEG_MEDIAN_VOL = 0.01                    # series whose median 21-day vol is under 1 percent are treated as pegged

# Old currency -> (new currency, units of old per 1 unit of new)
SPLICES = {
    "ROL": ("RON", 10_000),
    "TRL": ("TRY", 1_000_000),
}

# Periods where the published rate was set administratively, not by a market.
ADMINISTERED = {
    "ISK": (dt.date(2008, 10, 6), dt.date(2008, 12, 9)),
}

NORM_STATS = {}                          # filled by build_table, read by make_manifest

NOTES = [
    "ROL is divided by 10,000 and joined to RON; TRL is divided by 1,000,000 and joined to TRY "
    "(redenominations in 2005). Rows before the redenomination are flagged spliced=1.",
    "ISK has no ECB rate from 2008-12-10 to 2018-01-31 (Icelandic capital controls). Left empty, not filled.",
    "ISK rates from 2008-10-06 to 2008-12-09 are whole numbers and often flat, set administratively "
    "rather than by a market. Windows touching those days are flagged administered=1.",
    "RUB has no ECB rate after 2022-03-01 (suspended). Euro-area currencies end when their country joins the euro.",
    "vol is the annualized sample standard deviation of daily log returns. vol_log is ln(max(vol, 0.001)). "
    "vol_norm rescales vol_log to 0..1 within each window length using the 5th to 99th percentile of full history. "
    "Pegged currencies (median 21-day volatility under 1 percent) and readings at the 0.1 percent floor are left out "
    "when setting that scale, so they do not stretch it; they still plot, at or near zero.",
    "A window is reported only when every daily return in it exists. Missing rows mean no data, not zero.",
    "vol_own places each reading within its own currency's history at the same window length and grain: 0 is that "
    "currency's calmest reading, 1 its most turbulent. It is the share of that currency's readings below this one.",
]


def parse_hist(source):
    """source: bytes of the zip, or str of the csv. Returns (dates ascending, {currency: [rate|None]})."""
    if isinstance(source, (bytes, bytearray)):
        with zipfile.ZipFile(io.BytesIO(source)) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
            text = z.read(name).decode("utf-8")
    else:
        text = source
    rows = list(csv.reader(io.StringIO(text)))
    header = rows[0]
    keep = [i for i, c in enumerate(header) if c.strip()]          # drops the blank trailing column
    names = [header[i].strip() for i in keep]
    if names[0] != "Date":
        raise ValueError("unexpected header: " + repr(names[:3]))
    body = [[r[i] if i < len(r) else "" for i in keep] for r in rows[1:] if r]
    body.sort(key=lambda r: r[0])                                  # file is newest first
    dates = [dt.date.fromisoformat(r[0]) for r in body]
    if len(set(dates)) != len(dates):
        raise ValueError("duplicate dates in source")
    series = {}
    for j, cur in enumerate(names[1:], start=1):
        col = []
        for r in body:
            v = r[j].strip()
            col.append(None if v in ("", "N/A") else float(v))
        series[cur] = col
    return dates, series


def splice(dates, series):
    """Join redenominated pairs. Returns (series, spliced_flags {currency: [0/1]})."""
    series = {k: list(v) for k, v in series.items()}
    flags = {k: [0] * len(dates) for k in series}
    for old, (new, factor) in SPLICES.items():
        if old not in series or new not in series:
            continue
        for k, (o, n) in enumerate(zip(series[old], series[new])):
            if o is not None and n is not None:
                raise ValueError(f"{old} and {new} overlap on {dates[k]}")
            if n is None and o is not None:
                series[new][k] = o / factor
                flags[new][k] = 1
        del series[old]
        del flags[old]
    return series, flags


def _prefix(values):
    out = [0.0]
    for v in values:
        out.append(out[-1] + v)
    return out


def build_table(dates, series, flags_spliced):
    """Returns (rows, stats). rows are dicts, sorted by date, currency, window."""
    rows = []
    for cur in sorted(series):
        p = series[cur]
        n = len(p)
        ret = [None] * n
        for k in range(1, n):
            if p[k] is not None and p[k - 1] is not None:
                ret[k] = math.log(p[k] / p[k - 1])
        missing = _prefix([1.0 if r is None else 0.0 for r in ret])
        s1 = _prefix([r or 0.0 for r in ret])
        s2 = _prefix([(r * r) if r is not None else 0.0 for r in ret])
        spl = _prefix([float(f) for f in flags_spliced[cur]])
        adm_range = ADMINISTERED.get(cur)
        adm = _prefix([1.0 if adm_range and adm_range[0] <= d <= adm_range[1] else 0.0 for d in dates])
        for w in WINDOWS:
            for k in range(w, n):                  # window covers returns k-w+1..k, prices k-w..k
                a, b = k - w + 1, k + 1
                if missing[b] - missing[a] != 0:
                    continue
                total, total2 = s1[b] - s1[a], s2[b] - s2[a]
                var = max((total2 - total * total / w) / (w - 1), 0.0)
                vol = math.sqrt(var) * math.sqrt(ANNUALIZATION)
                rows.append({
                    "date": dates[k], "currency": cur, "window": w, "vol": vol,
                    "vol_log": math.log(max(vol, VOL_FLOOR)),
                    "spliced": 1 if spl[k + 1] - spl[k - w] > 0 else 0,
                    "administered": 1 if adm[k + 1] - adm[k - w] > 0 else 0,
                })
    # normalize per window length against full history, setting the scale from free-floating series only
    by_cur = {}
    for r in rows:
        if r["window"] == 21:
            by_cur.setdefault(r["currency"], []).append(r["vol"])
    pegged = sorted(c for c, v in by_cur.items() if sorted(v)[len(v) // 2] < PEG_MEDIAN_VOL)
    floor_log = math.log(VOL_FLOOR)
    norm_bounds = {}
    for w in WINDOWS:
        vals = sorted(r["vol_log"] for r in rows
                      if r["window"] == w and r["currency"] not in pegged and r["vol_log"] > floor_log + 1e-9)
        lo = vals[int(len(vals) * NORM_LOW_PCT / 100)]
        hi = vals[min(int(len(vals) * NORM_HIGH_PCT / 100), len(vals) - 1)]
        norm_bounds[w] = (lo, hi)
    NORM_STATS["pegged"] = pegged
    for r in rows:
        lo, hi = norm_bounds[r["window"]]
        r["vol_norm"] = min(1.0, max(0.0, (r["vol_log"] - lo) / (hi - lo)))
    rows.sort(key=lambda r: (r["date"], r["currency"], r["window"]))
    return rows, norm_bounds


def aggregate(rows, norm_bounds, grain):
    """Average the daily vol over each week, month or year. grain is 'week', 'month' or 'year'.
    Weeks start on Monday and are dated by that Monday.

    The period date is the first day of the period. n_days is the number of daily
    readings averaged, so a partial current period can be shown as such. vol_log and
    vol_norm use the same bounds as the daily table so colors match across grains.
    """
    groups = {}
    for r in rows:
        d = r["date"]
        if grain == "week":
            key_date = d - dt.timedelta(days=d.weekday())
        elif grain == "month":
            key_date = dt.date(d.year, d.month, 1)
        else:
            key_date = dt.date(d.year, 1, 1)
        g = groups.setdefault((key_date, r["currency"], r["window"]), [0.0, 0, 0, 0])
        g[0] += r["vol"]
        g[1] += 1
        g[2] = max(g[2], r["spliced"])
        g[3] = max(g[3], r["administered"])
    out = []
    for (d, cur, w), (total, n, spl, adm) in sorted(groups.items()):
        vol = total / n
        vol_log = math.log(max(vol, VOL_FLOOR))
        lo, hi = norm_bounds[w]
        out.append({"date": d, "currency": cur, "window": w, "vol": vol, "vol_log": vol_log,
                    "vol_norm": min(1.0, max(0.0, (vol_log - lo) / (hi - lo))),
                    "n_days": n, "spliced": spl, "administered": adm})
    return out


def add_own_rank(rows):
    """vol_own: where each reading sits in its own currency's history at the same window and grain.
    0 is that currency's calmest reading, 1 its most turbulent. Ties share their average rank."""
    groups = {}
    for i, r in enumerate(rows):
        groups.setdefault((r["currency"], r["window"]), []).append(i)
    for idx in groups.values():
        idx.sort(key=lambda i: rows[i]["vol_log"])
        n = len(idx)
        k = 0
        while k < n:
            j = k
            while j + 1 < n and rows[idx[j + 1]]["vol_log"] == rows[idx[k]]["vol_log"]:
                j += 1
            val = 0.5 if n == 1 else ((k + j) / 2) / (n - 1)
            for m in range(k, j + 1):
                rows[idx[m]]["vol_own"] = val
            k = j + 1
    return rows


def to_csv(rows):
    has_n = bool(rows) and "n_days" in rows[0]
    has_own = bool(rows) and "vol_own" in rows[0]
    buf = io.StringIO()
    wr = csv.writer(buf, lineterminator="\n")
    wr.writerow(["date", "currency", "window", "vol", "vol_log", "vol_norm"]
                + (["n_days"] if has_n else []) + ["spliced", "administered"] + (["vol_own"] if has_own else []))
    for r in rows:
        wr.writerow([r["date"].isoformat(), r["currency"], r["window"], f"{r['vol']:.6f}",
                     f"{r['vol_log']:.4f}", f"{r['vol_norm']:.4f}"]
                    + ([r["n_days"]] if has_n else []) + [r["spliced"], r["administered"]]
                    + ([f"{r['vol_own']:.4f}"] if has_own else []))
    return buf.getvalue()


def make_manifest(dates, series, rows, norm_bounds, source_name, generated_at):
    latest_by_cur = {}
    for cur, col in series.items():
        idx = max(i for i, v in enumerate(col) if v is not None)
        latest_by_cur[cur] = dates[idx].isoformat()
    return {
        "generated_at": generated_at,
        "source": source_name,
        "source_first_date": dates[0].isoformat(),
        "latest_date": dates[-1].isoformat(),
        "source_rows": len(dates),
        "series_count": len(series),
        "currencies": sorted(series),
        "latest_rate_date_by_currency": latest_by_cur,
        "windows": list(WINDOWS),
        "annualization_days": ANNUALIZATION,
        "vol_floor": VOL_FLOOR,
        "normalization": {str(w): {"low": round(b[0], 6), "high": round(b[1], 6),
                                   "percentiles": [NORM_LOW_PCT, NORM_HIGH_PCT]}
                          for w, b in norm_bounds.items()},
        "scale_excludes_pegged": NORM_STATS.get("pegged", []),
        "table_rows": len(rows),
        "notes": NOTES,
    }


def validate(new, previous):
    """Raise ValueError if the new build should not replace the published one."""
    problems = []
    if new["table_rows"] < 500_000:
        problems.append(f"table too small: {new['table_rows']} rows")
    if new["series_count"] < 35:
        problems.append(f"too few series: {new['series_count']}")
    if previous:
        if new["latest_date"] < previous["latest_date"]:
            problems.append(f"latest date went backwards: {previous['latest_date']} -> {new['latest_date']}")
        if new["source_rows"] < previous["source_rows"]:
            problems.append(f"source rows dropped: {previous['source_rows']} -> {new['source_rows']}")
        if new["table_rows"] < previous["table_rows"] * 0.99:
            problems.append(f"table rows dropped more than 1 percent: {previous['table_rows']} -> {new['table_rows']}")
    if problems:
        raise ValueError("; ".join(problems))


def build_from_zip(zip_bytes, source_name, generated_at):
    dates, series = parse_hist(zip_bytes)
    series, flags = splice(dates, series)
    rows, norm_bounds = build_table(dates, series, flags)
    manifest = make_manifest(dates, series, rows, norm_bounds, source_name, generated_at)
    tables = {
        "fx_vol_daily.csv": rows,
        "fx_vol_weekly.csv": aggregate(rows, norm_bounds, "week"),
        "fx_vol_monthly.csv": aggregate(rows, norm_bounds, "month"),
        "fx_vol_yearly.csv": aggregate(rows, norm_bounds, "year"),
    }
    for t in tables.values():
        add_own_rank(t)
    manifest["files"] = {name: {"rows": len(t)} for name, t in tables.items()}
    return tables, manifest


# ---------------------------------------------------------------------------
# Relative volatility: each currency with the Euro leg removed
# ---------------------------------------------------------------------------
import statistics

MIN_BASKET = 8                            # fewest floating currencies needed to estimate the Euro leg on a day
BACKFILL_CURRENCIES = ("CNY", "THB", "MYR", "MXN", "BRL", "INR")   # ECB started these late; see parse_backfill

REL_NOTES = [
    "fx_relvol_* files measure each currency with the Euro leg removed. The Euro leg is the median daily log return "
    "of EUR/X across floating currencies available that day (euro-pegged and retired euro entrants are left out of "
    "the median, and at least 8 currencies are required). A currency's relative return is its own return minus the "
    "Euro leg. Volatility is the annualized sample standard deviation of relative returns.",
    "EUR is included as a series: it is the Euro leg itself, the euro measured against the basket of all currencies.",
    "CNY, THB, MYR, MXN, BRL and INR are back-filled before their ECB start dates from the Federal Reserve H.10 "
    "(USD quotes crossed through EUR/USD, carried over US holidays). Windows touching back-filled days are flagged spliced=1. "
    "The two sources fix rates at different times of day, so daily returns across the join correlate about 0.6.",
    "vol_norm for these files is scaled to 0..1 from the 5th to 99th percentile of log volatility across all currencies.",
]


def parse_backfill(text, dates):
    """text: csv with date,currency,rate where rate is units of the currency per 1 EUR.
    Returns {currency: {date_index: rate}} for dates found in the ECB calendar."""
    pos = {d: i for i, d in enumerate(dates)}
    out = {}
    rdr = csv.reader(io.StringIO(text))
    header = next(rdr)
    if [h.strip() for h in header[:3]] != ["date", "currency", "rate"]:
        raise ValueError("unexpected backfill header: " + repr(header[:3]))
    for row in rdr:
        if not row:
            continue
        d = dt.date.fromisoformat(row[0])
        if d in pos and row[1] in BACKFILL_CURRENCIES:
            out.setdefault(row[1], {})[pos[d]] = float(row[2])
    return out


def apply_backfill(series, flags, backfill):
    """Fill rates before each currency's first ECB rate. Returns copies; flags those days as spliced."""
    series = {k: list(v) for k, v in series.items()}
    flags = {k: list(v) for k, v in flags.items()}
    for cur, by_idx in backfill.items():
        if cur not in series:
            continue
        col = series[cur]
        first = next((i for i, v in enumerate(col) if v is not None), None)
        if first is None:
            continue
        for i, rate in by_idx.items():
            if i < first and col[i] is None:
                col[i] = rate
                flags[cur][i] = 1
    return series, flags


def _returns(p):
    n = len(p)
    ret = [None] * n
    for k in range(1, n):
        if p[k] is not None and p[k - 1] is not None:
            ret[k] = math.log(p[k] / p[k - 1])
    return ret


def _window_vols(ret, w):
    """Annualized stdev of ret over each w-day window ending at k; None unless all w returns exist."""
    n = len(ret)
    missing = _prefix([1.0 if r is None else 0.0 for r in ret])
    s1 = _prefix([r or 0.0 for r in ret])
    s2 = _prefix([(r * r) if r is not None else 0.0 for r in ret])
    out = [None] * n
    for k in range(w, n):
        a, b = k - w + 1, k + 1
        if missing[b] - missing[a] != 0:
            continue
        total, total2 = s1[b] - s1[a], s2[b] - s2[a]
        out[k] = math.sqrt(max((total2 - total * total / w) / (w - 1), 0.0)) * math.sqrt(ANNUALIZATION)
    return out


def build_rel_table(dates, series, flags_spliced):
    """Euro-leg-removed volatility. Returns (rows, norm_bounds, info)."""
    rets = {cur: _returns(series[cur]) for cur in series}
    pegged = []
    for cur, r in rets.items():
        v = [x for x in _window_vols(r, 21) if x is not None]
        if v and statistics.median(v) < PEG_MEDIAN_VOL:
            pegged.append(cur)
    pegged.sort()
    floaters = [c for c in sorted(series) if c not in pegged]
    n = len(dates)
    leg = [None] * n
    for k in range(1, n):
        vals = [rets[c][k] for c in floaters if rets[c][k] is not None]
        if len(vals) >= MIN_BASKET:
            leg[k] = statistics.median(vals)
    rel = {}
    for cur, r in rets.items():
        rel[cur] = [(r[k] - leg[k]) if (r[k] is not None and leg[k] is not None) else None for k in range(n)]
    rel["EUR"] = list(leg)
    flags = dict(flags_spliced)
    flags["EUR"] = [0] * n
    rows = []
    for cur in sorted(rel):
        spl = _prefix([float(f) for f in flags[cur]])
        adm_range = ADMINISTERED.get(cur)
        adm = _prefix([1.0 if adm_range and adm_range[0] <= d <= adm_range[1] else 0.0 for d in dates])
        for w in WINDOWS:
            vols = _window_vols(rel[cur], w)
            for k in range(w, n):
                vol = vols[k]
                if vol is None:
                    continue
                rows.append({"date": dates[k], "currency": cur, "window": w, "vol": vol,
                             "vol_log": math.log(max(vol, VOL_FLOOR)),
                             "spliced": 1 if spl[k + 1] - spl[k - w] > 0 else 0,
                             "administered": 1 if adm[k + 1] - adm[k - w] > 0 else 0})
    floor_log = math.log(VOL_FLOOR)
    bounds = {}
    for w in WINDOWS:
        vals = sorted(r["vol_log"] for r in rows if r["window"] == w and r["vol_log"] > floor_log + 1e-9)
        bounds[w] = (vals[int(len(vals) * NORM_LOW_PCT / 100)],
                     vals[min(int(len(vals) * NORM_HIGH_PCT / 100), len(vals) - 1)])
    for r in rows:
        lo, hi = bounds[r["window"]]
        r["vol_norm"] = min(1.0, max(0.0, (r["vol_log"] - lo) / (hi - lo)))
    rows.sort(key=lambda r: (r["date"], r["currency"], r["window"]))
    return rows, bounds, {"euro_pegged": pegged, "floating_count": len(floaters)}


def build_rel_from_hist(zip_bytes, backfill_text):
    """Returns (tables, manifest_section) for the fx_relvol_* files."""
    dates, series = parse_hist(zip_bytes)
    series, flags = splice(dates, series)
    series, flags = apply_backfill(series, flags, parse_backfill(backfill_text, dates))
    rows, bounds, info = build_rel_table(dates, series, flags)
    tables = {
        "fx_relvol_daily.csv": rows,
        "fx_relvol_weekly.csv": aggregate(rows, bounds, "week"),
        "fx_relvol_monthly.csv": aggregate(rows, bounds, "month"),
        "fx_relvol_yearly.csv": aggregate(rows, bounds, "year"),
    }
    for t in tables.values():
        add_own_rank(t)
    section = {
        "currencies": sorted(set(r["currency"] for r in tables["fx_relvol_yearly.csv"])),
        "table_rows": len(rows),
        "normalization": {str(w): {"low": round(b[0], 6), "high": round(b[1], 6),
                                   "percentiles": [NORM_LOW_PCT, NORM_HIGH_PCT]} for w, b in bounds.items()},
        "euro_pegged_excluded_from_leg": info["euro_pegged"],
        "backfilled_currencies": list(BACKFILL_CURRENCIES),
        "files": {name: {"rows": len(t)} for name, t in tables.items()},
        "notes": REL_NOTES,
    }
    return tables, section


def validate_rel(section, previous):
    problems = []
    if section["table_rows"] < 500_000:
        problems.append(f"relative table too small: {section['table_rows']} rows")
    if len(section["currencies"]) < 38:
        problems.append(f"relative table has too few series: {len(section['currencies'])}")
    prev = (previous or {}).get("relative")
    if prev and section["table_rows"] < prev["table_rows"] * 0.99:
        problems.append(f"relative table rows dropped more than 1 percent: {prev['table_rows']} -> {section['table_rows']}")
    if problems:
        raise ValueError("; ".join(problems))


# ---------------------------------------------------------------------------
# Country map tables: one row per country and period, for maps
# ---------------------------------------------------------------------------

MAP_WINDOW = 21
# Euro area members and the month each adopted the euro. Before that month a country uses its own currency's row
# (where the ECB published one); from that month on it uses the euro's row from the relative tables.
EURO_AREA = {
    "Austria": ("AT", "1999-01-01"), "Belgium": ("BE", "1999-01-01"), "Finland": ("FI", "1999-01-01"),
    "France": ("FR", "1999-01-01"), "Germany": ("DE", "1999-01-01"), "Ireland": ("IE", "1999-01-01"),
    "Italy": ("IT", "1999-01-01"), "Luxembourg": ("LU", "1999-01-01"), "Netherlands": ("NL", "1999-01-01"),
    "Portugal": ("PT", "1999-01-01"), "Spain": ("ES", "1999-01-01"), "Greece": ("GR", "2001-01-01"),
    "Slovenia": ("SI", "2007-01-01"), "Cyprus": ("CY", "2008-01-01"), "Malta": ("MT", "2008-01-01"),
    "Slovakia": ("SK", "2009-01-01"), "Estonia": ("EE", "2011-01-01"), "Latvia": ("LV", "2014-01-01"),
    "Lithuania": ("LT", "2015-01-01"), "Croatia": ("HR", "2023-01-01"), "Bulgaria": ("BG", "2026-01-01"),
}
MAP_NOTES = [
    "fx_map_* files have one row per country and period, using the 21-day window of the fx_relvol_* tables. "
    "A country uses its own currency's row. Euro area members use the euro's row from the month they adopted the "
    "euro, and their own currency's row before that where the ECB published one.",
]


def parse_currency_map(text):
    """currency_map.csv -> {currency: (country, iso2)}"""
    rdr = csv.DictReader(io.StringIO(text))
    return {r["currency"]: (r["country"], r["iso2"]) for r in rdr if r.get("country") and r["currency"] != "EUR"}


def build_map_table(rows, cmap):
    """rows: an aggregated fx_relvol table (week or month). Returns country rows sorted by date and country."""
    by_key = {}
    dates = set()
    for r in rows:
        if r["window"] == MAP_WINDOW:
            by_key[(r["currency"], r["date"])] = r
            dates.add(r["date"])
    out = []
    countries = {}
    for cur, (country, iso2) in cmap.items():
        countries[country] = (iso2, cur)
    for country, (iso2, joined) in EURO_AREA.items():
        countries.setdefault(country, (iso2, None))
    for d in sorted(dates):
        for country, (iso2, own) in countries.items():
            r = by_key.get((own, d)) if own else None
            use = own
            if r is None and country in EURO_AREA and d >= dt.date.fromisoformat(EURO_AREA[country][1]):
                r, use = by_key.get(("EUR", d)), "EUR"
            if r is None:
                continue
            out.append({"date": d, "country": country, "iso2": iso2, "currency": use,
                        "vol": r["vol"], "vol_own": r["vol_own"], "spliced": r["spliced"]})
    out.sort(key=lambda x: (x["date"], x["country"]))
    return out


def map_to_csv(rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["date", "country", "iso2", "currency", "vol", "vol_own", "spliced"])
    for r in rows:
        w.writerow([r["date"].isoformat(), r["country"], r["iso2"], r["currency"], f"{r['vol']:.6f}",
                    f"{r['vol_own']:.4f}", r["spliced"]])
    return buf.getvalue()


def build_map_tables(rel_tables, currency_map_text):
    cmap = parse_currency_map(currency_map_text)
    tables = {
        "fx_map_weekly.csv": build_map_table(rel_tables["fx_relvol_weekly.csv"], cmap),
        "fx_map_monthly.csv": build_map_table(rel_tables["fx_relvol_monthly.csv"], cmap),
    }
    section = {"window": MAP_WINDOW, "countries": sorted({r["country"] for r in tables["fx_map_monthly.csv"]}),
               "files": {n: {"rows": len(t)} for n, t in tables.items()}, "notes": MAP_NOTES}
    if len(section["countries"]) < 50 or len(tables["fx_map_monthly.csv"]) < 10_000:
        raise ValueError(f"map tables too small: {len(section['countries'])} countries, "
                         f"{len(tables['fx_map_monthly.csv'])} monthly rows")
    return tables, section




# ---------------------------------------------------------------------------
# Lambda entry point
# ---------------------------------------------------------------------------
import os
import gzip
import urllib.request

import boto3
import botocore.exceptions

BUCKET = os.environ.get("BUCKET", "data542-lake")
PREFIX = os.environ.get("PREFIX", "fx/")
SOURCE_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
CACHE_CONTROL = "public, max-age=300"
BACKFILL_KEY = "backfill/euro_crosses_fred.csv"
CURRENCY_MAP_KEY = "currency_map.csv"
s3 = boto3.client("s3")


def _fetch_source():
    req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "data542-fx-ingest/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()
    if len(data) < 100_000:
        raise ValueError(f"ECB download too small: {len(data)} bytes")
    return data


def _previous_manifest():
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=PREFIX + "manifest.json")
        return json.loads(obj["Body"].read())
    except botocore.exceptions.ClientError as err:
        if err.response["Error"]["Code"] in ("NoSuchKey", "404"):
            return None
        raise


def lambda_handler(event, context):
    now = dt.datetime.now(dt.timezone.utc)
    raw = _fetch_source()
    # Keep a dated copy of exactly what the ECB sent, even if the build is later rejected.
    s3.put_object(Bucket=BUCKET, Key=f"{PREFIX}raw/eurofxref-hist-{now:%Y-%m-%d}.zip",
                  Body=raw, ContentType="application/zip")

    previous = _previous_manifest()
    tables, manifest = build_from_zip(raw, "ECB eurofxref-hist.zip", now.isoformat(timespec="seconds"))
    validate(manifest, previous)          # raises, so nothing below runs and the published table is untouched

    bodies = {}
    for name, rows in tables.items():
        text = to_csv(rows).encode("utf-8")
        bodies[name] = gzip.compress(text, 6)
        manifest["files"][name].update(bytes=len(text), gzip_bytes=len(bodies[name]))
    del tables                            # free memory before the second build

    # Euro-leg-removed tables. The back-fill file is static history uploaded once; it is read, never written, here.
    backfill_text = s3.get_object(Bucket=BUCKET, Key=PREFIX + BACKFILL_KEY)["Body"].read().decode("utf-8")
    rel_tables, rel_section = build_rel_from_hist(raw, backfill_text)
    validate_rel(rel_section, previous)
    # Country tables for maps, from the weekly and monthly relative tables and the currency map.
    cmap_text = s3.get_object(Bucket=BUCKET, Key=PREFIX + CURRENCY_MAP_KEY)["Body"].read().decode("utf-8")
    map_tables, map_section = build_map_tables(rel_tables, cmap_text)
    for name, rows in map_tables.items():
        text = map_to_csv(rows).encode("utf-8")
        bodies[name] = gzip.compress(text, 6)
        map_section["files"][name].update(bytes=len(text), gzip_bytes=len(bodies[name]))
    del map_tables
    manifest["map"] = map_section
    for name, rows in rel_tables.items():
        text = to_csv(rows).encode("utf-8")
        bodies[name] = gzip.compress(text, 6)
        rel_section["files"][name].update(bytes=len(text), gzip_bytes=len(bodies[name]))
    del rel_tables
    manifest["relative"] = rel_section

    for name, body in bodies.items():
        s3.put_object(Bucket=BUCKET, Key=PREFIX + name, Body=body, ContentType="text/csv",
                      ContentEncoding="gzip", CacheControl=CACHE_CONTROL)
    # The manifest goes last, so a reader never sees a manifest that points at half-written files.
    s3.put_object(Bucket=BUCKET, Key=PREFIX + "manifest.json", Body=json.dumps(manifest, indent=1).encode(),
                  ContentType="application/json", CacheControl=CACHE_CONTROL)

    age = (now.date() - dt.date.fromisoformat(manifest["latest_date"])).days
    # CloudWatch Embedded Metric Format: this log line becomes metrics with no extra permissions.
    print(json.dumps({
        "_aws": {"Timestamp": int(now.timestamp() * 1000),
                 "CloudWatchMetrics": [{"Namespace": "Data542/FX", "Dimensions": [["Pipeline"]],
                                        "Metrics": [{"Name": "LatestDateAgeDays", "Unit": "Count"},
                                                    {"Name": "TableRows", "Unit": "Count"}]}]},
        "Pipeline": "fx", "LatestDateAgeDays": age, "TableRows": manifest["table_rows"]}))
    return {"latest_date": manifest["latest_date"], "age_days": age, "table_rows": manifest["table_rows"]}
