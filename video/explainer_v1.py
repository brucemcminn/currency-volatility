"""Short explainer for Currency Volatility - Does It Travel?

Usage:
  python3 explainer.py stills OUTDIR s1:4.5 s2:3.0 ...   # PNG stills at scene:time
  python3 explainer.py render OUTDIR                      # one mp4 per scene, then joined
"""
import json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np, pandas as pd
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.collections import PolyCollection, LineCollection
from matplotlib.colors import LinearSegmentedColormap, to_rgba
from matplotlib.patches import Rectangle

for f in ['/usr/share/fonts/opentype/inter/Inter-Regular.otf', '/usr/share/fonts/opentype/inter/Inter-SemiBold.otf',
          '/usr/share/fonts/opentype/inter/Inter-Bold.otf']:
    if os.path.exists(f): font_manager.fontManager.addfont(f)
plt.rcParams['font.family'] = 'Inter'

W, H, FPS = 1920, 1080, 30
BG = '#0b0f14'; TEXT = '#e8edf2'; MUTED = '#9aa7b4'; AMBER = '#FFB347'
NODATA = '#10161d'; NOTYET = '#27313d'; EDGE = '#202a35'
cmap = LinearSegmentedColormap.from_list('v', ['#1b2733', '#3a3f5c', '#7a3b6e', '#c2415a', '#ff7a3d', '#ffd166'])
SCENES = [('s1', 5.5), ('s2', 5.5), ('s3', 5.0), ('s4', 3.5)]
CAP = {'s1': 'Each currency is compared with its own history.',
       's2': 'Most months, each country moves on its own.',
       's3': 'Then a crisis hits, and nearly every currency turns turbulent at once.'}

def clamp(x): return max(0.0, min(1.0, x))
def ease(x): x = clamp(x); return x * x * (3 - 2 * x)
def ramp(t, a, b): return ease((t - a) / (b - a))
def lerp(a, b, e): return a + (b - a) * e

# ---------- data ----------
m = pd.read_csv(os.path.join(HERE, 'data', 'fx_map_monthly.csv'), parse_dates=['date'])
m['country'] = m.country.replace({'United States': 'United States of America'})
P = m.pivot_table(index='date', columns='country', values='vol_own', aggfunc='first').sort_index()
FIRST = {c: P[c].first_valid_index() for c in P.columns}
mx = m[m.currency == 'MXN'].drop_duplicates('date').set_index('date').sort_index()
MX_VOL = mx.vol.values * 100; MX_OWN = mx.vol_own.values; MX_DATES = mx.index
N = len(MX_VOL)

# ---------- map shapes ----------
gj = json.load(open(os.path.join(HERE, 'data', 'world.geojson')))
polys, names = [], []
for f in gj['features']:
    n = f['properties']['name']
    if n == 'Antarctica': continue
    g = f['geometry']
    parts = [g['coordinates']] if g['type'] == 'Polygon' else g['coordinates'] if g['type'] == 'MultiPolygon' else []
    for poly in parts:
        r = np.array(poly[0], dtype=float)
        if r[:, 0].max() - r[:, 0].min() > 180: r[r[:, 0] < 0, 0] += 360
        polys.append(r); names.append(n)
names = np.array(names); IS_MX = names == 'Mexico'

# ---------- figure ----------
fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, facecolor=BG)
axf = fig.add_axes([0, 0, 1, 1]); axf.set_xlim(0, 1); axf.set_ylim(0, 1); axf.axis('off'); axf.set_facecolor('none')
axm = fig.add_axes([0.02, 0.15, 0.96, 0.70]); axm.set_facecolor('none')
axm.set_xlim(-170, 192); axm.set_ylim(-57, 84); axm.set_aspect('equal'); axm.axis('off')
pc = PolyCollection(polys, edgecolors=EDGE, linewidths=0.5, facecolors=NODATA); axm.add_collection(pc)
axm.set_zorder(1); axf.set_zorder(2); axf.patch.set_alpha(0)

