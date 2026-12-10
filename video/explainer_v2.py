"""Explainer, version 2: slower, with the peso strip kept under the map as a timeline.

Usage:
  python3 explainer_v2.py stills OUTDIR s1:4.5 s3:3.0 ...
  python3 explainer_v2.py render OUTDIR
"""
import json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
import numpy as np, pandas as pd
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.collections import PolyCollection, LineCollection
from matplotlib.colors import LinearSegmentedColormap, to_rgba
from matplotlib.patches import Rectangle, Ellipse

for f in ['/usr/share/fonts/opentype/inter/Inter-Regular.otf', '/usr/share/fonts/opentype/inter/Inter-SemiBold.otf',
          '/usr/share/fonts/opentype/inter/Inter-Bold.otf']:
    if os.path.exists(f): font_manager.fontManager.addfont(f)
plt.rcParams['font.family'] = 'Inter'

W, H, FPS = 1920, 1080, 30
ASP = W / H
BG = '#0b0f14'; TEXT = '#e8edf2'; MUTED = '#9aa7b4'; AMBER = '#FFB347'
NODATA = '#10161d'; EDGE = '#202a35'
cmap = LinearSegmentedColormap.from_list('v', ['#1b2733', '#3a3f5c', '#7a3b6e', '#c2415a', '#ff7a3d', '#ffd166'])
SCENES = [('s1', 6.0), ('s2', 6.0), ('s3', 5.5), ('s4', 6.5), ('s5', 5.0), ('s6', 5.5), ('s7', 3.5)]
CAP = {'s1': "This is the Mexican peso's volatility each month since 1999.",
       's2': "Each month is colored by where it ranks in the peso's own history.",
       's3': "On the map, Mexico takes that month's color.",
       's4': 'Every country is colored the same way. Most months, each moves on its own.',
       's5': 'Then a crisis hits, and nearly every currency turns turbulent at once.',
       's6': 'Then they drift apart again.'}

def clamp(x): return max(0.0, min(1.0, x))
def ease(x): x = clamp(x); return x * x * (3 - 2 * x)
def ramp(t, a, b): return ease((t - a) / (b - a))
def lerp(a, b, e): return a + (b - a) * e

# ---------- data ----------
m = pd.read_csv(os.path.join(HERE, 'data', 'fx_map_monthly.csv'), parse_dates=['date'])
m['country'] = m.country.replace({'United States': 'United States of America'})
P = m.pivot_table(index='date', columns='country', values='vol_own', aggfunc='first').sort_index()
mx = m[m.currency == 'MXN'].drop_duplicates('date').set_index('date').sort_index()
MX_VOL = mx.vol.values * 100; MX_OWN = mx.vol_own.values; MX_DATES = mx.index
N = len(MX_VOL)
assert (MX_DATES == P.index).all()
I_OCT08 = P.index.get_loc(pd.Timestamp('2008-10-01'))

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
axm = fig.add_axes([0.02, 0.25, 0.96, 0.62]); axm.set_facecolor('none')
axm.set_xlim(-170, 192); axm.set_ylim(-57, 84); axm.set_aspect('equal'); axm.axis('off')
pc = PolyCollection(polys, edgecolors=EDGE, linewidths=0.5, facecolors=NODATA); axm.add_collection(pc)
axf = fig.add_axes([0, 0, 1, 1]); axf.set_xlim(0, 1); axf.set_ylim(0, 1); axf.axis('off'); axf.patch.set_alpha(0)
axm.set_zorder(1); axf.set_zorder(2)

X0, XW = 0.08, 0.84
CY0, CH = 0.27, 0.50            # line chart
SY, SH = 0.50, 0.10             # strip in scenes 1-2
BY, BH = 0.195, 0.034           # strip as timeline under the map
VMAX = 60.0
xs = X0 + np.arange(N) / (N - 1) * XW
ys_line = CY0 + MX_VOL / VMAX * CH
bw = XW / (N - 1)

