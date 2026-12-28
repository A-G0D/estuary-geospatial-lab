# Estuary

A local workspace for environmental point measurements. Explore a time window, assign points to reporting zones, inspect missingness, and compare ordinary kriging with the training mean on held-out sites. Download the inputs and predictions together for replay.

The opening example is **synthetic**. It simulates sea surface temperature at 84 locations in the western Mediterranean over 14 dates. The three rectangular sectors are illustrative. No observations were collected from people, instruments or a third-party monitoring network.

## Run

Use Python 3.12 and a modern browser. From the project directory on Linux or macOS, run

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open [127.0.0.1:8765](http://127.0.0.1:8765/). Use `--port 8766` to choose another port. Stop with Ctrl+C. The Python server binds to loopback and serves a static Canvas client and a stateless JSON API. After dependency installation the app works offline. There is no API key, tile service, account, tracking or model download.

Use only permitted, non-personal environmental records. Files are sent to the running server on each analysis. The server writes no uploads to disk and suppresses request logs. Reloading clears the current analysis. Run exports include **all original input text**, including filtered-out observations and extra GeoJSON properties. Inspect before sharing. The built-in HTTP server is intended for trusted local use and has no user authentication or production resource isolation. Keep it off public networks.

## First analysis

1. Choose **Balearic** in Reporting zone. Click the second bar for June 2. Expect 29 records. Orange bar segments show missing rows. With more than 42 dates, each bar groups consecutive sampled dates.
2. Switch from **Sites** to **Estimate**, **Uncertainty** and **Folds**. Hover for values. The Sites table also lists held-out predictions. Use **Settings** to specify a correlation length, or leave it blank for a training-only distance heuristic.
3. **Reset** restores the spatial and date filters. Drag to pan, or press **Select area** and drag to filter. Zoom and pan alone preserve the analytical subset. Box, zone and date filters intersect. The timeline reflects the spatial filters over all submitted dates.
4. Use **CSV** for the whole active table, across all pages. **Export run** downloads a ZIP. The map shows an illustrative coastline and a graticule. The land layer has no effect on the analysis.

## Import contract

CSV files must be UTF-8 with exactly these columns in any order. Dates are calendar dates. Leave values blank or use NA for missing readings.

```csv
lon,lat,date,value
179.9,10,2025-01-01,17.3
-179.8,10,2025-01-01,
```

Alternatively use a GeoJSON FeatureCollection of Points with numeric or null `value` and a `date` property. A single dataset contains one variable in consistent units. The label and unit are for display. The app does no unit conversion. Input is limited to 2,500 rows, 300 distinct coordinates, an absolute value of 1 billion and 3 MB for the encoded request. Use at least six distinct sites with observed values and nonconstant site means for modeling.

- Use two-dimensional WGS84 positions in longitude, latitude order, within ±180° and ±90°. CRS overrides, nonfinite values and malformed dates are rejected. Check the plotted position because reversed axes can both fall in range.
- The optional zones file is a GeoJSON FeatureCollection of Polygon or MultiPolygon features. Each needs a unique `name` (up to 48 characters, starting with a letter, digit or underscore, then word characters, spaces, dots, parentheses, slashes or hyphens). Outside is reserved. Limits are 64 features, 256 polygon parts and 20,000 ring positions. See [the example](examples/sectors.geojson).
- Rings must be closed. Each polygon part is checked for planar validity with holes. Parts of a MultiPolygon are treated as a union for membership, without checking validity between parts. Boundaries count as covered. The first feature wins a tie and the overlap column flags it. Unmatched observations are retained. Without zones, all sites share one group.
- Prefer [RFC 7946 §3.1.9](https://www.rfc-editor.org/rfc/rfc7946.html#section-3.1.9) dateline splits. Estuary also accepts unsplit narrow crossings by shifting longitudes near each exterior ring's first vertex. Each part must span less than 180° after unwrapping. Wide regions can be ambiguous and should be split first. Joins use straight segments in the unwrapped coordinate plane. Avoid pole-enclosing polygons.
- Site identity uses exact coordinate pairs after normalizing +180° to −180° and pole longitudes to zero. Near-duplicates remain separate. Dates and bounds are inclusive. West greater than east selects across the dateline. Display bounds omit the largest circular longitude gap. The map uses an equirectangular display with latitude scaling limited near the poles. It is unsuitable for measuring distances or area.

## Model and evaluation

Summary and zone means weight each nonmissing **row** equally. Missingness counts submitted rows without a value. Absent dates and unreported sites are unknown. No values are imputed. The model gives equal weight to each **site** after averaging all its nonmissing rows in the chosen window. It estimates spatial variation in these averages, without modeling time, sampling intensity or measurement-specific error.

For a spherical Earth of radius 6371.0088 km, map each coordinate to a 3D point and use Euclidean chord distance. This avoids a discontinuity at ±180°. Chords are shorter than surface distances over large separations. For training sites use exponential correlation with a fixed nugget ratio of 0.05. Default length L is half the median pairwise training distance, floored at 0.01 km. A user value from 0.01 to 20,000 km overrides L.

Using a vector of ones **1**, a target correlation vector c, and sample variance s² of training means, the implemented ordinary kriging equations are

```text
Kij = exp(-dij/L) + 0.05 Iij
ci  = exp(-di,target/L)
a   = solve(K, 1)
b   = solve(K, c)
m   = aᵀy / (aᵀ1)
prediction = m + bᵀ(y - m1)
variance   = s² [1.05 - cᵀb + (1 - 1ᵀb)² / (1ᵀa)]
```

The uncertainty layer shows predictive standard deviation for another site mean including the nugget and uncertainty in the unknown constant mean. The variance scale and length are heuristics. Parameter uncertainty is omitted. A rectangular grid of up to 60 × 40 cell centers covers the selected site bounds, including sites with only missing data. One-dimensional extents collapse to a single row or column. Estimates can extend beyond sampled support, across coastlines and outside zones. A zone filter selects training data and does not clip predictions.

Four held-out bands split the sorted sites as evenly as possible along the Earth-centered axis of largest spread. Ties use sorted coordinate order. All dates at a site stay together. Each fold recomputes the mean, variance and automatic length from its training data. The baseline predicts that fold's training mean. RMSE, MAE and coverage pool held-out sites with equal weight. Coverage counts observed site means within prediction ± 1.96 SD. If any training fold is constant, its SD degenerates and overall coverage is withheld. Folds have no buffer. Near neighbors can straddle boundaries. This split tests regional transfer within one time window. Choosing settings from these scores can bias them.

### Reproducible synthetic benchmark

On the unfiltered example, 87 of 1,176 records are missing. Four folds hold out 21 sites each.

| Metric | Result |
| --- | ---: |
| Training mean RMSE | 1.4304 °C |
| Ordinary kriging RMSE | 0.6479 °C |
| Ordinary kriging MAE | 0.4440 °C |
| Nominal 95% interval coverage | 84/84 |
| Full fit length | 233.25 km |

All held-out means fell inside their intervals. The intervals may be conservative. This smooth synthetic field does not establish calibration or performance on real data.

## Replay, API and tests

Unzip a run, then use a new output path from the source directory.

```sh
python app.py --replay /path/to/project.json --out replay.zip
python -m unittest discover -s tests -v
python -m pip install -r requirements-test.txt
python tests/browser.py
```

The browser test starts the same server on an ephemeral loopback port. It uses Chromium from PATH or the CHROMIUM environment variable. If neither is available, install a matching test browser with `python -m playwright install chromium`. It checks imports and invalid-file recovery, layer controls, a zone and date intersection, custom model length, pagination, downloads, byte-identical CLI replay, a dateline-crossing drag and a mobile layout. Tests also compare the kriging solver with an independent augmented linear system and perturb held-out values to check for response leakage. Results can vary in the last digits across numerical libraries, platforms and Python versions.

`GET /api/example` returns a sample project. POST the same structure as application/json to `/api/analyze` for JSON results or `/api/export` for a ZIP. Required `data` and optional `zones` are file contents as strings. Optional fields are `title`, `unit`, and a `filters` object with `start`, `end`, `zone`, `bbox` as [west, south, east, north], and `length` in km. Invalid inputs return a JSON error. Selections with insufficient data return descriptive statistics and a model message.

The ZIP includes project.json, a manifest with versions and the project SHA-256, results.json with per-fold diagnostics, records.csv with spatial joins, zones.csv, sites.csv with out-of-fold predictions and SD, and surface.geojson with full-fit grid estimates and SD. The ZIP contains no timestamp-dependent run identifiers.

## Sources and licensing

Original code, icons, documentation and synthetic fixtures are provided under [MIT](LICENSE). The statistical implementation is original and uses no trained weights. Method references include [Rasmussen & Williams, chapter 2, especially §2.7](https://gaussianprocess.org/gpml/chapters/RW2.pdf) for spatial prediction with an unknown mean and [Roberts et al. (2017)](https://doi.org/10.1111/ecog.02881) for structured cross-validation. The fold rules and parameter choices here are project choices.

Made with Natural Earth. [50m land](https://www.naturalearthdata.com/downloads/50m-physical-vectors/50m-land/) is [public domain](https://www.naturalearthdata.com/about/terms-of-use/). The land paths in web/land.json are simplified by 0.033°, filtered by polygon area and rounded to four decimals. To regenerate the map and synthetic files with seed 134 from the pinned upstream input, run

```sh
curl -fL https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_50m_land.geojson -o ne_50m_land.geojson
python tools/fixtures.py ne_50m_land.geojson
```

The generator verifies the upstream SHA-256. Regeneration overwrites the shipped fixtures and is unnecessary for normal use.

Install dependencies separately. [NumPy](https://numpy.org/doc/stable/license.html) and [Shapely](https://raw.githubusercontent.com/shapely/shapely/2.1.2/LICENSE.txt) use BSD 3-Clause licenses. The Shapely wheel used for testing includes [GEOS](https://libgeos.org/) under LGPL 2.1. The optional browser test uses [Playwright for Python](https://raw.githubusercontent.com/microsoft/playwright-python/v1.58.0/LICENSE) under Apache 2.0. No dependency binaries or browsers are included.
