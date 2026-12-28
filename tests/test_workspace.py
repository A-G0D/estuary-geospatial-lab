import hashlib
import io
import json
import threading
import unittest
import zipfile
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from analysis import distances, predict, xyz
from app import Handler, analyze, example, export, np
from ingest import Invalid

HEADER = "lon,lat,date,value\n"
DAY = "2024-02-29"


def project(points, **kwargs):
    return dict(
        data=HEADER + "".join(f"{x},{y},{DAY},{v}\n" for x, y, v in points), **kwargs
    )


def fc(items):
    return json.dumps(
        {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": kind, "coordinates": coords},
                    "properties": p,
                }
                for kind, coords, p in items
            ],
        }
    )


def rect(w, s, e, n):
    return [[w, s], [e, s], [e, n], [w, n], [w, s]]


class InputTests(unittest.TestCase):
    def test_point_geojson_and_missing(self):
        p = {
            "data": fc(
                [("Point", [12, 44], {"date": DAY, "value": v}) for v in [None, 0, 2]]
            )
        }
        r = analyze(p)
        self.assertEqual(r["summary"], {"count": 3, "missing": 1, "mean": 1})
        self.assertEqual(len(r["sites"]), 1)
        self.assertIn("message", r["model"])

    def test_invalid_csv(self):
        for row in [
            "181,0,2023-01-01,1",
            "0,-91,2023-01-01,1",
            "0,0,2023-02-29,1",
            "0,1,2023-01-01,NaN",
            "0,1,2023-01-01,1e999",
            "0,,2023-01-01,1",
            "2,3,2023-01-01",
            "1,1,2023-01-01,1,2",
            '1,1,2023-01-01,"1',
        ]:
            with self.subTest(row=row), self.assertRaises(Invalid):
                analyze({"data": HEADER + row})
        for p in [
            project([(0, 0, 1)] * 2501),
            project([(x / 10, 0, 1) for x in range(301)]),
            {"data": HEADER},
            {"data": "lon,lon,date,value\n1,1,2024-01-01,3"},
        ]:
            with self.assertRaises(Invalid):
                analyze(p)

    def test_invalid_geojson(self):
        for kind, xy, v in [
            ("Point", [1, True], 1),
            ("Point", [1, 2, 3], 1),
            ("Point", [1, 2], False),
            ("Point", [1, 2], "3"),
            ("MultiPoint", [[1, 2]], 1),
        ]:
            with self.assertRaises(Invalid):
                analyze({"data": fc([(kind, xy, {"date": DAY, "value": v})])})
        for ring in [
            rect(1, 1, 2, 2)[:-1],
            [[0, 0], [2, 2], [0, 2], [2, 0], [0, 0]],
            rect(0, 0, 180, 10),
        ]:
            with self.assertRaises(Invalid):
                analyze(
                    project([(1, 1, 0)], zones=fc([("Polygon", [ring], {"name": "A"})]))
                )
        with self.assertRaises(Invalid):
            analyze(
                project(
                    [(1, 1, 0)],
                    zones=fc([("Polygon", [rect(0, 0, 3, 3)], {"name": "=1+2"})]),
                )
            )

    def test_bad_filters(self):
        for f in [
            {"bbox": [0, 2, 1, -3]},
            {"bbox": [-181, -90, 180, 90]},
            {"zone": "X"},
            {"end": "2000-01-01"},
            {"length": 0},
            {"start": "2024-02-30"},
            {"lenght": 3},
        ]:
            with self.assertRaises(Invalid):
                analyze(project([(2, 3, 1)], filters=f))

    def test_antimeridian_and_poles(self):
        p = project(
            [
                (180, 1, 1),
                (-180, 1, 3),
                (179, 0, 2),
                (-179, 0, 4),
                (0, 1, 2),
                (4, 90, 1),
                (5, 90, 1),
            ],
            filters={"bbox": [178, -3, -178, 3]},
            zones=fc([("Polygon", [rect(178, -2, -178, 2)], {"name": "Pacific"})]),
        )
        r = analyze(p)
        self.assertEqual(r["bounds"], [179, 0, 181, 1])
        self.assertEqual(len(r["sites"]), 3)
        self.assertEqual(r["zones"][0]["count"], 4)
        self.assertEqual(r["sites"][0]["mean"], 2)
        p["filters"] = {"bbox": [179, -90, 180, 90]}
        self.assertEqual(analyze(p)["summary"]["count"], 3)
        del p["filters"]
        self.assertEqual(len(analyze(p)["sites"]), 5)
        x = xyz([[179.9, 0], [-179.9, 0]])
        self.assertAlmostEqual(distances(x, x)[0, 1], 22.239, places=3)

    def test_boundary_hole_overlap_and_split_polygon(self):
        shapes = fc(
            [
                ("Polygon", [rect(0, 0, 5, 5), rect(1, 1, 3, 3)], {"name": "A"}),
                ("Polygon", [rect(4, 0, 6, 5)], {"name": "B"}),
                (
                    "MultiPolygon",
                    [[rect(170, -2, 180, 2)], [rect(-180, -2, -170, 2)]],
                    {"name": "C"},
                ),
            ]
        )
        r = analyze(
            project(
                [(1, 2, 0), (2, 2, 0), (5, 3, 0), (6, 3, 0), (-180, 0, 1), (175, 0, 0)],
                zones=shapes,
            )
        )
        self.assertEqual(
            [s["zone"] for s in r["records"]], ["A", "Outside", "A", "B", "C", "C"]
        )
        self.assertTrue(r["records"][2]["overlap"])
        self.assertFalse(r["records"][4]["overlap"])

    def test_time_zone_missing_and_empty(self):
        p = example()
        p["filters"] = {"zone": "Balearic", "start": "2025-06-02", "end": "2025-06-02"}
        r = analyze(p)
        self.assertEqual(r["summary"]["count"], 29)
        self.assertEqual(len(r["dates"]), 14)
        p["filters"]["zone"] = "Outside"
        self.assertEqual(analyze(p)["summary"]["count"], 0)
        self.assertIsNone(
            analyze(project([(1, 2, ""), (1, 2, "NA")]))["summary"]["mean"]
        )