# scene 1 geometry, figure coordinates
X0, XW = 0.08, 0.84
CY0, CH = 0.27, 0.50           # line chart area
SY, SH = 0.50, 0.10            # strip centre and height
VMAX = 60.0
xs = X0 + np.arange(N) / (N - 1) * XW
ys_line = CY0 + MX_VOL / VMAX * CH
bw = XW / (N - 1)

grid = [axf.plot([X0, X0 + XW], [CY0 + v / VMAX * CH] * 2, color='#1e2833', lw=1.2, zorder=1)[0] for v in (0, 20, 40, 60)]
glab = [axf.text(X0 - 0.008, CY0 + v / VMAX * CH, f'{v}%', color=MUTED, fontsize=15, ha='right', va='center') for v in (0, 20, 40, 60)]
years = [2000, 2005, 2010, 2015, 2020, 2025]
yx = {y: X0 + (MX_DATES.get_indexer([pd.Timestamp(f'{y}-01-01')], method='nearest')[0]) / (N - 1) * XW for y in years}
ylab = {y: axf.text(yx[y], CY0 - 0.035, str(y), color=MUTED, fontsize=15, ha='center', va='center') for y in years}
lc = LineCollection([], linewidths=3.2, zorder=3); axf.add_collection(lc)
bars = PolyCollection([], linewidths=0, zorder=2); axf.add_collection(bars)
h1 = axf.text(0.04, 0.915, 'Mexican peso', color=TEXT, fontsize=34, fontweight='bold', va='center')
h2 = axf.text(0.04, 0.865, 'Volatility each month, 1999 to 2026', color=MUTED, fontsize=20, va='center')

# legends
def legend(x, y, w):
    ax = fig.add_axes([x, y, w, 0.012]); im = ax.imshow(np.linspace(0, 1, 256)[None, :], aspect='auto', cmap=cmap)
    ax.set_xticks([]); ax.set_yticks([]); [s.set_visible(False) for s in ax.spines.values()]; ax.set_zorder(3); ax.axis('off')
    a = fig.text(x, y + 0.028, 'its calmest', color=MUTED, fontsize=15, va='center')
    b = fig.text(x + w, y + 0.028, 'its most turbulent', color=MUTED, fontsize=15, va='center', ha='right')
    return [im, a, b]
leg1 = legend(0.5 - 0.11, 0.34, 0.22)
leg2 = legend(0.03, 0.905, 0.18)

dtxt = fig.text(0.97, 0.915, '', color=TEXT, fontsize=40, ha='right', va='center', fontfamily='DejaVu Sans Mono')
mxlab = axm.text(-119, 24, 'Mexico', color=AMBER, fontsize=22, fontweight='bold', ha='right', va='center', zorder=5)
cap = fig.text(0.5, 0.075, '', color=TEXT, fontsize=36, fontweight='semibold', ha='center', va='center', zorder=6)
src = fig.text(0.97, 0.022, 'ECB euro reference rates and Federal Reserve H.10 data', color='#5d6b79', fontsize=12, ha='right')

veil = Rectangle((0, 0), 1, 1, transform=fig.transFigure, color=BG, zorder=50); fig.patches.append(veil)
e1 = fig.text(0.5, 0.55, 'Currency Volatility - Does It Travel?', color=TEXT, fontsize=64, fontweight='bold', ha='center', va='center', zorder=60)
e2 = fig.text(0.5, 0.43, 'data542.com/forex', color=AMBER, fontsize=40, ha='center', va='center', fontfamily='DejaVu Sans Mono', zorder=60)

# Mexico box in figure coordinates, for the strip-to-map move
fig.canvas.draw()
mxp = np.vstack([polys[i] for i in np.where(IS_MX)[0]])
pts = fig.transFigure.inverted().transform(axm.transData.transform(mxp))
MXB = (pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max())

# ---------- map colours ----------
def month_vals(pos):
    """vol_own by country at fractional month index pos into P (interpolated)"""
    i = int(np.floor(pos)); f = pos - i
    a = P.iloc[i]; b = P.iloc[min(i + 1, len(P) - 1)]
    v = a * (1 - f) + b * f
    v = v.where(~(a.isna() | b.isna()), a if f < 0.5 else b)
    return v.to_dict(), P.index[i if f < 0.5 else min(i + 1, len(P) - 1)]