grid = [axf.plot([X0, X0 + XW], [CY0 + v / VMAX * CH] * 2, color='#1e2833', lw=1.2, zorder=1)[0] for v in (0, 20, 40, 60)]
glab = [axf.text(X0 - 0.008, CY0 + v / VMAX * CH, f'{v}%', color=MUTED, fontsize=15, ha='right', va='center') for v in (0, 20, 40, 60)]
years = [2000, 2005, 2010, 2015, 2020, 2025]
yx = {y: xs[MX_DATES.get_indexer([pd.Timestamp(f'{y}-01-01')], method='nearest')[0]] for y in years}
ylab = {y: axf.text(yx[y], CY0 - 0.035, str(y), color=MUTED, fontsize=15, ha='center', va='center') for y in years}
lc = LineCollection([], linewidths=3.2, zorder=3); axf.add_collection(lc)
bars = PolyCollection([], linewidths=0, zorder=2); axf.add_collection(bars)
h1 = axf.text(0.04, 0.915, 'Mexican peso', color=TEXT, fontsize=34, fontweight='bold', va='center')
h2 = axf.text(0.04, 0.865, 'Volatility each month, 1999 to 2026', color=MUTED, fontsize=20, va='center')

spike = Ellipse((0, 0), 0.03, 0.03 * ASP, fill=False, ec=AMBER, lw=3, zorder=6); axf.add_patch(spike)
spike_lab = axf.text(0, 0, 'Oct 2008', color=AMBER, fontsize=22, fontweight='bold', va='center', zorder=6)

def legend(x, y, w):
    ax = fig.add_axes([x, y, w, 0.012]); im = ax.imshow(np.linspace(0, 1, 256)[None, :], aspect='auto', cmap=cmap)
    ax.axis('off'); ax.set_zorder(3)
    a = fig.text(x, y + 0.028, 'its calmest', color=MUTED, fontsize=15, va='center')
    b = fig.text(x + w, y + 0.028, 'its most turbulent', color=MUTED, fontsize=15, va='center', ha='right')
    return [im, a, b]
leg1 = legend(0.5 - 0.11, 0.33, 0.22)
leg2 = legend(0.03, 0.905, 0.18)

dtxt = fig.text(0.97, 0.915, '', color=TEXT, fontsize=40, ha='right', va='center', fontfamily='DejaVu Sans Mono')
peso_lab = axf.text(X0 - 0.008, BY, 'Mexican\npeso', color=MUTED, fontsize=13, ha='right', va='center', linespacing=1.0)
marker = Rectangle((0, 0), 0, 0, fill=False, ec=TEXT, lw=2.2, zorder=7); axf.add_patch(marker)
mx_ring = Ellipse((0, 0), 0, 0, fill=False, ec=AMBER, lw=3, zorder=7); axf.add_patch(mx_ring)
link, = axf.plot([], [], color=AMBER, lw=1.8, zorder=6)
cap = fig.text(0.5, 0.075, '', color=TEXT, fontsize=32, fontweight='semibold', ha='center', va='center', zorder=8)
src = fig.text(0.97, 0.022, 'ECB euro reference rates and Federal Reserve H.10 data', color='#5d6b79', fontsize=12, ha='right')

veil = Rectangle((0, 0), 1, 1, transform=fig.transFigure, color=BG, zorder=50); fig.patches.append(veil)
e1 = fig.text(0.5, 0.55, 'Currency Volatility - Does It Travel?', color=TEXT, fontsize=64, fontweight='bold', ha='center', va='center', zorder=60)
e2 = fig.text(0.5, 0.43, 'data542.com/forex', color=AMBER, fontsize=40, ha='center', va='center', fontfamily='DejaVu Sans Mono', zorder=60)

fig.canvas.draw()
mxp = max((polys[i] for i in np.where(IS_MX)[0]), key=len)
pts = fig.transFigure.inverted().transform(axm.transData.transform(mxp))
MXB = (pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max())
MXC = ((MXB[0] + MXB[2]) / 2, (MXB[1] + MXB[3]) / 2)
MXR = max(MXB[2] - MXB[0], (MXB[3] - MXB[1]) / ASP) / 2 + 0.008   # ring radius in x units

# ---------- helpers ----------
def month_pos(ts): return P.index.get_loc(pd.Timestamp(ts))
def month_vals(pos):
    i = int(np.floor(pos)); f = pos - i
    a = P.iloc[i]; b = P.iloc[min(i + 1, len(P) - 1)]
    v = a * (1 - f) + b * f
    v = v.where(~(a.isna() | b.isna()), a if f < 0.5 else b)
    return v.to_dict(), P.index[int(round(pos))]

def map_colors(vals, k_other=1.0, k_mx=1.0, base_alpha=1.0):
    base = np.array(to_rgba(NODATA)); out = []
    for n, ismx in zip(names, IS_MX):
        v = vals.get(n, np.nan)
        if np.isnan(v): c, k = base, 0
        else: c, k = np.array(cmap(float(v))), (k_mx if ismx else k_other)
        rgba = base + (c - base) * k; rgba[3] = base_alpha; out.append(rgba)
    return out

