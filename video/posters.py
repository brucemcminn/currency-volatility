import sys
sys.argv = ['x']
import explainer_v2 as X
from matplotlib.patches import Circle, Polygon, Rectangle
import numpy as np
fig, axf = X.fig, X.axf
TXT = 'How the map is colored, in 38 seconds'
# play glyph
ring = Circle((0.5, 0.56), 0.045, transform=None)
def glyph(cx, cy, alpha=1):
    r = 0.05
    c = X.Ellipse((cx, cy), 2 * r, 2 * r * X.ASP, fc=(0.04, 0.06, 0.08, 0.75), ec=X.AMBER, lw=4, zorder=70)
    t = Polygon([[cx - 0.014, cy - 0.026 * X.ASP / 1.0 * 0.55], [cx - 0.014, cy + 0.026 * X.ASP * 0.55], [cx + 0.022, cy]],
                closed=True, fc=X.AMBER, ec='none', zorder=71)
    axf.add_patch(c); axf.add_patch(t); return [c, t]
def save(name):
    fig.savefig(f'posters/{name}.png', dpi=100, facecolor=X.BG)

import os; os.makedirs('posters', exist_ok=True)

# 1: clean crisis map, no ring or timeline, dimmed, glyph and text
X.draw('s5', 4.5)
X.cap.set_alpha(0); X.marker.set_alpha(0); X.mx_ring.set_alpha(0); X.link.set_alpha(0)
X.bars.set_alpha(0); X.peso_lab.set_alpha(0)
for t in X.ylab.values(): t.set_alpha(0)
veil = Rectangle((0, 0), 1, 1, transform=fig.transFigure, color=X.BG, alpha=0.45, zorder=40); fig.patches.append(veil)
g = glyph(0.5, 0.56)
lab = fig.text(0.5, 0.075, TXT, color=X.TEXT, fontsize=32, fontweight='semibold', ha='center', va='center', zorder=80)
save('poster1'); veil.set_alpha(0); [x.remove() for x in g]; lab.set_alpha(0)

# 2: opening chart with the circled spike, glyph and text in place of the caption
X.draw('s1', 5.5); X.cap.set_text(TXT); X.cap.set_alpha(1)
g = glyph(0.62, 0.62)
save('poster2'); [x.remove() for x in g]

# 3: crisis frame with ring and timeline, caption replaced
X.draw('s5', 4.5); X.cap.set_text(TXT); X.cap.set_alpha(1)
g = glyph(0.5, 0.56)
save('poster3'); [x.remove() for x in g]