def map_colors(vals, d, only_mx=False, k_other=1.0, k_mx=1.0, base_alpha=1.0):
    out = []
    for n, ismx in zip(names, IS_MX):
        v = vals.get(n, np.nan)
        if np.isnan(v):
            f = FIRST.get(n)
            c = to_rgba(NODATA)
            k = 0
        else:
            c = cmap(float(v)); k = k_mx if ismx else (0 if only_mx else k_other)
        base = np.array(to_rgba(NODATA)); c = np.array(c)
        rgba = base + (c - base) * k
        rgba[3] = base_alpha
        out.append(rgba)
    return out

def P_index(ts): return P.index.get_loc(pd.Timestamp(ts))
S2_START, S2_END = P_index('2005-07-01'), P_index('2008-08-01')
S3_END = P_index('2008-10-01')

def set_caption(text, alpha):
    cap.set_text(text); cap.set_alpha(alpha)

def hide_all():
    for a in grid + glab + list(ylab.values()): a.set_alpha(0)
    lc.set_segments([]); bars.set_verts([]); h1.set_alpha(0); h2.set_alpha(0)
    for a in leg1 + leg2: a.set_alpha(0)
    dtxt.set_alpha(0); mxlab.set_alpha(0); cap.set_alpha(0); src.set_alpha(0)
    pc.set_alpha(None); pc.set_facecolor([(0, 0, 0, 0)] * len(polys)); pc.set_edgecolor((0, 0, 0, 0))
    veil.set_alpha(0); e1.set_alpha(0); e2.set_alpha(0)

GRAY = np.array(to_rgba('#8a97a6'))
OWNC = np.array([cmap(float(v)) for v in MX_OWN])

def strip_verts(h, box=None):
    """bars for each month; h is bar height; box maps the strip into a target rectangle"""
    v = []
    for i in range(N):
        x = xs[i] - bw / 2; y = SY - h / 2
        q = np.array([[x, y], [x + bw, y], [x + bw, y + h], [x, y + h]])
        if box is not None:
            (e, bx0, by0, bx1, by1) = box
            tx = bx0 + (q[:, 0] - (X0 - bw / 2)) / (XW + bw) * (bx1 - bx0)
            ty = by0 + (q[:, 1] - (SY - SH / 2)) / SH * (by1 - by0)
            q = np.column_stack([lerp(q[:, 0], tx, e), lerp(q[:, 1], ty, e)])
        v.append(q)
    return v

