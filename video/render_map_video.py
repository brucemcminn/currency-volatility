import json, os, sys, numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.animation import FFMpegWriter

OUT=sys.argv[1]; SUB=int(sys.argv[2]) if len(sys.argv)>2 else 3; LIMIT=int(sys.argv[3]) if len(sys.argv)>3 else 0
gj=json.load(open(os.path.join(HERE,'data','world.geojson')))
cm=pd.read_csv(os.path.join(HERE,'data','currency_map.csv'))
m=pd.read_csv(os.path.join(HERE,'data','fx_relvol_monthly.csv'),parse_dates=['date']); m=m[m.window==21]
m['vol_norm']=m['vol_own']   # color by each currency's own history
eur_all=m[m.currency=='EUR'].set_index('date').vol_norm.sort_index()
m=m.merge(cm[['currency','country']],on='currency')
p=m.pivot(index='date',columns='country',values='vol_norm').sort_index()
p.columns=[('United States of America' if c=='United States' else c) for c in p.columns]
# euro area: own currency while it exists in the data, then the euro (measured against the basket of all currencies)
eur=eur_all
JOIN={'Austria':'1999-01','Belgium':'1999-01','Finland':'1999-01','France':'1999-01','Germany':'1999-01','Ireland':'1999-01','Italy':'1999-01','Luxembourg':'1999-01','Netherlands':'1999-01','Portugal':'1999-01','Spain':'1999-01','Greece':'2001-01','Slovenia':'2007-01','Cyprus':'2008-01','Malta':'2008-01','Slovakia':'2009-01','Estonia':'2011-01','Latvia':'2014-01','Lithuania':'2015-01','Croatia':'2023-01','Bulgaria':'2026-01'}
first={c:p[c].first_valid_index() for c in p.columns}
for c,j in JOIN.items():
    own=p[c] if c in p.columns else pd.Series(np.nan,index=p.index)
    p[c]=np.where((own.isna())&(p.index>=pd.Timestamp(j+'-01')),eur.reindex(p.index),own)
p=p.copy()
dates=list(p.index)
if LIMIT: dates=dates[:LIMIT]
# polygons
polys=[];names=[]
def rings(geom):
    if geom['type']=='Polygon': return [geom['coordinates']]
    if geom['type']=='MultiPolygon': return geom['coordinates']
    return []
for f in gj['features']:
    n=f['properties']['name']
    if n=='Antarctica': continue
    for poly in rings(f['geometry']):
        r=np.array(poly[0],dtype=float)
        if r[:,0].max()-r[:,0].min()>180: r[r[:,0]<0,0]+=360
        polys.append(r); names.append(n)
names=np.array(names)
cmap=LinearSegmentedColormap.from_list('v',['#1b2733','#3a3f5c','#7a3b6e','#c2415a','#ff7a3d','#ffd166'])
norm=Normalize(0,1)
NODATA='#10161d'
NOTYET='#27313d'
BG='#0b0f14'
# (start month, last month of slow section, caption)
events=[('2008-09','2009-02','Financial crisis: Lehman Brothers fails, September 2008'),
        ('2010-05','2010-07','Euro debt crisis: first Greek bailout, May 2010'),
        ('2011-08','2011-10','Euro debt crisis spreads, August 2011'),
        ('2013-05','2013-09','Taper tantrum: emerging markets sell off, mid 2013'),
        ('2014-12','2014-12','Rouble crisis, December 2014'),
        ('2015-01','2015-02','Swiss franc cap dropped, 15 January 2015'),
        ('2016-06','2016-07','Brexit vote, June 2016'),
        ('2018-08','2018-10','Turkish lira crisis, August 2018'),
        ('2020-03','2020-05','Covid-19 markets, March 2020'),
        ('2022-02','2022-04','Russia invades Ukraine, February 2022')]
