"""Natural Earth country maps rendered with Pillow (no GIS stack needed).

Projection: equirectangular, longitude scaled by cos(centre latitude).
Known limitation: bbox of a multi-polygon country uses its largest polygon,
so antimeridian-crossing countries (e.g. Russia, Fiji) frame on the main part.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from PIL import Image, ImageDraw, ImageFont

NE_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
    "master/geojson/ne_50m_admin_0_countries.geojson"
)
FONT_CANDIDATES = ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",)
NAME_KEYS = ("NAME", "ADMIN", "NAME_LONG", "SOVEREIGNT", "ISO_A3", "ISO_A2")

OCEAN = (14, 26, 43)
LAND = (46, 58, 74)
BORDER = (88, 104, 125)
ACCENT = (224, 144, 38)
ACCENT_BORDER = (255, 196, 92)
GRID = (24, 40, 62)
ROUTE = (94, 200, 255)
TEXT = (255, 255, 255)

Ring = list[tuple[float, float]]
BBox = tuple[float, float, float, float]


class MapError(RuntimeError):
    """Map data or request is invalid."""


@dataclass
class Country:
    label: str
    names: frozenset
    polygons: list  # each polygon: [exterior_ring, *hole_rings]

    def main_bbox(self) -> BBox:
        best = None
        for poly in self.polygons:
            b = ring_bbox(poly[0])
            area = (b[2] - b[0]) * (b[3] - b[1])
            if best is None or area > best[0]:
                best = (area, b)
        assert best is not None
        return best[1]


@dataclass(frozen=True)
class Viewport:
    lon0: float
    lat0: float
    lon1: float
    lat1: float
    width: int
    height: int

    def to_px(self, lon: float, lat: float) -> tuple[float, float]:
        x = (lon - self.lon0) / (self.lon1 - self.lon0) * self.width
        y = (self.lat1 - lat) / (self.lat1 - self.lat0) * self.height
        return x, y

    def contains(self, lon: float, lat: float) -> bool:
        return self.lon0 <= lon <= self.lon1 and self.lat0 <= lat <= self.lat1


def ring_bbox(ring: Ring) -> BBox:
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def load_countries(path: str | os.PathLike[str]) -> list[Country]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out: list[Country] = []
    for f in data.get("features", []):
        geom = f.get("geometry") or {}
        kind = geom.get("type")
        coords = geom.get("coordinates")
        if kind == "Polygon":
            polys = [coords]
        elif kind == "MultiPolygon":
            polys = coords
        else:
            continue
        props = f.get("properties") or {}
        names = frozenset(
            str(props[k]).strip().lower()
            for k in NAME_KEYS
            if props.get(k) not in (None, "", "-99", -99)
        )
        if not names:
            continue
        label = str(props.get("NAME") or props.get("ADMIN") or sorted(names)[0])
        rings = [
            [[(float(p[0]), float(p[1])) for p in ring] for ring in poly]
            for poly in polys
        ]
        out.append(Country(label, names, rings))
    if not out:
        raise MapError("no country polygons found in geojson")
    return out


def find_country(countries: list[Country], name: str) -> Country:
    key = name.strip().lower()
    for c in countries:
        if key in c.names:
            return c
    raise MapError(f"no country named {name!r}")


def fetch_natural_earth(
    dest: str | os.PathLike[str],
    url: str = NE_URL,
    http_get: Callable[[str, dict | None], bytes] | None = None,
) -> Path:
    dest = Path(dest)
    if dest.is_file() and dest.stat().st_size > 100_000:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    if http_get is None:
        from .commons import default_http_get as http_get
    data = http_get(url, None)
    tmp = dest.with_name(dest.name + ".part")
    tmp.write_bytes(data)
    try:
        n = len(load_countries(tmp))
    except (ValueError, MapError) as exc:
        tmp.unlink()
        raise MapError(f"downloaded Natural Earth file is invalid: {exc}") from exc
    if n < 100:
        tmp.unlink()
        raise MapError(f"Natural Earth file has only {n} countries, expected 100+")
    os.replace(tmp, dest)
    return dest


def fit_viewport(
    bbox: BBox, width: int, height: int, pad: float = 0.15, min_span: float = 2.0
) -> Viewport:
    lon0, lat0, lon1, lat1 = bbox
    clon, clat = (lon0 + lon1) / 2, (lat0 + lat1) / 2
    k = max(math.cos(math.radians(clat)), 0.2)
    lon_span = max(lon1 - lon0, min_span) * (1 + 2 * pad)
    lat_span = max(lat1 - lat0, min_span) * (1 + 2 * pad)
    aspect = width / height
    if lon_span * k / lat_span < aspect:
        lon_span = lat_span * aspect / k
    else:
        lat_span = lon_span * k / aspect
    return Viewport(
        clon - lon_span / 2, clat - lat_span / 2,
        clon + lon_span / 2, clat + lat_span / 2, width, height,
    )


def _font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_CANDIDATES:
        if Path(p).is_file():
            return ImageFont.truetype(p, size)
    raise MapError("DejaVu Sans Bold font not found (apt package fonts-dejavu-core)")


def _union(boxes: Sequence[BBox]) -> BBox:
    return (
        min(b[0] for b in boxes), min(b[1] for b in boxes),
        max(b[2] for b in boxes), max(b[3] for b in boxes),
    )


def _grid_step(span: float) -> float:
    for step in (1, 2, 5, 10, 15, 30):
        if span / step <= 12:
            return step
    return 30


def render_map(
    countries: list[Country],
    out: str | os.PathLike[str],
    width: int = 2560,
    height: int = 1440,
    highlight: Sequence[str] = (),
    focus: BBox | None = None,
    labels: Sequence[tuple[str, float, float]] = (),
    route: Sequence[tuple[float, float]] = (),
    supersample: int = 2,
) -> Viewport:
    hl = [find_country(countries, n) for n in highlight]
    if focus is not None:
        vp = fit_viewport(focus, width, height, pad=0.0)
    elif hl:
        vp = fit_viewport(_union([c.main_bbox() for c in hl]), width, height, pad=0.35)
    else:
        vp = fit_viewport((-180.0, -60.0, 180.0, 85.0), width, height, pad=0.0)
    for text, lon, lat in labels:
        if not vp.contains(lon, lat):
            raise MapError(f"label {text!r} at ({lon}, {lat}) is outside the map frame")

    s = max(1, int(supersample))
    img = Image.new("RGB", (width * s, height * s), OCEAN)
    draw = ImageDraw.Draw(img)

    def px(lon: float, lat: float) -> tuple[float, float]:
        x, y = vp.to_px(lon, lat)
        return x * s, y * s

    step = _grid_step(vp.lon1 - vp.lon0)
    lon = math.ceil(vp.lon0 / step) * step
    while lon <= vp.lon1:
        x, _ = px(lon, vp.lat0)
        draw.line([(x, 0), (x, height * s)], fill=GRID, width=s)
        lon += step
    lat = math.ceil(vp.lat0 / step) * step
    while lat <= vp.lat1:
        _, y = px(vp.lon0, lat)
        draw.line([(0, y), (width * s, y)], fill=GRID, width=s)
        lat += step

    hl_ids = {id(c) for c in hl}
    bw = max(1, round(height * s * 0.0008))

    def paint(country: Country, fill, border, line_w: int) -> None:
        for poly in country.polygons:
            x0, y0, x1, y1 = ring_bbox(poly[0])
            if x1 < vp.lon0 or x0 > vp.lon1 or y1 < vp.lat0 or y0 > vp.lat1:
                continue
            pts = [px(a, b) for a, b in poly[0]]
            draw.polygon(pts, fill=fill)
            for hole in poly[1:]:
                draw.polygon([px(a, b) for a, b in hole], fill=OCEAN)
            draw.line(pts, fill=border, width=line_w)

    for c in countries:
        if id(c) not in hl_ids:
            paint(c, LAND, BORDER, bw)
    for c in hl:
        paint(c, ACCENT, ACCENT_BORDER, bw * 2)

    if route:
        pts = [px(a, b) for a, b in route]
        rw = max(2, round(height * s * 0.005))
        if len(pts) > 1:
            draw.line(pts, fill=ROUTE, width=rw, joint="curve")
        for x, y in pts:
            r = rw * 1.3
            draw.ellipse([x - r, y - r, x + r, y + r], fill=ROUTE)

    if labels:
        font = _font(round(height * s * 0.034))
        for text, lo, la in labels:
            x, y = px(lo, la)
            draw.text((x, y), text, font=font, fill=TEXT, anchor="mm",
                      stroke_width=s * 2, stroke_fill=OCEAN)

    if s > 1:
        img = img.resize((width, height), Image.LANCZOS)
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    img.save(tmp, format="PNG")
    os.replace(tmp, target)
    return vp
