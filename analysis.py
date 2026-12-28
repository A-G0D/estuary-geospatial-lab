"""Ordinary kriging and contiguous spatial holdouts for site averages."""

import os

for setting in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[setting] = "1"
from collections import defaultdict
from statistics import fmean

import numpy as np

from ingest import coord, day, inside, join, number, observations, require

VERSION = "1.0.0"


def summarize(rows):
    values = [r["value"] for r in rows if r["value"] is not None]
    return {
        "count": len(rows),
        "missing": len(rows) - len(values),
        "mean": fmean(values) if values else None,
    }


def bounds(sites):
    """Minimal circular longitude interval, returned with east >= west."""
    xs = sorted({s["lon"] for s in sites})
    ys = [s["lat"] for s in sites]
    gaps = [b - a for a, b in zip(xs, xs[1:] + [xs[0] + 360])]
    i = gaps.index(max(gaps))
    return [
        xs[(i + 1) % len(xs)],
        min(ys),
        xs[i] + (360 if i < len(xs) - 1 else 0),
        max(ys),
    ]


def xyz(points):
    lon, lat = np.radians(np.asarray(points)).T
    return 6371.0088 * np.column_stack(
        [np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)]
    )


def distances(x, y):
    return np.linalg.norm(x[:, None, :] - y[None, :, :], axis=2)


def predict(x, y, targets, length):
    # GLS constant mean, including mean-estimation uncertainty.
    d = distances(x, x)
    if length is None:
        length = max(0.01, float(np.median(d[np.triu_indices(len(x), 1)])) / 2)
    cov = np.exp(-d / length) + 0.05 * np.eye(len(x))
    cross = np.exp(-distances(x, targets) / length)
    solved = np.linalg.solve(cov, np.column_stack([np.ones(len(x)), cross]))
    alpha, weights = solved[:, 0], solved[:, 1:]
    mu = alpha @ y / alpha.sum()
    mean = mu + (y - mu) @ weights
    var = (
        1.05
        - (cross * weights).sum(axis=0)
        + (1 - weights.sum(axis=0)) ** 2 / alpha.sum()
    )
    sd = np.sqrt(np.maximum(var, 0) * np.var(y, ddof=1))
    return mean, sd, length


def models(sites, length):
    valid = [s for s in sites if s["mean"] is not None]
    if len(valid) < 6:
        return {
            "message": "Select at least six sites with values to fit and validate a surface."
        }
    x = xyz([(s["lon"], s["lat"]) for s in valid])
    y = np.array([s["mean"] for s in valid])
    if np.ptp(y) == 0:
        return {
            "message": "All observed site means are equal. Spatial variance cannot be estimated."
        }
    # Same coordinate never appears on both sides of a split.
    axis = int(np.ptp(x, axis=0).argmax())
    groups = np.array_split(np.argsort(x[:, axis], kind="stable"), 4)
    folds = []
    errors = []
    naive = []
    covered = []
    for i, test in enumerate(groups, 1):
        train = np.setdiff1d(np.arange(len(x)), test)
        pred, sd, scale = predict(x[train], y[train], x[test], length)
        base = float(y[train].mean())
        residuals = pred - y[test]
        for j, idx in enumerate(test):
            valid[idx].update(
                fold=i, predicted=float(pred[j]), sd=float(sd[j]), baseline=base
            )
        errors.extend(residuals)
        naive.extend(base - y[test])
        if np.ptp(y[train]) > 0:
            covered.extend(np.abs(residuals) <= 1.96 * sd)
        folds.append(
            {
                "fold": i,
                "count": len(test),
                "rmse": rms(residuals),
                "baseline": rms(base - y[test]),
                "length": scale,
            }
        )
    west, south, east, north = bounds(sites)

    def cells(a, b, n):
        return [a] if a == b else [a + (i + 0.5) * (b - a) / n for i in range(n)]

    lons = cells(west, east, 60)
    lats = cells(south, north, 40)
    points = [(lon if lon < 180 else lon - 360, lat) for lat in lats for lon in lons]
    mean, sd, scale = predict(x, y, xyz(points), length)
    grid = [
        {"lon": lon, "lat": lat, "mean": float(m), "sd": float(s)}
        for (lon, lat), m, s in zip(points, mean, sd)
    ]
    return {
        "folds": folds,
        "axis": "XYZ"[axis],
        "n": len(y),
        "rmse": rms(errors),
        "baseline": rms(naive),
        "mae": float(np.mean(np.abs(errors))),
        "coverage": float(np.mean(covered)) if len(covered) == len(y) else None,
        "length": scale,
        "nuggetRatio": 0.05,
        "grid": grid,
        "cols": len(lons),
        "rows": len(lats),
    }


def rms(a):
    return float(np.sqrt(np.mean(np.square(a))))


def analyze(project):
    require(isinstance(project, dict), "Expected a project object.")
    for key in ("title", "unit"):
        label = project.get(key, "")
        require(
            isinstance(label, str) and label.isprintable() and len(label) <= 60,
            "Use short printable labels.",
        )
    rows = observations(project.get("data"))
    names, shapes = join(rows, project.get("zones", ""))
    f = project.get("filters", {})
    require(
        isinstance(f, dict) and set(f) <= {"start", "end", "zone", "bbox", "length"},
        "Unexpected filter.",
    )
    length = f.get("length")
    if length is not None:
        length = number(length, "Correlation length in km", 0.01, 20000)
    start = day(f.get("start", min(r["date"] for r in rows)))
    end = day(f.get("end", max(r["date"] for r in rows)))
    require(start <= end, "Start must be on or before end.")
    zone = f.get("zone", "")
    require(zone == "" or zone in names, "Unknown zone.")
    box = f.get("bbox")
    if box is not None:
        require(
            isinstance(box, list) and len(box) == 4, "Use west, south, east, north."
        )
        box = [*coord(box[:2]), *coord(box[2:])]
        require(box[1] <= box[3], "South must be below north.")
    selected = []
    timeline = defaultdict(list)
    grouped = defaultdict(list)
    for r in rows:
        daily = timeline[r["date"]]
        if (zone and r["zone"] != zone) or not inside(r, box):
            continue
        daily.append(r)
        if start <= r["date"] <= end:
            selected.append(r)
            grouped[r["lon"], r["lat"]].append(r)
    sites = [
        dict(
            lon=x, lat=y, zone=rs[0]["zone"], overlap=rs[0]["overlap"], **summarize(rs)
        )
        for (x, y), rs in sorted(grouped.items())
    ]
    return {
        "version": VERSION,
        "summary": summarize(selected),
        "sites": sites,
        "records": selected,
        "dates": [dict(date=d, **summarize(rs)) for d, rs in sorted(timeline.items())],
        "zones": [
            dict(name=n, **summarize([r for r in selected if r["zone"] == n]))
            for n in names
        ],
        "shapes": shapes,
        "start": start,
        "end": end,
        "bounds": bounds(sites) if sites else bounds(rows),
        "extent": bounds(rows),
        "total": len(rows),
        "model": models(sites, length),
    }