class ModelTests(unittest.TestCase):
    def test_kriging_against_augmented_system(self):
        x = xyz([(1, 0), (0, 1), (1, 2)])
        y = np.array([7, 9, 11])
        t = xyz([(1.1, 0.9)])
        mu, sd, _ = predict(x, y, t, 125)
        K = np.exp(-distances(x, x) / 125) + 0.05 * np.eye(3)
        c = np.exp(-distances(x, t) / 125).ravel()
        A = np.ones((4, 4))
        A[-1, -1] = 0
        A[:3, :3] = K
        w = np.linalg.solve(A, np.r_[c, 1])[:3]
        self.assertAlmostEqual(mu[0], w @ y)
        self.assertAlmostEqual(sd[0] ** 2, (1.05 + w @ K @ w - 2 * w @ c) * 4)
        self.assertAlmostEqual(w.sum(), 1)

    def test_no_response_leakage(self):
        pts = [(x, 4, x * x) for x in range(12)]
        r = analyze(project(pts))
        fold = r["sites"][0]["fold"]
        held = [s for s in r["sites"] if s["fold"] == fold]
        changed = pts + [(s["lon"], 4, 999) for s in held]
        second = analyze(project(changed))
        for a, b in zip(r["sites"], second["sites"]):
            if a["fold"] == fold:
                self.assertNotEqual(a["mean"], b["mean"])
                for k in ["sd", "predicted", "baseline"]:
                    self.assertEqual(a[k], b[k])

    def test_missing_grid_and_constant(self):
        pts = [(179 + i / 10, i, i) for i in range(6)] + [(-179, 1, "")]
        r = analyze(project(pts))
        self.assertEqual(r["model"]["n"], 6)
        self.assertTrue(
            all(-180 <= p["lon"] <= 180 and p["sd"] > 0 for p in r["model"]["grid"])
        )
        self.assertNotIn("fold", r["sites"][0])
        r = analyze(project([(x, 0, 1) for x in range(8)]))
        self.assertIn("message", r["model"])

    def test_benchmark_and_reproducibility(self):
        p = example()
        r = analyze(p)
        self.assertEqual(r["summary"]["missing"], 87)
        m = r["model"]
        self.assertEqual(m["n"], 84)
        self.assertEqual(len(m["grid"]), 2400)
        self.assertAlmostEqual(m["rmse"], 0.64786246)
        self.assertAlmostEqual(m["baseline"], 1.43041466)
        data = export(p, r)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            raw = z.read("project.json")
            self.assertEqual(
                json.loads(z.read("manifest.json"))["projectSHA256"],
                hashlib.sha256(raw).hexdigest(),
            )
            self.assertEqual(json.loads(z.read("results.json")), r)
            self.assertEqual(export(json.loads(raw), analyze(json.loads(raw))), data)


class ServerTests(unittest.TestCase):
    def test_http_failures_and_recovery(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        for body, status in [
            (b"{}", 422),
            (b"{", 422),
            (b"\xff", 422),
            (b'{"data":0,"data":1}', 422),
            (b"", 413),
            (json.dumps(example()).encode(), 200),
        ]:
            with self.subTest(status=status):
                c = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                headers = {"Content-Type": "application/json"}
                if status == 413:
                    headers["Content-Length"] = "3000001"
                c.request("POST", "/api/analyze", body, headers)
                response = c.getresponse()
                self.assertEqual(response.status, status)
                json.loads(response.read())
                c.close()
