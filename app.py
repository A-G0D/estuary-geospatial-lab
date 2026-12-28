"""Local, stateless HTTP workspace and reproducibility CLI."""

import argparse
import csv
import hashlib
import io
import json
import platform
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from analysis import analyze, np
from ingest import Invalid, parse_json, shapely

ROOT = Path(__file__).resolve().parent
LIMIT = 3_000_000
ASSETS = {
    "/": ("web/index.html", "text/html"),
    "/app.js": ("web/app.js", "text/javascript"),
    "/style.css": ("web/style.css", "text/css"),
    "/land.json": ("web/land.json", "application/json"),
    "/sea.csv": ("examples/sea.csv", "text/csv"),
    "/sectors.geojson": ("examples/sectors.geojson", "application/geo+json"),
}


def encode(obj):
    return json.dumps(
        obj, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


def example():
    return {
        "title": "Western Mediterranean",
        "unit": "°C",
        "data": (ROOT / "examples/sea.csv").read_text(),
        "zones": (ROOT / "examples/sectors.geojson").read_text(),
        "filters": {},
    }


def export(project, result):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:

        def put(name, data):
            z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)

        source = encode(project)
        put("project.json", source)
        put("results.json", encode(result))
        put(
            "manifest.json",
            encode(
                {
                    "observations": "synthetic example"
                    if project["data"] == example()["data"]
                    else "user supplied",
                    "projectSHA256": hashlib.sha256(source).hexdigest(),
                    "version": result["version"],
                    "python": platform.python_version(),
                    "numpy": np.__version__,
                    "shapely": shapely.__version__,
                    "geos": shapely.geos_version_string,
                }
            ),
        )
        for key, fields in [
            ("records", "lon lat date value zone overlap"),
            (
                "sites",
                "lon lat zone count missing mean overlap fold predicted sd baseline",
            ),
            ("zones", "name count missing mean"),
        ]:
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=fields.split())
            writer.writeheader()
            writer.writerows(result[key])
            put(key + ".csv", buf.getvalue())
        features = [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]},
                "properties": {"mean": p["mean"], "sd": p["sd"]},
            }
            for p in result["model"].get("grid", [])
        ]
        put(
            "surface.geojson",
            encode({"type": "FeatureCollection", "features": features}),
        )
        put(
            "README.txt",
            "Estuary — from the source directory run python app.py --replay PATH/project.json --out replay.zip\n"
            "project.json contains full input, including unselected rows. Handle accordingly.\n"
            "sites.csv predictions and SD are out-of-fold. Surface points use all selected nonmissing site means.\n"
            "SD includes a nugget. A zero SD from constant training values is degenerate. No domain mask.\n"
            "See source README for equations, caveats and input format.\n",
        )
    return stream.getvalue()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, data, mime="application/json", attachment=False):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
        )
        if attachment:
            self.send_header(
                "Content-Disposition", 'attachment; filename="estuary-run.zip"'
            )
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/example":
            return self.send(200, encode(example()))
        if path in ASSETS:
            file, mime = ASSETS[path]
            return self.send(200, (ROOT / file).read_bytes(), mime)
        self.send(404, b"{}")

    def do_POST(self):
        if self.path not in ("/api/analyze", "/api/export"):
            return self.send(404, b"{}")
        if self.headers.get_content_type() != "application/json":
            return self.send(415, encode({"error": "Send JSON."}))
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= LIMIT:
                return self.send(413, encode({"error": "Use a project up to 3 MB."}))
            project = parse_json(self.rfile.read(n).decode())
            result = analyze(project)
            if self.path == "/api/export":
                return self.send(200, export(project, result), "application/zip", True)
            self.send(200, encode(result))
        except Invalid as err:
            self.send(422, encode({"error": str(err)}))
        except (
            ValueError,
            OverflowError,
            shapely.errors.GEOSException,
            np.linalg.LinAlgError,
        ):
            self.send(
                422, encode({"error": "Check UTF-8, coordinates and input values."})
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--out", type=Path, default=Path("replay.zip"))
    args = parser.parse_args()
    if args.replay:
        try:
            project = parse_json(args.replay.read_text(encoding="utf-8"))
            data = export(project, analyze(project))
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        if args.out.exists():
            parser.error("Use a new output path.")
        with args.out.open("xb") as out:
            out.write(data)
    else:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
        print(f"Estuary at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
