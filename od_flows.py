"""Origin-destination flows in Python: LODES commuting flows between census blocks, rolled up to H3 cells."""
from __future__ import annotations

import pathlib

import duckdb
import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import requests
import shapely

LODES = 'https://lehd.ces.census.gov/data/lodes/LODES8'
OUTSIDE = 'other state'  # home cell of people who commute in from another state


def download_lodes(state: str, year: int, job_type: str = 'JT01', folder: str | pathlib.Path = 'data/raw') -> dict[str, pathlib.Path]:
  """Download the flow files (main and aux) and the block crosswalk of one state.

  JT01 counts each worker once, at their primary job. JT00 counts every job.
  """
  folder = pathlib.Path(folder)
  folder.mkdir(parents=True, exist_ok=True)
  st = state.lower()
  names = {'main': f'od/{st}_od_main_{job_type}_{year}.csv.gz', 'aux': f'od/{st}_od_aux_{job_type}_{year}.csv.gz', 'xwalk': f'{st}_xwalk.csv.gz'}
  paths = {}
  for key, name in names.items():
    path = folder / name.split('/')[-1]
    if not path.exists():
      partial = path.with_suffix('.part')
      with requests.get(f'{LODES}/{st}/{name}', headers={'User-Agent': 'origin-destination-flows-python/0.1'}, stream=True, timeout=120) as r:
        r.raise_for_status()
        with partial.open('wb') as f:
          for chunk in r.iter_content(1 << 20):
            f.write(chunk)
      partial.replace(path)
    paths[key] = path
  return paths


def flows_to_h3(paths: dict[str, pathlib.Path], county: str | None = None, resolution: int = 7) -> pd.DataFrame:
  """Sum block-to-block flows to home cell, work cell and workers.

  county is the five-digit FIPS code ('06037' for Los Angeles County): keeps flows that start or end there.
  Each block counts in the cell that holds its internal point. Homes in another state become OUTSIDE.
  """
  con = duckdb.connect()
  blocks = con.sql(f"SELECT tabblk2020 AS block, cty, blklatdd AS lat, blklondd AS lon FROM read_csv('{paths['xwalk'].as_posix()}', all_varchar=true)").df()
  blocks['cell'] = [h3.latlng_to_cell(float(a), float(b), resolution) for a, b in zip(blocks['lat'], blocks['lon'], strict=True)]
  con.register('blocks', blocks[['block', 'cty', 'cell']])
  read = "SELECT w_geocode, h_geocode, CAST(S000 AS INTEGER) AS workers FROM read_csv('{}', all_varchar=true)"
  od = f'({read.format(paths["main"].as_posix())} UNION ALL {read.format(paths["aux"].as_posix())})'
  where = f"WHERE w.cty = '{county}' OR h.cty = '{county}'" if county else ''
  return con.sql(f"""
    SELECT coalesce(h.cell, '{OUTSIDE}') AS home, w.cell AS work, CAST(sum(od.workers) AS INTEGER) AS workers
    FROM {od} od JOIN blocks w ON w.block = od.w_geocode LEFT JOIN blocks h ON h.block = od.h_geocode
    {where} GROUP BY ALL ORDER BY workers DESC, home, work""").df()


def county_cells(paths: dict[str, pathlib.Path], county: str, resolution: int = 7) -> set[str]:
  """Cells that hold at least one census block of the county. Features are complete for these cells only, apart
  from cells on the county line, which also miss flows between two places outside the county."""
  b = duckdb.sql(f"SELECT blklatdd AS lat, blklondd AS lon FROM read_csv('{paths['xwalk'].as_posix()}', all_varchar=true) WHERE cty = '{county}'").df()
  return {h3.latlng_to_cell(float(a), float(o), resolution) for a, o in zip(b['lat'], b['lon'], strict=True)}


def _lonlat(cells: pd.Series) -> np.ndarray:
  points = {c: h3.cell_to_latlng(c)[::-1] for c in cells.unique()}
  return np.array([points[c] for c in cells]).reshape(-1, 2)


