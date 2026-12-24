# Origin-destination flows in Python: commuting flow data from LODES to H3 cells

You can get free origin-destination data for US cities from the Census Bureau's LODES files: the number of workers per pair of home block and work block. This repository downloads them, rolls the blocks up to H3 cells and gives you an origin-destination matrix, desire lines and commute sheds in Python.

```python
import pandas as pd

flows = pd.read_parquet('data/sample/la_commute_flows_h3_r7_2024.parquet')   # home cell, work cell, workers
```

The sample is in the repository (1.8 MB): all 2024 flows that start or end in Los Angeles County, 1,074,676 pairs of cells and 5,028,485 workers.

![Map of lines between home and work cells in the Los Angeles basin. The thickest bundles run to downtown Los Angeles and the west side.](images/la-desire-lines.png)

## Who is this for?

Data scientists who work on site selection, transport planning or demand models in the US. Use it to:

- Build an origin-destination matrix between zones
- Draw desire lines and commute sheds for a site
- Make features for a demand model from home and work flows

## Where can I get origin-destination matrix data for a city?

| Source | What a row is | Good for | Cost |
|:--|:--|:--|:--|
| LODES (US Census Bureau) | Workers per home block and work block, one file per state and year | Commuting, labor sheds, daytime population | Free |
| CTPP (Census Transportation Planning Products) | Commuters per home and work area from a survey, with travel mode | Commuting by car, transit or on foot | Free |
| National Household Travel Survey | Trips of a sample of households, plus trip tables between 583 large US zones | Trip purposes and long-distance flows, too coarse within a city | Free |
| [TomTom O/D Analysis](https://docs.tomtom.com/od-analysis/documentation/v1/product-information/introduction?utm_source=github&utm_medium=referral&utm_content=origin-destination-flows-python) | Vehicle trips between regions you draw, for the dates and hours you pick | All trips by hour, through traffic | Paid, with a 30-day free trial |

Start with LODES when the question is about work. Use trip data when it is about shoppers, visitors, weekends or hours.

## How do I build commuting flows between zones?

```bash
git clone https://github.com/lovedata1983-hash/origin-destination-flows-python.git && cd origin-destination-flows-python
pip install -r requirements.txt
python los_angeles.py
```

For your own county, change the state and the five-digit county code:

```python
import od_flows as od

paths = od.download_lodes('TX', 2024)                    # main file, out-of-state file and block crosswalk
flows = od.flows_to_h3(paths, county='48201', resolution=7)   # Harris County
```

Three details decide whether the matrix is right:

1. **Read both flow files.** The `main` file holds people who live and work in the state. The `aux` file holds people who commute in from another state. In Los Angeles County that is 40,851 workers. They appear here with `other state` as home.
2. **Pick the job type.** `JT01` counts each worker once, at the job that pays the most. `JT00` counts every job.
3. **Expect a very sparse matrix.** 54% of the cell pairs hold one worker. The busiest 4.5% of the pairs hold half of all workers.

### Desire lines and commute sheds

```python
lines = od.desire_lines(flows, min_workers=100)          # GeoDataFrame, ready for a map
cells, miles = od.commute_shed(flows, '8729a1d62ffffff', share=0.5)
```

A commute shed is the area around a workplace that holds a given share of its workers. Distances are straight lines between cell centers:

| Workplace cell | Jobs | Half of the workers live within | 80% live within |
|:--|--:|--:|--:|
| Downtown Los Angeles (7th St and Figueroa St) | 91,817 | 11.7 miles | 31.6 miles |
| Next to LAX airport, on the east side | 50,298 | 12.6 miles | 43.7 miles |
| Downtown Long Beach | 27,178 | 11.4 miles | 34.6 miles |
| Downtown Santa Monica | 25,696 | 12.0 miles | 32.0 miles |
| Downtown Burbank | 18,675 | 11.2 miles | 28.9 miles |

Leave out flows over 50 miles and the 80% distance downtown drops from 31.6 to 19.9 miles. That long tail is the first thing to check in your own city.

### Features for a site or demand model

```python
features = od.cell_features(flows)
features = features[features['cell'].isin(od.county_cells(paths, '48201'))]
```

Keep only the cells of your county, as above: the other cells hold just their flows with the county. Each row has resident workers, jobs, jobs per resident worker, the share who work in their own cell, the number of home cells that send workers, the share of the largest one and the median distance from home. The Los Angeles County table is in `results/cell_features.csv`.

## What commuting data misses (all-trip and by-hour flows)

- **Residents who work in another state are missing.** They are in the files of the state where they work. Near a state line, add those files before you use resident counts.
- **Only work.** No shopping, school, visits, freight or through traffic.
- **No time of day.** A row says where people live and work, not when they travel or by which road. It does not say how often they go in.
- **Long flows can be wrong.** 17% of the workers in the Los Angeles file have a home and a job more than 50 miles apart and 5% more than 200 miles. These are not all daily commutes: the job can be registered at another office than the one the worker goes to.
- **Not every job.** LODES covers jobs under unemployment insurance plus federal jobs. Most self-employed people are missing.
- **Partly synthetic.** The Census Bureau calls LODES [a partially synthetic dataset](https://lehd.ces.census.gov/doc/help/onthemap/OnTheMapDataOverview.pdf). Trust sums over many blocks, not a single pair.
- **One moment a year.** The 2024 file holds jobs held on April 1, 2024. Alaska and Michigan have no flow files for 2022 to 2024.

When you need all trips by hour, use trip data such as the last row of the source table. With one row per pair of zones and a count, `desire_lines()` and `commute_shed()` work the same way once the zones are H3 cells.

The code is under the Apache License 2.0. The sample comes from US government data (see [DATA_LICENSE.md](DATA_LICENSE.md)).

## Function reference

| Name | What it does |
|:--|:--|
| `download_lodes` | Download the flow files (main and aux) and the block crosswalk of one state. |
| `flows_to_h3` | Add up block-to-block flows per pair of home and work cells. |
| `county_cells` | Cells that hold at least one census block of the county. |
| `add_miles` | Add straight-line miles between the cell centers. |
| `desire_lines` | Straight lines from home cell to work cell, for mapping. |
| `commute_shed` | The nearest home cells that together hold the given share of the workers of a place, and how many miles out they reach. |
| `cell_features` | One row per cell with the features a site or demand model can use. |

## Documentation and related resources

- [LODES, commuting flows from the US Census Bureau](https://lehd.ces.census.gov/data/)
- [H3 documentation](https://h3geo.org/docs/)
- [TomTom O/D Analysis documentation](https://docs.tomtom.com/od-analysis/documentation/v1/product-information/introduction?utm_source=github&utm_medium=referral&utm_content=origin-destination-flows-python)
- [awesome-traffic-data: where to get traffic, crash and flow data](https://github.com/lovedata1983-hash/awesome-traffic-data)
- [drive-time-trade-areas: trade areas in minutes, with the residents and jobs inside](https://github.com/lovedata1983-hash/drive-time-trade-areas)
- [TomTom example notebooks for traffic and map data](https://github.com/tomtom-international/tomtom-data-examples)
