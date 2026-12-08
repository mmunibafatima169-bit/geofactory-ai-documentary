"""Wikimedia Commons client: strict licence gate, injectable HTTP, full ledger."""
from __future__ import annotations

import html
import io
import json
import re
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from typing import Callable, Optional

from PIL import Image

from .store import ProjectStore

API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = (
    "GeoFactoryBot/0.2 "
    "(https://github.com/mmunibafatima169-bit/geofactory-ai-documentary)"
)
ALLOWED = frozenset({
    "CC0-1.0",
    "CC-BY-2.0", "CC-BY-3.0", "CC-BY-4.0",
    "CC-BY-SA-2.0", "CC-BY-SA-3.0", "CC-BY-SA-4.0",
    "Public Domain",
})
MIN_WIDTH = 1600
MIN_RATIO = 1.3
MIME_EXT = {"image/jpeg": ".jpg", "image/png": ".png"}
HttpGet = Callable[[str, Optional[dict]], bytes]
_CC_RE = re.compile(r"^CC[ -]BY(?:[ -](SA))?[ -](\d\.\d)$")


class CommonsError(RuntimeError):
    """Commons search/download failed or produced nothing usable."""


def default_http_get(url: str, params: dict | None = None) -> bytes:
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    last: OSError | None = None
    for attempt in range(1, 4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read()
        except OSError as exc:
            last = exc
            time.sleep(2 * attempt)
    raise CommonsError(f"GET failed after 3 attempts: {url[:100]}: {last!r}")


def normalise_licence(short: str) -> str | None:
    s = " ".join(short.strip().upper().replace("_", " ").split())
    if s in ("CC0", "CC0 1.0", "CC0-1.0", "CC ZERO"):
        return "CC0-1.0"
    if s.startswith("PUBLIC DOMAIN"):
        return "Public Domain"
    m = _CC_RE.match(s)
    if m:
        name = ("CC-BY-SA-" if m.group(1) else "CC-BY-") + m.group(2)
        return name if name in ALLOWED else None
    return None


def _clean(value: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", value)).split())


def _meta(ext: dict, key: str) -> str:
    entry = ext.get(key) or {}
    return str(entry.get("value", "")) if isinstance(entry, dict) else ""


@dataclass
class Candidate:
    title: str
    download_url: str
    page_url: str
    width: int
    height: int
    mime: str
    licence: str
    licence_url: str
    creator: str

    @property
    def credit(self) -> str:
        return f"{self.creator}, {self.licence} via Wikimedia Commons"


@dataclass
class Asset:
    ref: str
    path: str
    title: str
    page_url: str
    licence: str
    licence_url: str
    creator: str
    credit: str
    width: int
    height: int
    query: str


def evaluate(page: dict) -> tuple[Candidate | None, str | None]:
    title = str(page.get("title", "?"))
    infos = page.get("imageinfo") or []
    if not infos:
        return None, f"{title}: no imageinfo"
    info = infos[0]
    ext = info.get("extmetadata") or {}
    mime = str(info.get("mime", ""))
    if mime not in MIME_EXT:
        return None, f"{title}: mime {mime or 'none'} not allowed"
    if _meta(ext, "NonFree").strip().lower() == "true":
        return None, f"{title}: marked non-free"
    short = _meta(ext, "LicenseShortName")
    lic = normalise_licence(short)
    if lic is None:
        return None, f"{title}: licence not allowed ({short or 'none'})"
    creator = _clean(_meta(ext, "Artist"))
    if not creator:
        return None, f"{title}: no creator recorded"
    if info.get("thumburl"):
        url = str(info["thumburl"])
        w = int(info.get("thumbwidth") or 0)
        h = int(info.get("thumbheight") or 0)
    else:
        url = str(info.get("url") or "")
        w = int(info.get("width") or 0)
        h = int(info.get("height") or 0)
    if not url:
        return None, f"{title}: no download url"
    if w < MIN_WIDTH:
        return None, f"{title}: width {w} below {MIN_WIDTH}"
    if h <= 0 or w / h < MIN_RATIO:
        return None, f"{title}: not landscape enough ({w}x{h})"
    return Candidate(
        title=title,
        download_url=url,
        page_url=str(info.get("descriptionurl", "")),
        width=w,
        height=h,
        mime=mime,
        licence=lic,
        licence_url=_clean(_meta(ext, "LicenseUrl")),
        creator=creator,
    ), None


def search(
    query: str, limit: int = 15, http_get: HttpGet = default_http_get
) -> tuple[list[Candidate], list[str]]:
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrnamespace": "6",
        "gsrlimit": str(limit),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": "2560",
    }
    try:
        data = json.loads(http_get(API, params).decode("utf-8"))
    except ValueError as exc:
        raise CommonsError(f"search {query!r}: bad JSON from Commons: {exc}") from exc
    pages = list((data.get("query") or {}).get("pages", {}).values())
    pages.sort(key=lambda p: p.get("index", 0))
    accepted: list[Candidate] = []
    rejected: list[str] = []
    for page in pages:
        cand, reason = evaluate(page)
        if cand is not None:
            accepted.append(cand)
        elif reason:
            rejected.append(reason)
    return accepted, rejected


def _slug(title: str) -> str:
    base = title.removeprefix("File:").rsplit(".", 1)[0].lower()
    return re.sub(r"[^a-z0-9]+", "_", base).strip("_")[:60] or "image"


def fetch_assets(
    store: ProjectStore,
    queries: list[str],
    per_query: int = 3,
    http_get: HttpGet = default_http_get,
) -> list[Asset]:
    mapping = store.read_json("assets.json") if store.exists("assets.json") else {}
    ledger = (
        store.read_json("asset_ledger.json")
        if store.exists("asset_ledger.json")
        else {"assets": [], "rejected": []}
    )
    taken: set[str] = set()
    result: list[Asset] = []
    for query in queries:
        candidates, rejected = search(query, http_get=http_get)
        got = 0
        for cand in candidates:
            if got >= per_query:
                break
            ref = f"commons:{_slug(cand.title)}"
            if ref in taken:
                continue
            blob = http_get(cand.download_url, None)
            try:
                with Image.open(io.BytesIO(blob)) as im:
                    im.load()
                    real_w, real_h = im.size
            except (OSError, ValueError) as exc:
                rejected.append(f"{cand.title}: undecodable image ({exc})")
                continue
            if real_w < MIN_WIDTH:
                rejected.append(f"{cand.title}: downloaded width {real_w} below {MIN_WIDTH}")
                continue
            dest = store.path("assets", f"commons_{_slug(cand.title)}{MIME_EXT[cand.mime]}")
            tmp = dest.with_name(dest.name + ".part")
            tmp.write_bytes(blob)
            tmp.replace(dest)
            rel = str(dest.relative_to(store.root))
            asset = Asset(
                ref=ref, path=rel, title=cand.title, page_url=cand.page_url,
                licence=cand.licence, licence_url=cand.licence_url,
                creator=cand.creator, credit=cand.credit,
                width=real_w, height=real_h, query=query,
            )
            mapping[ref] = rel
            taken.add(ref)
            result.append(asset)
            got += 1
        ledger["rejected"].extend(rejected)
        if got == 0:
            store.write_json("asset_ledger.json", ledger)
            shown = "; ".join(rejected[:4]) or "no search results"
            raise CommonsError(f"query {query!r}: no usable images ({shown})")
    known = {a["ref"] for a in ledger["assets"]}
    ledger["assets"].extend(asdict(a) for a in result if a.ref not in known)
    store.write_json("assets.json", mapping)
    store.write_json("asset_ledger.json", ledger)
    return result