def add_miles(flows: pd.DataFrame) -> pd.DataFrame:
  """Add straight-line miles between the cell centers. Flows from another state get no distance."""
  out = flows.copy()
  known = out['home'] != OUTSIDE
  a, b = np.radians(_lonlat(out.loc[known, 'home'])), np.radians(_lonlat(out.loc[known, 'work']))
  s = np.sin((b[:, 1] - a[:, 1]) / 2) ** 2 + np.cos(a[:, 1]) * np.cos(b[:, 1]) * np.sin((b[:, 0] - a[:, 0]) / 2) ** 2
  out.loc[known, 'miles'] = 2 * 3958.7613 * np.arcsin(np.sqrt(s))
  return out


def weighted_quantile(values: pd.Series, weights: pd.Series, q: float) -> float:
  order = np.argsort(values.to_numpy())
  cumulative = np.cumsum(weights.to_numpy()[order])
  return float(values.to_numpy()[order][np.searchsorted(cumulative, q * cumulative[-1])])


def desire_lines(flows: pd.DataFrame, min_workers: int = 1) -> gpd.GeoDataFrame:
  """Straight lines from home cell to work cell, for mapping. Flows inside one cell have no line."""
  keep = flows[(flows['home'] != OUTSIDE) & (flows['home'] != flows['work']) & (flows['workers'] >= min_workers)]
  lines = shapely.linestrings(np.stack([_lonlat(keep['home']), _lonlat(keep['work'])], axis=1))
  return gpd.GeoDataFrame(keep.reset_index(drop=True), geometry=lines, crs='EPSG:4326')


def commute_shed(flows: pd.DataFrame, work: str | list[str], share: float = 0.5) -> tuple[pd.DataFrame, float]:
  """The nearest home cells that together hold the given share of the workers of a place, and how many miles out they reach."""
  work = [work] if isinstance(work, str) else work
  here = add_miles(flows[flows['work'].isin(work) & (flows['home'] != OUTSIDE)])
  if here.empty:
    raise ValueError('no workers with a known home in these work cells')
  miles = weighted_quantile(here['miles'], here['workers'], share)
  return here[here['miles'] <= miles].sort_values('workers', ascending=False).reset_index(drop=True), miles


def cell_features(flows: pd.DataFrame) -> pd.DataFrame:
  """One row per cell with the features a site or demand model can use.

  residents        workers who live in the cell and work in the state: the files of one state do not hold
                   residents who work in another state
  jobs             workers whose primary job is in the cell
  jobs_per_resident_worker
  stay_share       share of resident workers who also work in the cell
  inflow_cells     number of home cells that send at least one worker
  top_origin_share share of the jobs held by the largest single home cell (the cell itself included)
  median_miles_in  median straight-line distance from home for the people who work in the cell
  """
  f = add_miles(flows)
  inside = f[f['home'] != OUTSIDE]
  out = pd.DataFrame({'residents': inside.groupby('home')['workers'].sum(), 'jobs': f.groupby('work')['workers'].sum()}).fillna(0).astype(int)
  stay = inside[inside['home'] == inside['work']].set_index('home')['workers']
  has_jobs, has_residents = out['jobs'].replace(0, np.nan), out['residents'].replace(0, np.nan)
  out['jobs_per_resident_worker'] = out['jobs'] / has_residents
  out['stay_share'] = stay.reindex(out.index).fillna(0) / has_residents
  out['inflow_cells'] = inside.groupby('work')['home'].nunique().reindex(out.index).fillna(0).astype(int)
  out['top_origin_share'] = inside.groupby('work')['workers'].max().reindex(out.index) / has_jobs
  out['median_miles_in'] = pd.Series({w: weighted_quantile(g['miles'], g['workers'], 0.5) for w, g in inside.groupby('work')})
  return out.rename_axis('cell').reset_index()