OWNC = np.array([cmap(float(v)) for v in MX_OWN])
GRAY = np.array(to_rgba('#8a97a6'))

def strip_verts(yc, h, box=None):
    v = []
    for i in range(N):
        x = xs[i] - bw / 2
        v.append(np.array([[x, yc - h / 2], [x + bw, yc - h / 2], [x + bw, yc + h / 2], [x, yc + h / 2]]))
    return v

def ring(e, cx, cy, r, alpha):
    e.set_center((cx, cy)); e.width = 2 * r; e.height = 2 * r * ASP; e.set_alpha(alpha)

def set_caption(key_out, key_in, t, a=0.3, b=0.7):
    if key_out and t < a: cap.set_text(CAP[key_out]); cap.set_alpha(1 - ramp(t, 0, a))
    else: cap.set_text(CAP[key_in]); cap.set_alpha(ramp(t, a, b) if key_out else ramp(t, 0.8, 1.2))

def show_timeline(pos, alpha=1.0, link_a=1.0, ring_a=1.0, ring_r=None):
    """bottom strip with marker at fractional month pos, ring on Mexico, link between them"""
    bars.set_verts(strip_verts(BY, BH)); bars.set_facecolor(OWNC); bars.set_alpha(alpha)
    for y, tx in ylab.items(): tx.set_alpha(alpha); tx.set_y(BY - BH / 2 - 0.022); tx.set_fontsize(13)
    peso_lab.set_alpha(alpha)
    mx_x = X0 + pos / (N - 1) * XW
    mw = bw * 3
    marker.set_bounds(mx_x - mw / 2, BY - BH / 2 - 0.006, mw, BH + 0.012); marker.set_alpha(alpha)
    ring(mx_ring, MXC[0], MXC[1], ring_r or MXR, ring_a)
    rx, ry = MXC[0], MXC[1] - (ring_r or MXR) * ASP
    top = BY + BH / 2 + 0.006
    link.set_data([mx_x, lerp(mx_x, rx, 1.0)], [top, ry]); link.set_alpha(link_a * alpha)

def hide_all():
    for a in grid + glab: a.set_alpha(0)
    for tx in ylab.values(): tx.set_alpha(0); tx.set_fontsize(15)
    lc.set_segments([]); bars.set_verts([]); h1.set_alpha(0); h2.set_alpha(0)
    for a in leg1 + leg2: a.set_alpha(0)
    spike.set_alpha(0); spike_lab.set_alpha(0); marker.set_alpha(0); mx_ring.set_alpha(0); link.set_alpha(0)
    peso_lab.set_alpha(0); dtxt.set_alpha(0); cap.set_alpha(0); src.set_alpha(0)
    pc.set_facecolor([(0, 0, 0, 0)] * len(polys)); pc.set_edgecolor((0, 0, 0, 0))
    veil.set_alpha(0); e1.set_alpha(0); e2.set_alpha(0)

def chart_frame(t_draw, rc, col, a, spike_a):
    """line chart; t_draw 0..1 drawn, rc recolour 0..1, col collapse 0..1"""
    h1.set_alpha(a); h2.set_alpha(a)
    for g in grid + glab: g.set_alpha(a * (1 - col))
    for tx in ylab.values(): tx.set_alpha(a); tx.set_y(lerp(CY0 - 0.035, SY - SH / 2 - 0.035, col))
    k = t_draw * N
    yy = lerp(ys_line, SY, col)
    nseg = int(np.clip(np.floor(k), 0, N - 1))
    segs = [[(xs[i], yy[i]), (xs[i + 1], yy[i + 1])] for i in range(nseg)]
    lc.set_segments(segs)
    lc.set_color([tuple(np.append((GRAY + (OWNC[i] - GRAY) * rc)[:3], 1 - ramp(col, 0.6, 1.0))) for i in range(nseg)])
    bars.set_verts(strip_verts(SY, SH * col)); bars.set_facecolor(OWNC); bars.set_alpha(col)
    cx, cy = xs[I_OCT08], yy[I_OCT08]
    r = lerp(0.022, 0.018, col)
    ring(spike, cx, lerp(cy, SY, col), r, spike_a)
    spike_lab.set_position((cx + r + 0.008, lerp(cy, SY, col) + lerp(0, SH / 2 + 0.03, col))); spike_lab.set_alpha(spike_a)

M0 = month_pos('2005-07-01'); M1 = month_pos('2006-06-01'); M2 = month_pos('2008-08-01')
M3 = month_pos('2008-10-01'); M4 = month_pos('2010-03-01')

