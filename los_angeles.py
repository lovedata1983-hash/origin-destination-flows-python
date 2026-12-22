"""Worked example: LODES 2024 commuting flows for Los Angeles County on H3 cells.

  python los_angeles.py

Downloads about 100 MB into data/raw on the first run. Writes results/, data/sample/ and images/.
"""
import pathlib

import h3
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.collections import LineCollection

import od_flows as od

ROOT = pathlib.Path(__file__).resolve().parent
for folder in ('results', 'data/sample', 'images'):
  (ROOT / folder).mkdir(parents=True, exist_ok=True)
COUNTY, RESOLUTION = '06037', 7
PLACES = {'Downtown Los Angeles (7th St and Figueroa St)': (34.0494, -118.2587), 'East of LAX airport': h3.cell_to_latlng('8729a19b4ffffff'), 'Downtown Santa Monica': (34.0157, -118.4945),
          'Downtown Long Beach': (33.7701, -118.1937), 'Downtown Burbank': (34.1816, -118.3082)}

paths = od.download_lodes('CA', 2024, folder=ROOT / 'data/raw')
flows = od.flows_to_h3(paths, COUNTY, RESOLUTION)
county = od.county_cells(paths, COUNTY, RESOLUTION)
flows.to_parquet(ROOT / 'data/sample/la_commute_flows_h3_r7_2024.parquet', compression='zstd', index=False)

f = od.add_miles(flows)
known = f[f['miles'].notna()]
total = int(f['workers'].sum())
summary = {'workers': total, 'cell pairs': len(f), 'workers from another state': int(f.loc[f['home'] == od.OUTSIDE, 'workers'].sum()),
           'median miles (straight line)': round(od.weighted_quantile(known['miles'], known['workers'], 0.5), 1)}
for miles in (25, 50, 100, 200):
  summary[f'share over {miles} miles'] = round(known.loc[known['miles'] > miles, 'workers'].sum() / known['workers'].sum(), 4)
for q in (0.5, 0.9):
  pairs = np.sort(f['workers'])[::-1].cumsum()
  summary[f'share of cell pairs that hold {q:.0%} of workers'] = round((np.searchsorted(pairs, q * total) + 1) / len(f), 4)
summary['share of cell pairs with one worker'] = round((f['workers'] == 1).mean(), 4)
pd.Series(summary).rename('value').rename_axis('measure').to_csv(ROOT / 'results/summary.csv')
print(pd.Series(summary).to_string())

features = od.cell_features(flows)
features = features[features['cell'].isin(county)].sort_values('jobs', ascending=False)
features.round(4).to_csv(ROOT / 'results/cell_features.csv', index=False)

rows = []
for name, (lat, lon) in PLACES.items():
  cell = h3.latlng_to_cell(lat, lon, RESOLUTION)
  row = features.set_index('cell').loc[cell]
  entry = {'place': name, 'cell': cell, 'jobs': int(row['jobs']), 'residents': int(row['residents'])}
  within_50 = known[(known['work'] == cell) & (known['miles'] <= 50)]
  for share in (0.5, 0.8):
    cells, miles = od.commute_shed(flows, cell, share)
    entry[f'miles_{int(share * 100)}pct'] = round(miles, 1)
    entry[f'miles_{int(share * 100)}pct_under_50'] = round(od.weighted_quantile(within_50['miles'], within_50['workers'], share), 1)
  entry['stay_share'] = round(row['stay_share'], 3)
  rows.append(entry)
sheds = pd.DataFrame(rows)
sheds.to_csv(ROOT / 'results/commute_sheds.csv', index=False)
print(sheds.to_string(index=False))

lines = od.desire_lines(known[known['miles'] <= 50], min_workers=100)
lines.to_file(ROOT / 'results/desire_lines_100_workers.geojson', driver='GeoJSON', COORDINATE_PRECISION=4)
print('desire lines with 100 workers or more:', len(lines), 'workers on them:', int(lines['workers'].sum()))

fig, ax = plt.subplots(figsize=(12, 8.2), dpi=130)
draw = lines.sort_values('workers')
size = draw['workers'].to_numpy()
ax.add_collection(LineCollection([np.array(g.coords) for g in draw.geometry], linewidths=0.4 + 3.2 * size / size.max(), colors='#1F5FA8', alpha=np.clip(0.12 + size / size.max(), 0, 0.9)))
for name, (lat, lon) in PLACES.items():
  short = name.split(' (')[0].replace('Downtown Los Angeles', 'Downtown LA')
  ax.plot(lon, lat, 'o', color='#D9481F', ms=6, zorder=3)
  ax.annotate(short, (lon, lat), xytext=(0, -15 if 'Beach' in name or 'LAX' in name or 'Monica' in name else 10), textcoords='offset points', fontsize=10.5, fontweight='bold', ha='center',
              zorder=4, bbox={'facecolor': 'white', 'alpha': 0.85, 'edgecolor': 'none', 'pad': 1.5})
ax.set_xlim(-118.72, -117.72)
ax.set_ylim(33.68, 34.36)
ax.set_aspect(1 / np.cos(np.radians(34)))
ax.set_axis_off()
ax.set_title('Commuting flows in the Los Angeles basin, 2024', loc='left', fontsize=16, fontweight='bold', pad=26)
ax.text(0, 1.012, 'Each line joins a home cell to a work cell with 100 workers or more (H3 resolution 7). Wider line: more workers.', transform=ax.transAxes, fontsize=11, color='#444444')
SOURCE = 'Data: US Census Bureau, LEHD Origin-Destination Employment Statistics (LODES) 8.5,\nprimary jobs, 2024. Flows under 50 miles that start or end in Los Angeles County.'
ax.text(0, -0.02, SOURCE, va='top', transform=ax.transAxes, fontsize=8.5, color='#666666')
fig.savefig(ROOT / 'images/la-desire-lines.png', bbox_inches='tight', facecolor='white')
