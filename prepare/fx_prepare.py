"""Prepare Euro FX volatility tables from the ECB reference-rate history.

Input : ECB eurofxref-hist.csv (columns Date, USD, JPY, ...) or the older Kaggle
        layout (columns "Period\\Unit:", "[US dollar ]", ...). Newest-first or
        oldest-first, both work.
Output: fx_volatility.csv   long table: grain, window, date, currency,
                            vol_raw, vol_log, vol_norm_log
        fx-data.js          compact data file for the 3D surface page

Filtering happens in the page, not here, so every currency in the source is kept.
"""
import json, sys, math
import numpy as np, pandas as pd

KAGGLE = {
 'Argentine peso':'ARS','Australian dollar':'AUD','Bulgarian lev':'BGN','Brazilian real':'BRL',
 'Canadian dollar':'CAD','Swiss franc':'CHF','Chinese yuan renminbi':'CNY','Cypriot pound':'CYP',
 'Czech koruna':'CZK','Danish krone':'DKK','Algerian dinar':'DZD','Estonian kroon':'EEK',
 'UK pound sterling':'GBP','Greek drachma':'GRD','Hong Kong dollar':'HKD','Croatian kuna':'HRK',
 'Hungarian forint':'HUF','Indonesian rupiah':'IDR','Israeli shekel':'ILS','Indian rupee':'INR',
 'Iceland krona':'ISK','Japanese yen':'JPY','Korean won':'KRW','Lithuanian litas':'LTL',
 'Latvian lats':'LVL','Moroccan dirham':'MAD','Maltese lira':'MTL','Mexican peso':'MXN',
 'Malaysian ringgit':'MYR','Norwegian krone':'NOK','New Zealand dollar':'NZD','Philippine peso':'PHP',
 'Polish zloty':'PLN','Romanian leu':'RON','Russian rouble':'RUB','Swedish krona':'SEK',
 'Singapore dollar':'SGD','Slovenian tolar':'SIT','Slovak koruna':'SKK','Thai baht':'THB',
 'Turkish lira':'TRY','New Taiwan dollar':'TWD','US dollar':'USD','South African rand':'ZAR'}

WINDOWS = (30, 90, 252)   # trading days, day grain
ANN = math.sqrt(252)

def load(path):
    raw = pd.read_csv(path, na_values=['N/A', '-', ''], keep_default_na=True)
    first = raw.columns[0]
    raw = raw.rename(columns={first: 'Date'})
    ren = {}
    for c in raw.columns[1:]:
        k = c.strip().strip('[]').strip()
        ren[c] = KAGGLE.get(k, k)
    raw = raw.rename(columns=ren)
    raw = raw.loc[:, ~raw.columns.str.startswith('Unnamed')]
    raw['Date'] = pd.to_datetime(raw['Date'])
    raw = raw.sort_values('Date').set_index('Date')
    raw = raw.apply(pd.to_numeric, errors='coerce')
    return raw.dropna(axis=1, how='all')

def returns(rates):
    out = {}
    for c in rates.columns:
        s = rates[c].dropna()
        s = s[s > 0]
        out[c] = np.log(s).diff().dropna()
    return pd.DataFrame(out).reindex(rates.index)

def build(path):
    rates = load(path)
    r = returns(rates)
    frames = []
    def add(grain, window, vol):
        v = vol.copy()
        v.index.name = 'date'
        long = v.stack(future_stack=True).rename('vol_raw').reset_index()
        long.columns = ['date', 'currency', 'vol_raw']
        long = long.dropna(subset=['vol_raw'])
        long = long[long.vol_raw > 0]
        long.insert(0, 'window', window); long.insert(0, 'grain', grain)
        frames.append(long)
    for w in WINDOWS:
        add('D', w, r.rolling(w, min_periods=w).std() * ANN * 100)
    mo = r.groupby(r.index.to_period('M')).agg(['std', 'count'])
    mv = mo.xs('std', axis=1, level=1) * ANN * 100
    mv = mv.where(mo.xs('count', axis=1, level=1) >= 10)
    mv.index = mv.index.to_timestamp()
    add('M', 21, mv)
    yo = r.groupby(r.index.to_period('Y')).agg(['std', 'count'])
    yv = yo.xs('std', axis=1, level=1) * ANN * 100
    yv = yv.where(yo.xs('count', axis=1, level=1) >= 100)
    yv.index = yv.index.to_timestamp()
    add('Y', 252, yv)
    t = pd.concat(frames, ignore_index=True)
    t['vol_log'] = np.log(t.vol_raw)
    g = t.groupby(['grain', 'window', 'currency']).vol_log
    # normalized against each currency's full history for that grain and window
    t['vol_norm_log'] = (t.vol_log - g.transform('mean')) / g.transform('std')
    t['date'] = t.date.dt.strftime('%Y-%m-%d')
    return rates, t

def pack(t, rates):
    """Compact arrays for the page: day grain uses the 30-day window."""
    data = {'asof': str(rates.index.max().date()), 'first': str(rates.index.min().date()), 'grains': {}}
    cur_all = sorted(t.currency.unique())
    data['currencies'] = cur_all
    for grain, window in (('D', 30), ('M', 21), ('Y', 252)):
        s = t[(t.grain == grain) & (t.window == window)]
        dates = sorted(s.date.unique())
        idx = {d: i for i, d in enumerate(dates)}
        out = {}
        for meas in ('vol_raw', 'vol_norm_log'):
            p = s.pivot(index='currency', columns='date', values=meas).reindex(index=cur_all, columns=dates)
            out[meas] = [[None if (isinstance(v, float) and math.isnan(v)) else round(float(v), 2) for v in row]
                         for row in p.values]
        data['grains'][grain] = {'dates': dates, **out}
    return data

if __name__ == '__main__':
    src, outdir = sys.argv[1], sys.argv[2]
    rates, t = build(src)
    t.to_csv(f'{outdir}/fx_volatility.csv', index=False, float_format='%.4f')
    d = pack(t, rates)
    with open(f'{outdir}/fx-data.js', 'w') as f:
        f.write('window.FXDATA=' + json.dumps(d, separators=(',', ':')) + ';')
    print('rates', rates.shape, 'long rows', len(t), 'asof', d['asof'])
    cov = t[(t.grain == 'D') & (t.window == 30)].groupby('currency').date.agg(['min', 'max', 'count'])
    print(cov.to_string())
