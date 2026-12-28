"""Bounded WGS84 observation and reporting-zone import."""

import csv
import io
import json
import re
from datetime import date

import shapely
from shapely.geometry import Point, Polygon


class Invalid(ValueError):
    pass


def require(test, message):
    if not test:
        raise Invalid(message)


def parse_json(text):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "Duplicate JSON keys.")
        return dict(pairs)

    def reject(_):
        raise Invalid("Non-finite JSON number.")

    try:
        return json.loads(text, object_pairs_hook=unique, parse_constant=reject)
    except (ValueError, RecursionError):
        raise Invalid(
            "Invalid JSON. Check syntax, duplicate keys and finite numbers."
        ) from None


def number(v, label, low, high, *, strings=False):
    if (
        strings
        and isinstance(v, str)
        and re.fullmatch(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[Ee][+-]?\d+)?", v.strip())
    ):
        v = float(v)
    require(
        type(v) in (int, float) and low <= v <= high,
        f"{label} must be a number in [{low}, {high}].",
    )
    return float(v)


def day(v):
    try:
        if isinstance(v, str) and date.fromisoformat(v).isoformat() == v:
            return v
    except ValueError:
        pass
    raise Invalid("Expected a calendar date as YYYY-MM-DD.")


def coord(pair, csv_row=False):
    require(
        isinstance(pair, list) and len(pair) == 2, "Expected [longitude, latitude]."
    )
    return (
        number(pair[0], "Longitude", -180, 180, strings=csv_row),
        number(pair[1], "Latitude", -90, 90, strings=csv_row),
    )


def features(text, limit):
    obj = parse_json(text)
    require(
        isinstance(obj, dict)
        and obj.get("type") == "FeatureCollection"
        and isinstance(obj.get("features"), list),
        "Expected a GeoJSON FeatureCollection.",
    )
    require("crs" not in obj, "Remove the CRS declaration after conversion to WGS84.")
    require(1 <= len(obj["features"]) <= limit, f"Expected 1–{limit} features.")
    for i, f in enumerate(obj["features"], 1):
        require(
            isinstance(f, dict)
            and f.get("type") == "Feature"
            and isinstance(f.get("properties"), dict)
            and isinstance(f.get("geometry"), dict),
            f"Feature {i} needs properties and geometry.",
        )
        g = f["geometry"]
        require("crs" not in f and "crs" not in g, "Use WGS84 without CRS overrides.")
        yield i, g.get("type"), g.get("coordinates"), f["properties"]


def csv_records(text):
    try:
        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        require(
            sorted(reader.fieldnames or []) == ["date", "lat", "lon", "value"],
            "Use exactly these CSV headers — lon,lat,date,value.",
        )
        for i, r in enumerate(reader, 2):
            require(
                None not in r and None not in r.values(),
                f"CSV row {i} has the wrong column count.",
            )
            yield i, "Point", [r["lon"], r["lat"]], r
    except csv.Error:
        raise Invalid("Invalid CSV quoting or oversized field.") from None


def observations(text):
    require(isinstance(text, str), "Select an observations file.")
    text = text.removeprefix("\ufeff").strip()
    is_csv = not text.startswith("{")
    rows = []
    for i, kind, pair, props in csv_records(text) if is_csv else features(text, 2500):
        require(len(rows) < 2500, "At most 2,500 observations.")
        try:
            require(kind == "Point", "Observations must be Points.")
            x, y = coord(pair, is_csv)
            if abs(y) == 90:
                x = 0.0
            elif x == 180:
                x = -180.0
            d = day(props.get("date"))
            require("value" in props, "Include value, using null for missing.")
            v = props["value"]
            if is_csv and v.strip().upper() in ("", "NA"):
                v = None
            if v is not None:
                v = number(v, "Value", -1e9, 1e9, strings=is_csv)
            rows.append({"lon": x, "lat": y, "date": d, "value": v})
        except Invalid as err:
            raise Invalid(f"Record {i} — {err}") from None
    require(rows, "No observations.")
    require(
        len({(r["lon"], r["lat"]) for r in rows}) <= 300, "At most 300 distinct sites."
    )
    return rows


def polygon(rings):
    require(isinstance(rings, list) and rings, "Expected polygon rings.")
    parts = []
    for ring in rings:
        require(
            isinstance(ring, list) and len(ring) >= 4 and ring[0] == ring[-1],
            "Zone rings must be closed with at least four positions.",
        )
        points = [coord(p) for p in ring]
        if not parts:
            ref = points[0][0]
        # Use exact shifts rather than modulo arithmetic on boundary coordinates.
        shifted = [[x + 360 * round((ref - x) / 360), y] for x, y in points]
        xs = [p[0] for p in shifted]
        require(
            max(xs) - min(xs) < 180,
            "Split zones spanning 180° or more into smaller polygons.",
        )
        parts.append(shifted)
    p = Polygon(parts[0], parts[1:])
    require(
        p.is_valid and not p.is_empty,
        "Invalid zone polygon. Check intersections and holes.",
    )
    shapely.prepare(p)
    return p, parts


def join(rows, text):
    require(isinstance(text, str), "Expected a zone file.")
    zones = []
    shapes = []
    count = 0
    if text.strip():
        for i, kind, coords, props in features(text.removeprefix("\ufeff"), 64):
            name = props.get("name")
            require(
                isinstance(name, str)
                and re.fullmatch(r"[\w][\w .()/-]{0,47}", name)
                and name not in zones
                and name != "Outside",
                f"Zone {i} needs a unique, short name.",
            )
            require(
                kind in ("Polygon", "MultiPolygon")
                and isinstance(coords, list)
                and coords,
                f"Zone {i} needs Polygon or MultiPolygon coordinates.",
            )
            zones.append(name)
            for rings in [coords] if kind == "Polygon" else coords:
                require(
                    isinstance(rings, list) and all(isinstance(r, list) for r in rings),
                    "Invalid rings.",
                )
                count += sum(map(len, rings))
                require(
                    count <= 20000 and len(shapes) < 256,
                    "Zone file exceeds 20,000 positions or 256 parts.",
                )
                p, parts = polygon(rings)
                shapes.append((name, p, parts))
    cache = {}
    for r in rows:
        key = x, y = r["lon"], r["lat"]
        if key not in cache:
            hits = []
            for name, p, rings in shapes:
                ref = rings[0][0][0]
                if name not in hits and p.covers(
                    Point(x + 360 * round((ref - x) / 360), y)
                ):
                    hits.append(name)
            cache[key] = hits
        hits = cache[key]
        r.update(
            zone=hits[0] if hits else ("Outside" if zones else "All sites"),
            overlap=len(hits) > 1,
        )
    if zones:
        zones.append("Outside")
    else:
        zones = ["All sites"]
    return zones, [{"name": n, "rings": rings} for n, p, rings in shapes]


def inside(row, box):
    if not box:
        return True
    w, s, e, n = box
    x = row["lon"]
    if e < w:
        e += 360
    return s <= row["lat"] <= n and (w <= x <= e or w <= x + 360 <= e)
