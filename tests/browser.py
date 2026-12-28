"""Smoke test app.py on an ephemeral loopback port using Chromium."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def run(url, store):
    with sync_playwright() as engine:
        browser = engine.chromium.launch(
            executable_path=os.environ.get("CHROMIUM") or shutil.which("chromium")
        )
        page = browser.new_page(viewport={"width": 1310, "height": 980})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda req: (
                errors.append(req.url) if not req.url.startswith(url + "/") else None
            ),
        )
        page.goto(url)
        get = page.locator
        expect(get("#count")).to_have_text("1,176")
        expect(get("#validation")).to_contain_text("0.65")
        for layer, label in [
            ("estimate", "Estimate"),
            ("sd", "Predictive SD"),
            ("fold", "Holdout fold"),
            ("mean", "Site mean"),
        ]:
            page.click(f"[data-layer={layer}]")
            expect(get("#scale")).to_contain_text(label)
        page.select_option("#zone", "Balearic")
        expect(get("#count")).to_have_text("406")
        page.click("#chart button:nth-child(2)")
        expect(get("#count")).to_have_text("29")
        page.click("#configure")
        page.fill("#length", "55")
        page.click("#configureForm .primary")
        expect(get("#validation")).to_contain_text("55.0 km")
        page.click("[data-view=sites]")
        page.click("#next")
        expect(get("#note")).to_contain_text("8–14")
        with page.expect_download() as dl:
            page.click("#csv")
        assert len(dl.value.path().read_text().splitlines()) == 30
        with page.expect_download() as dl:
            page.click("#export")
        archive = dl.value.path()
        with zipfile.ZipFile(archive) as z:
            (store / "project.json").write_bytes(z.read("project.json"))
            r = json.loads(z.read("results.json"))
            assert (
                r["model"]["length"] == 55
                and len(r["records"]) == 29
                and r["start"] == r["end"] == "2025-06-02"
            )
            assert len(json.loads(z.read("surface.geojson"))["features"]) == 2400
        replay = store / "replay.zip"
        subprocess.run(
            [
                sys.executable,
                "app.py",
                "--replay",
                store / "project.json",
                "--out",
                replay,
            ],
            cwd=ROOT,
            check=True,
        )
        assert archive.read_bytes() == replay.read_bytes()
        print("Filtered data, layers, CSV, ZIP and byte-identical CLI replay passed.")
        page.click("#import")
        page.set_input_files(
            "#file",
            {
                "name": "invalid.csv",
                "mimeType": "text/csv",
                "buffer": b"lon,lat,date,value\n181,1,2024-01-01,0",
            },
        )
        page.click("#uploadForm .primary")
        expect(get("#fileError")).to_contain_text("Longitude")
        expect(get("#count")).to_have_text("29")
        page.set_input_files("#file", ROOT / "examples/sea.csv")
        page.set_input_files("#boundary", ROOT / "examples/sectors.geojson")
        page.click("#uploadForm .primary")
        expect(get("#count")).to_have_text("1,176")
        page.click("#import")
        features = [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [x, y]},
                "properties": {"date": "2025-01-01", "value": i},
            }
            for i, (x, y) in enumerate(
                [
                    (178, -1),
                    (-178, 1),
                    (179, 0),
                    (-179, 0),
                    (179.5, 0.1),
                    (-179.5, -0.1),
                    (180, 0),
                ]
            )
        ]
        data = json.dumps({"type": "FeatureCollection", "features": features}).encode()
        page.set_input_files(
            "#file",
            {
                "name": "dateline.geojson",
                "mimeType": "application/geo+json",
                "buffer": data,
            },
        )
        page.set_input_files("#boundary", [])
        page.fill("#dataset", "Synthetic transect")
        page.click("#uploadForm .primary")
        expect(get("#sites")).to_have_text("7")
        page.click("#select")
        box = get("#canvas").bounding_box()
        x = box["x"] + box["width"] / 2
        y = box["y"] + box["height"] / 2
        page.mouse.move(x - 120, y - 70)
        page.mouse.down()
        page.mouse.move(x + 120, y + 70, steps=4)
        page.mouse.up()
        expect(get("#sites")).to_have_text("3")
        expect(get("#validation")).to_contain_text("six sites")
        with page.expect_download() as dl:
            page.click("#export")
        with zipfile.ZipFile(dl.value.path()) as z:
            w, s, e, n = json.loads(z.read("project.json"))["filters"]["bbox"]
            assert w > 179 and e < -179 and s < 0 < n
        page.click("#clearBox")
        expect(get("#sites")).to_have_text("7")
        page.set_viewport_size({"width": 390, "height": 844})
        page.click("#guide")
        expect(get("#help")).to_be_visible()
        page.keyboard.press("Escape")
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        assert not errors, errors
        print(
            "Invalid CSV recovery, CSV + zones, GeoJSON, antimeridian drag, mobile guide and zero external requests passed."
        )
        browser.close()


if __name__ == "__main__":
    server = subprocess.Popen(
        [sys.executable, "app.py", "--port", "0"],
        stdout=subprocess.PIPE,
        text=True,
        cwd=ROOT,
    )
    try:
        url = server.stdout.readline().strip().split()[-1]
        with tempfile.TemporaryDirectory() as tmp:
            run(url, Path(tmp))
    finally:
        server.terminate()
        server.wait()
