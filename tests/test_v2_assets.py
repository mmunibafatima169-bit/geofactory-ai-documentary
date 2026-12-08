import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from gf2 import maps
from gf2.commons import (
    CommonsError,
    evaluate,
    fetch_assets,
    normalise_licence,
    search,
)
from gf2.store import ProjectStore


def sq(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def feature(name, admin, iso, kind, coords):
    return {
        "type": "Feature",
        "properties": {"NAME": name, "ADMIN": admin, "ISO_A3": iso},
        "geometry": {"type": kind, "coordinates": coords},
    }


GEOJSON = {
    "type": "FeatureCollection",
    "features": [
        feature("Alpha", "Alpha", "ALP", "Polygon", [sq(10, 10, 20, 20)]),
        feature("Beta", "Beta Republic", "-99", "Polygon", [sq(25, 10, 35, 20)]),
        feature("Gamma", "Gamma", "GAM", "MultiPolygon",
                [[sq(100, -10, 101, -9)], [sq(110, -10, 120, 0)]]),
        feature("Pointy", "Pointy", "PNT", "Point", [0, 0]),
    ],
}


def close(a, b, tol=4):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def write_geojson(tmp, data=GEOJSON):
    p = Path(tmp) / "ne.geojson"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


class MapTests(unittest.TestCase):
    def test_load_and_find(self):
        with tempfile.TemporaryDirectory() as tmp:
            countries = maps.load_countries(write_geojson(tmp))
            self.assertEqual(len(countries), 3)
            self.assertEqual(maps.find_country(countries, "beta republic").label, "Beta")
            with self.assertRaises(maps.MapError):
                maps.find_country(countries, "nowhere")
            with self.assertRaises(maps.MapError):
                maps.find_country(countries, "-99")
            gamma = maps.find_country(countries, "GAM")
            self.assertEqual(gamma.main_bbox(), (110, -10, 120, 0))

    def test_fit_viewport_keeps_aspect(self):
        import math
        vp = maps.fit_viewport((10, 10, 20, 20), 1600, 900, pad=0.15)
        k = math.cos(math.radians(15))
        ratio = (vp.lon1 - vp.lon0) * k / (vp.lat1 - vp.lat0)
        self.assertAlmostEqual(ratio, 1600 / 900, places=6)
        self.assertTrue(vp.contains(15, 15))

    def test_render_colours_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            countries = maps.load_countries(write_geojson(tmp))
            out = Path(tmp) / "m.png"
            focus = (5, 5, 40, 25)
            vp = maps.render_map(countries, out, width=640, height=360,
                                 highlight=["Alpha"], focus=focus)
            img = Image.open(out).convert("RGB")
            self.assertEqual(img.size, (640, 360))
            ax, ay = vp.to_px(15, 15)
            bx, by = vp.to_px(30, 15)
            ox, oy = vp.to_px(7, 7)
            self.assertTrue(close(img.getpixel((int(ax), int(ay))), maps.ACCENT))
            self.assertTrue(close(img.getpixel((int(bx), int(by))), maps.LAND))
            self.assertTrue(close(img.getpixel((int(ox), int(oy))), maps.OCEAN))
            with self.assertRaises(maps.MapError):
                maps.render_map(countries, Path(tmp) / "x.png", width=640, height=360,
                                focus=focus, labels=[("Far", 150.0, 50.0)])
            with self.assertRaises(maps.MapError):
                maps.render_map(countries, Path(tmp) / "y.png", width=640, height=360,
                                highlight=["Nowhere"])

    def test_labels_and_route_change_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            countries = maps.load_countries(write_geojson(tmp))
            focus = (5, 5, 40, 25)
            a, b = Path(tmp) / "a.png", Path(tmp) / "b.png"
            maps.render_map(countries, a, width=640, height=360, focus=focus)
            maps.render_map(countries, b, width=640, height=360, focus=focus,
                            labels=[("Alpha", 15.0, 15.0)],
                            route=[(12.0, 12.0), (30.0, 15.0)])
            self.assertNotEqual(Image.open(a).tobytes(), Image.open(b).tobytes())

    def test_fetch_natural_earth_validates(self):
        def bad(url, params=None):
            return json.dumps(GEOJSON).encode()

        many = {"type": "FeatureCollection", "features": [
            feature(f"C{i}", f"C{i}", f"C{i:02d}", "Polygon", [sq(i, 0, i + 0.5, 1)])
            for i in range(120)]}

        def good(url, params=None):
            return json.dumps(many).encode()

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "ne" / "c.geojson"
            with self.assertRaises(maps.MapError):
                maps.fetch_natural_earth(dest, http_get=bad)
            self.assertFalse(dest.exists())
            maps.fetch_natural_earth(dest, http_get=good)
            self.assertEqual(len(maps.load_countries(dest)), 120)


def png_bytes(w, h):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


def page(idx, title, lic, artist, w=2560, h=1440, mime="image/jpeg"):
    ext = {
        "LicenseShortName": {"value": lic},
        "Artist": {"value": artist},
        "LicenseUrl": {"value": "https://example.org/licence"},
    }
    return {
        "index": idx,
        "title": title,
        "imageinfo": [{
            "thumburl": f"https://up.example/{idx}.jpg",
            "thumbwidth": w, "thumbheight": h,
            "url": f"https://up.example/orig{idx}.jpg",
            "width": w, "height": h, "mime": mime,
            "descriptionurl": f"https://commons.example/wiki/{title}",
            "extmetadata": ext,
        }],
    }


GOOD = page(1, "File:Alpha Strait.jpg", "CC BY-SA 4.0",
            '<a href="x">Jane &amp; Doe</a>')
BAD_PAGES = [
    page(2, "File:Nc.jpg", "CC BY-NC 4.0", "Someone"),
    page(3, "File:Small.jpg", "CC0", "Someone", w=800, h=450),
    page(4, "File:NoArtist.jpg", "CC0", ""),
    page(5, "File:Tall.jpg", "CC0", "Someone", w=1700, h=1600),
]


class FakeHttp:
    def __init__(self, pages, img=(1800, 1000)):
        self.pages = pages
        self.img = img
        self.calls = []

    def __call__(self, url, params=None):
        self.calls.append((url, params))
        if params is not None:
            body = {"query": {"pages": {str(p["index"]): p for p in self.pages}}}
            return json.dumps(body).encode()
        return png_bytes(*self.img)


class CommonsTests(unittest.TestCase):
    def test_licence_normalisation(self):
        table = {
            "CC BY-SA 4.0": "CC-BY-SA-4.0", "CC BY 3.0": "CC-BY-3.0",
            "cc-by-2.0": "CC-BY-2.0", "CC0": "CC0-1.0",
            "Public domain": "Public Domain",
        }
        for raw, want in table.items():
            self.assertEqual(normalise_licence(raw), want, raw)
        for raw in ("CC BY-NC 4.0", "CC BY-ND 4.0", "GFDL", "CC BY 2.5", "", "Fair use"):
            self.assertIsNone(normalise_licence(raw), raw)

    def test_evaluate_reasons(self):
        cand, reason = evaluate(GOOD)
        self.assertIsNone(reason)
        self.assertEqual(cand.creator, "Jane & Doe")
        self.assertEqual(cand.credit, "Jane & Doe, CC-BY-SA-4.0 via Wikimedia Commons")
        reasons = [evaluate(p)[1] for p in BAD_PAGES]
        self.assertIn("licence", reasons[0])
        self.assertIn("width", reasons[1])
        self.assertIn("creator", reasons[2])
        self.assertIn("landscape", reasons[3])

    def test_search_splits_accepted_and_rejected(self):
        fake = FakeHttp([GOOD] + BAD_PAGES)
        accepted, rejected = search("alpha strait", http_get=fake)
        self.assertEqual(len(accepted), 1)
        self.assertEqual(len(rejected), 4)
        url, params = fake.calls[0]
        self.assertIn("commons.wikimedia.org", url)
        self.assertEqual(params["gsrnamespace"], "6")

    def test_fetch_assets_writes_files_mapping_and_ledger(self):
        fake = FakeHttp([GOOD] + BAD_PAGES)
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(tmp)
            assets = fetch_assets(store, ["alpha strait"], per_query=2, http_get=fake)
            self.assertEqual(len(assets), 1)
            a = assets[0]
            self.assertEqual(a.ref, "commons:alpha_strait")
            self.assertTrue((store.root / a.path).is_file())
            self.assertEqual(store.read_json("assets.json")[a.ref], a.path)
            ledger = store.read_json("asset_ledger.json")
            self.assertEqual(ledger["assets"][0]["credit"], a.credit)
            self.assertEqual(len(ledger["rejected"]), 4)

    def test_no_usable_image_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CommonsError):
                fetch_assets(ProjectStore(tmp), ["q"], http_get=FakeHttp(BAD_PAGES))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CommonsError):
                fetch_assets(ProjectStore(tmp), ["q"],
                             http_get=FakeHttp([GOOD], img=(800, 450)))


if __name__ == "__main__":
    unittest.main()
