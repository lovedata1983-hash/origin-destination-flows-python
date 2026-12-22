import gzip

import h3
import pandas as pd
import pytest

import od_flows as od

A, B, C = (34.05, -118.25), (34.05, -118.35), (36.0, -120.0)  # C is far away, in another county
CELL = {k: h3.latlng_to_cell(*v, 7) for k, v in {'A': A, 'B': B, 'C': C}.items()}


@pytest.fixture
def paths(tmp_path):
  def write(name, text):
    with gzip.open(tmp_path / name, 'wt') as f:
      f.write(text)
    return tmp_path / name
  xwalk = 'tabblk2020,cty,blklatdd,blklondd\n' + ''.join(f'{b},{c},{p[0]},{p[1]}\n' for b, c, p in [('0001', '06037', A), ('0002', '06037', B), ('0003', '06019', C)])
  head = 'w_geocode,h_geocode,S000\n'
  return {'xwalk': write('x.csv.gz', xwalk), 'main': write('m.csv.gz', head + '0001,0001,10\n0001,0002,30\n0001,0003,5\n0003,0003,99\n'), 'aux': write('a.csv.gz', head + '0001,9999,2\n')}


def test_flows_keep_county_and_other_states(paths):
  f = od.flows_to_h3(paths, '06037').set_index(['home', 'work'])['workers'].to_dict()
  assert f == {(CELL['B'], CELL['A']): 30, (CELL['A'], CELL['A']): 10, (CELL['C'], CELL['A']): 5, (od.OUTSIDE, CELL['A']): 2}


def test_county_cells(paths):
  assert od.county_cells(paths, '06037') == {CELL['A'], CELL['B']}


def test_miles_and_shed(paths):
  f = od.flows_to_h3(paths, '06037')
  miles = od.add_miles(f).set_index('home')['miles']
  assert miles[CELL['A']] == 0 and 4.5 < miles[CELL['B']] < 7 and pd.isna(miles[od.OUTSIDE])
  cells, reach = od.commute_shed(f, CELL['A'], 0.8)
  assert set(cells['home']) == {CELL['A'], CELL['B']} and reach == pytest.approx(miles[CELL['B']])


def test_features(paths):
  t = od.cell_features(od.flows_to_h3(paths, '06037')).set_index('cell')
  a = t.loc[CELL['A']]
  assert (a['jobs'], a['residents'], a['stay_share'], a['inflow_cells']) == (47, 10, 1.0, 3)
  assert a['top_origin_share'] == pytest.approx(30 / 47)
  assert t.loc[CELL['B'], 'stay_share'] == 0


def test_desire_lines_leave_out_flows_inside_a_cell(paths):
  lines = od.desire_lines(od.flows_to_h3(paths, '06037'), min_workers=6)
  assert lines['workers'].tolist() == [30]


def test_shed_of_an_empty_cell_is_a_clear_error(paths):
  with pytest.raises(ValueError, match='no workers'):
    od.commute_shed(od.flows_to_h3(paths, '06037'), CELL['B'])