def draw(scene, t):
    hide_all()
    if scene == 's1':
        a = ramp(t, 0, 0.4)
        h1.set_alpha(a); h2.set_alpha(a)
        col = ramp(t, 2.7, 3.7)                       # collapse progress
        for g, v in zip(grid, (0, 20, 40, 60)): g.set_alpha(a * (1 - col))
        for g in glab: g.set_alpha(a * (1 - col))
        for y, tx in ylab.items():
            tx.set_alpha(a); tx.set_y(lerp(CY0 - 0.035, SY - SH / 2 - 0.035, col))
        k = ramp(t, 0.3, 2.0) * N                     # months drawn
        rc = ramp(t, 2.0, 2.6)                        # recolour
        yy = lerp(ys_line, SY, col)
        nseg = int(np.clip(np.floor(k), 0, N - 1))
        segs = [[(xs[i], yy[i]), (xs[i + 1], yy[i + 1])] for i in range(nseg)]
        cols = [tuple(np.append((GRAY + (OWNC[i] - GRAY) * rc)[:3], 1 - ramp(t, 3.3, 3.7))) for i in range(nseg)]
        lc.set_segments(segs); lc.set_color(cols)
        bars.set_verts(strip_verts(SH * col)); bars.set_facecolor(OWNC); bars.set_alpha(col)
        for x in leg1: x.set_alpha(ramp(t, 3.7, 4.1))
        set_caption(CAP['s1'], ramp(t, 1.0, 1.4))
    elif scene == 's2':
        out = 1 - ramp(t, 0, 0.3)
        h1.set_alpha(out); h2.set_alpha(out)
        for x in leg1: x.set_alpha(out)
        for tx in ylab.values(): tx.set_alpha(out); tx.set_y(SY - SH / 2 - 0.035)
        mv = ramp(t, 0.1, 1.1)
        bars.set_verts(strip_verts(SH, (mv,) + MXB)); bars.set_facecolor(OWNC); bars.set_alpha(1 - ramp(t, 0.8, 1.2))
        pos = S2_START + (S2_END - S2_START) * ramp(t, 1.6, 5.5) if t > 1.6 else S2_START
        vals, d = month_vals(pos)
        pc.set_facecolor(map_colors(vals, d, k_other=ramp(t, 1.1, 1.6), k_mx=ramp(t, 0.8, 1.2), base_alpha=ramp(t, 0.2, 0.8)))
        pc.set_edgecolor(to_rgba(EDGE, ramp(t, 0.2, 0.8)))
        mxlab.set_alpha(ramp(t, 0.9, 1.2) * (1 - ramp(t, 2.6, 3.0)))
        for x in leg2: x.set_alpha(ramp(t, 1.1, 1.6))
        dtxt.set_text(d.strftime('%b %Y')); dtxt.set_alpha(ramp(t, 1.1, 1.6)); src.set_alpha(ramp(t, 1.1, 1.6))
        if t < 0.3: set_caption(CAP['s1'], out)
        else: set_caption(CAP['s2'], ramp(t, 0.3, 0.7))
    elif scene == 's3':
        pos = S2_END + (S3_END - S2_END) * ramp(t, 0.0, 1.6)
        vals, d = month_vals(pos)
        pc.set_facecolor(map_colors(vals, d)); pc.set_edgecolor(EDGE)
        for x in leg2: x.set_alpha(1)
        dtxt.set_text(d.strftime('%b %Y')); dtxt.set_alpha(1); src.set_alpha(1)
        if t < 0.3: set_caption(CAP['s2'], 1 - ramp(t, 0, 0.3))
        else: set_caption(CAP['s3'], ramp(t, 0.3, 0.7))
    elif scene == 's4':
        vals, d = month_vals(S3_END)
        pc.set_facecolor(map_colors(vals, d)); pc.set_edgecolor(EDGE)
        for x in leg2: x.set_alpha(1)
        dtxt.set_text(d.strftime('%b %Y')); dtxt.set_alpha(1); src.set_alpha(1); set_caption(CAP['s3'], 1)
        veil.set_alpha(ramp(t, 0, 0.6))
        e1.set_alpha(ramp(t, 0.4, 0.9)); e2.set_alpha(ramp(t, 0.6, 1.1))

def frame_rgb():
    fig.canvas.draw()
    return np.asarray(fig.canvas.buffer_rgba())[:, :, :3].tobytes()

def render(outdir):
    os.makedirs(outdir, exist_ok=True)
    files = []
    for name, dur in SCENES:
        tmp = os.path.join(outdir, f'{name}.part.mp4'); fin = os.path.join(outdir, f'{name}.mp4')
        p = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
                              '-r', str(FPS), '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18',
                              '-pix_fmt', 'yuv420p', '-r', str(FPS), tmp], stdin=subprocess.PIPE)
        n = int(round(dur * FPS))
        for i in range(n):
            draw(name, i / FPS); p.stdin.write(frame_rgb())
        p.stdin.close()
        if p.wait() != 0: sys.exit(f'ffmpeg failed on {name}')
        os.replace(tmp, fin); files.append(fin); print(name, n, 'frames', flush=True)
    lst = os.path.join(outdir, 'list.txt')
    open(lst, 'w').write(''.join(f"file '{os.path.abspath(f)}'\n" for f in files))
    out = os.path.join(outdir, 'currency-volatility-explainer.part.mp4')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy',
                    '-movflags', '+faststart', out], check=True)
    os.replace(out, out.replace('.part', ''))

if __name__ == '__main__':
    mode, outdir = sys.argv[1], sys.argv[2]
    if mode == 'stills':
        os.makedirs(outdir, exist_ok=True)
        for spec in sys.argv[3:]:
            s, t = spec.split(':'); draw(s, float(t))
            fig.savefig(os.path.join(outdir, f'{s}_{t}.png'), dpi=100, facecolor=BG)
    else:
        render(outdir)