def draw(scene, t):
    hide_all()
    if scene == 's1':
        chart_frame(ramp(t, 0.3, 3.3), 0, 0, ramp(t, 0, 0.5), ramp(t, 3.6, 4.1))
        set_caption(None, 's1', t)
    elif scene == 's2':
        chart_frame(1, ramp(t, 0.5, 1.3), ramp(t, 1.6, 2.8), 1, 1)
        for x in leg1: x.set_alpha(ramp(t, 2.8, 3.2))
        set_caption('s1', 's2', t)
    elif scene == 's3':
        out = 1 - ramp(t, 0, 0.4)
        h1.set_alpha(out); h2.set_alpha(out)
        for x in leg1: x.set_alpha(out)
        spike.set_alpha(out); spike_lab.set_alpha(out)
        sl = ramp(t, 0.2, 1.4)
        yc = lerp(SY, BY, sl); hh = lerp(SH, BH, sl)
        bars.set_verts(strip_verts(yc, hh)); bars.set_facecolor(OWNC); bars.set_alpha(1)
        for tx in ylab.values(): tx.set_alpha(1); tx.set_y(yc - hh / 2 - lerp(0.035, 0.022, sl)); tx.set_fontsize(lerp(15, 13, sl))
        ring(spike, xs[I_OCT08], yc, lerp(0.018, 0.012, sl), out)
        pos = M0 + (M1 - M0) * ramp(t, 2.3, 5.3)
        vals, d = month_vals(pos)
        mk = ramp(t, 1.3, 1.8)
        pc.set_facecolor(map_colors(vals, k_other=0, k_mx=ramp(t, 1.5, 2.0), base_alpha=ramp(t, 0.6, 1.4)))
        pc.set_edgecolor(to_rgba(EDGE, ramp(t, 0.6, 1.4)))
        if t > 1.3:
            show_timeline(pos, 1, link_a=ramp(t, 1.6, 2.1), ring_a=ramp(t, 1.5, 2.0))
            marker.set_alpha(mk); peso_lab.set_alpha(mk)
        dtxt.set_text(d.strftime('%b %Y')); dtxt.set_alpha(ramp(t, 1.5, 2.0))
        set_caption('s2', 's3', t)
    elif scene == 's4':
        pos = M1 + (M2 - M1) * ramp(t, 1.0, 6.5)
        vals, d = month_vals(pos)
        pc.set_facecolor(map_colors(vals, k_other=ramp(t, 0.0, 0.8))); pc.set_edgecolor(EDGE)
        show_timeline(pos)
        for x in leg2: x.set_alpha(ramp(t, 0, 0.8))
        dtxt.set_text(d.strftime('%b %Y')); dtxt.set_alpha(1); src.set_alpha(ramp(t, 0, 0.8))
        set_caption('s3', 's4', t)
    elif scene == 's5':
        pos = M2 + (M3 - M2) * ramp(t, 0.0, 2.0)
        vals, d = month_vals(pos)
        pc.set_facecolor(map_colors(vals)); pc.set_edgecolor(EDGE)
        show_timeline(pos)
        for x in leg2: x.set_alpha(1)
        dtxt.set_text(d.strftime('%b %Y')); dtxt.set_alpha(1); src.set_alpha(1)
        set_caption('s4', 's5', t)
    elif scene == 's6':
        pos = M3 + (M4 - M3) * ramp(t, 0.4, 5.2)
        vals, d = month_vals(pos)
        pc.set_facecolor(map_colors(vals)); pc.set_edgecolor(EDGE)
        show_timeline(pos, link_a=1 - ramp(t, 0.3, 0.9), ring_a=1 - ramp(t, 0.3, 0.9))
        for x in leg2: x.set_alpha(1)
        dtxt.set_text(d.strftime('%b %Y')); dtxt.set_alpha(1); src.set_alpha(1)
        set_caption('s5', 's6', t)
    elif scene == 's7':
        vals, d = month_vals(M4)
        pc.set_facecolor(map_colors(vals)); pc.set_edgecolor(EDGE)
        show_timeline(M4, link_a=0, ring_a=0)
        for x in leg2: x.set_alpha(1)
        dtxt.set_text(d.strftime('%b %Y')); dtxt.set_alpha(1); src.set_alpha(1)
        cap.set_text(CAP['s6']); cap.set_alpha(1)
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
    out = os.path.join(outdir, 'currency-volatility-explainer-v2.part.mp4')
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