ev=[(pd.Timestamp(a+'-01'),pd.Timestamp(b+'-01'),t) for a,b,t in events]
SLOW=int(sys.argv[4]) if len(sys.argv)>4 else 18   # subframes per month inside a slow section
HOLD=30                                             # extra frames held on the first month of each event
def plan(d):
    """subframes for month d and its caption"""
    for a,b,t in ev:
        if a<=d<=b: return SLOW+(HOLD if d==a else 0), t
        if d==a-pd.offsets.MonthBegin(1): return 2*SUB, ''
    return SUB, ''

fig=plt.figure(figsize=(12.8,7.2),dpi=100,facecolor=BG)
ax=fig.add_axes([0.01,0.10,0.98,0.80]); ax.set_facecolor(BG)
ax.set_xlim(-170,192); ax.set_ylim(-57,84); ax.set_aspect('equal'); ax.axis('off')
pc=PolyCollection(polys,edgecolors='#202a35',linewidths=0.25,facecolors=NODATA); ax.add_collection(pc)
title=fig.text(0.03,0.95,'Does volatility travel?',color='#e8edf2',fontsize=22,fontweight='bold',va='center')
sub=fig.text(0.03,0.915,'How turbulent each country\'s currency was each month, compared with its own history',color='#9aa7b4',fontsize=11,va='center')
dtxt=fig.text(0.97,0.95,'',color='#e8edf2',fontsize=26,ha='right',va='center',fontfamily='monospace')
cap=fig.text(0.03,0.05,'',color='#ffd166',fontsize=19,va='center',fontweight='bold')
src=fig.text(0.97,0.03,'Sources: ECB euro reference rates, Federal Reserve H.10. data542.com/forex',color='#6c7a88',fontsize=9,ha='right')
cax=fig.add_axes([0.03,0.115,0.16,0.012]); cax.imshow(np.linspace(0,1,256)[None,:],aspect='auto',cmap=cmap)
cax.set_xticks([]);cax.set_yticks([]); 
for s in cax.spines.values(): s.set_visible(False)
fig.text(0.03,0.145,'its calmest',color='#9aa7b4',fontsize=9); fig.text(0.19,0.145,'its most turbulent',color='#9aa7b4',fontsize=9,ha='right')
CUR_DATE=[None]
def colors_for(vals):
    out=[]
    for n in names:
        v=vals.get(n,np.nan)
        if np.isnan(v):
            f=first.get(n)
            out.append(NOTYET if (f is not None and pd.notna(f) and CUR_DATE[0] is not None and CUR_DATE[0]<f) else NODATA)
        else: out.append(cmap(norm(v)))
    return out
fig.text(0.03,0.085,'\u25a0',color=NOTYET,fontsize=11,va='center'); fig.text(0.045,0.085,'no rate published yet',color='#9aa7b4',fontsize=9,va='center')
def row(i): return p.loc[dates[i]].to_dict()
ndates=len(dates)
nframes=0
writer=FFMpegWriter(fps=24,codec='libx264',extra_args=['-preset','veryfast','-crf','21','-pix_fmt','yuv420p','-movflags','+faststart'])
with writer.saving(fig,OUT,100):
    for i in range(ndates-1):
        a=row(i); b=row(i+1)
        d=dates[i]; n,c=plan(d)
        hold=HOLD if any(d==e[0] for e in ev) else 0
        for s_ in range(n):
            t=max(0,s_-hold)/(n-hold)          # hold the event month first, then move on
            vals={}
            for nm in set(a)|set(b):
                va=a.get(nm,np.nan); vb=b.get(nm,np.nan)
                vals[nm]=va*(1-t)+vb*t if not(np.isnan(va) or np.isnan(vb)) else (va if t<0.5 else vb)
            CUR_DATE[0]=d
            pc.set_facecolor(colors_for(vals))
            dtxt.set_text(d.strftime('%b %Y')); cap.set_text(c)
            writer.grab_frame(); nframes+=1
print('frames',nframes, 'seconds', round(nframes/24,1))
