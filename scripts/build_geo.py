"""Сборка геоданных карты области (спека 5, пункт 13) из выгрузки OpenStreetMap.

Запускается один раз (и при желании обновить данные), сервер этот скрипт не вызывает и в сеть не ходит:

    curl -L -o kaliningrad.osm.pbf https://download.geofabrik.de/russia/kaliningrad-latest.osm.pbf
    uv run --no-project --with osmium --with shapely python scripts/build_geo.py kaliningrad.osm.pbf

Наши адреса наружу не отправляются: скачивается общая выгрузка по области, сопоставление идёт на месте.

Что кладёт в core/domovoy/real/geo/:
  municipalities.geojson — границы 22 муниципалитетов по суше (упрощённые), имена как в наших данных;
  addresses.tsv.gz       — адресные точки: округ, населённый пункт, улица, номер дома, широта, долгота;
  streets.tsv.gz         — середины названных улиц: округ, населённый пункт, улица, широта, долгота, длина в метрах.

Данные © участники OpenStreetMap, лицензия ODbL.
"""
from __future__ import annotations

import gzip
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import osmium
import shapely
from shapely import wkb
from shapely.geometry import Point, mapping
from shapely.ops import unary_union
from shapely.strtree import STRtree

OUT = Path(__file__).resolve().parents[1] / "core" / "domovoy" / "real" / "geo"
REGION = "Калининградская область"
SIMPLIFY = 0.0012          # градусы; ~80–130 м — на карте области незаметно, файл около 200 КБ
MIN_WATER_KM2 = 3.0        # вырезаем из округов только большую воду: море, заливы, крупные озёра
MIN_PART_KM2 = 0.3         # мелкие островки и обрезки после вычитания воды не храним


def short_name(name: str) -> str:
    """«Гурьевский муниципальный округ» → «Гурьевский округ», как в поле municipality наших данных."""
    if "Калининград" in name:
        return "Калининград"
    return name.replace(" муниципальный округ", " округ").replace(" городской округ", " округ")


def km2(geom) -> float:
    """Площадь в км² (грубо, по широте области)."""
    return geom.area * 111.32 * 111.32 * math.cos(math.radians(54.7))


class Areas(osmium.SimpleHandler):
    """Границы округов, области и большая вода."""

    def __init__(self):
        super().__init__()
        self.f = osmium.geom.WKBFactory()
        self.level6: list[tuple[str, object]] = []
        self.region = None
        self.water: list = []

    def area(self, a):
        t = a.tags
        admin = t.get("boundary") == "administrative"
        water = t.get("natural") in ("water", "bay") or t.get("place") == "sea"
        if not (admin and t.get("admin_level") in ("4", "6")) and not water:
            return
        try:
            g = wkb.loads(self.f.create_multipolygon(a), hex=True)
        except Exception:
            return
        if admin and t.get("admin_level") == "4" and t.get("name") == REGION:
            self.region = g
        elif admin and t.get("admin_level") == "6" and t.get("name"):
            self.level6.append((t.get("name"), g))
        elif water and km2(g) >= MIN_WATER_KM2:
            self.water.append(g)


class Points(osmium.SimpleHandler):
    """Адресные точки и названные улицы."""

    def __init__(self):
        super().__init__()
        self.addr: list[tuple[str, str, str, float, float]] = []     # (нас. пункт, улица, номер, lat, lon)
        self.streets: list[tuple[str, float, float, float]] = []     # (улица, lat, lon, длина м)
        self.places: list[tuple[str, float, float]] = []             # (нас. пункт, lat, lon)

    def _addr(self, tags, lat, lon):
        num = tags.get("addr:housenumber")
        street = tags.get("addr:street") or tags.get("addr:place")
        if num and street:
            self.addr.append((tags.get("addr:city") or tags.get("addr:place") or "", street, num, lat, lon))

    def node(self, n):
        if not n.location.valid():
            return
        if "addr:housenumber" in n.tags:
            self._addr(n.tags, n.location.lat, n.location.lon)
        if n.tags.get("place") in ("city", "town", "village", "hamlet") and n.tags.get("name"):
            self.places.append((n.tags["name"], n.location.lat, n.location.lon))

    def way(self, w):
        t = w.tags
        is_addr, is_street = "addr:housenumber" in t, "highway" in t and "name" in t
        if not (is_addr or is_street):
            return
        pts = [(nd.location.lat, nd.location.lon) for nd in w.nodes if nd.location.valid()]
        if not pts:
            return
        if is_addr:
            self._addr(t, sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        if is_street:
            k = math.cos(math.radians(54.7))
            length = sum(math.hypot((a[0] - b[0]) * 111_320, (a[1] - b[1]) * 111_320 * k) for a, b in zip(pts, pts[1:]))
            mid = pts[len(pts) // 2]
            self.streets.append((t["name"], mid[0], mid[1], length))


def main(pbf: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    areas = Areas()
    areas.apply_file(pbf, locations=True)
    if areas.region is None:
        sys.exit("В выгрузке нет границы области")
    region = areas.region.buffer(0)
    inside = [(short_name(n), g.buffer(0)) for n, g in areas.level6 if g.representative_point().within(region)]
    inside.sort(key=lambda x: x[0])
    names = [n for n, _ in inside]
    print(f"округов внутри области: {len(names)}")

    # суша: вычитаем море, заливы и большие озёра, чтобы контур области был узнаваем
    water = unary_union([w.buffer(0) for w in areas.water]) if areas.water else None
    full = [g for _, g in inside]                      # полные границы — по ним раскладываем адреса
    land = []
    for g in full:
        cut = g.difference(water) if water is not None else g
        parts = [p for p in getattr(cut, "geoms", [cut]) if km2(p) >= MIN_PART_KM2]
        land.append(shapely.MultiPolygon(parts) if len(parts) != 1 else parts[0])
    try:
        simple = list(shapely.coverage_simplify(land, SIMPLIFY))       # общие границы остаются общими
    except Exception as e:                                             # старый GEOS — упрощаем по одному
        print("coverage_simplify недоступен:", e)
        simple = [g.simplify(SIMPLIFY, preserve_topology=True) for g in land]
    feats = []
    for name, g in zip(names, simple):
        g = shapely.set_precision(g, 0.0001)
        parts = [p for p in getattr(g, "geoms", [g]) if not p.is_empty and km2(p) >= MIN_PART_KM2]
        g = shapely.MultiPolygon(parts) if len(parts) != 1 else parts[0]
        feats.append({"type": "Feature", "properties": {"name": name}, "geometry": mapping(g)})
    gj = {"type": "FeatureCollection",
          "attribution": "© участники OpenStreetMap, лицензия ODbL", "features": feats}
    raw = json.dumps(gj, ensure_ascii=False, separators=(",", ":"))
    (OUT / "municipalities.geojson").write_text(raw, encoding="utf-8")
    print(f"municipalities.geojson: {len(raw.encode()) // 1024} КБ")

    pts = Points()
    pts.apply_file(pbf, locations=True)
    tree = STRtree(full)

    def mun_of(lat: float, lon: float) -> int:
        p = Point(lon, lat)
        for i in tree.query(p):
            if full[i].covers(p):
                return int(i)
        return -1

    # населённый пункт точки: свой тег, иначе ближайший город/посёлок того же округа
    place_by_mun: dict[int, list[tuple[str, float, float]]] = defaultdict(list)
    for name, lat, lon in pts.places:
        if (m := mun_of(lat, lon)) >= 0:
            place_by_mun[m].append((name, lat, lon))
    k = math.cos(math.radians(54.7))

    def place_of(m: int, lat: float, lon: float, own: str = "") -> str:
        if own:
            return own
        best = min(place_by_mun.get(m, []), key=lambda p: math.hypot(p[1] - lat, (p[2] - lon) * k), default=None)
        return best[0] if best else ""

    seen, n_addr = set(), 0
    with gzip.open(OUT / "addresses.tsv.gz", "wt", encoding="utf-8", compresslevel=9) as f:
        for place, street, num, lat, lon in sorted(pts.addr, key=lambda r: (r[1], r[2], r[3])):
            m = mun_of(lat, lon)
            if m < 0:
                continue
            place = place_of(m, lat, lon, place)
            key = (m, place, street, num.lower().replace(" ", ""))
            if key in seen:
                continue
            seen.add(key)
            clean = [s.replace("\t", " ").replace("\n", " ") for s in (place, street, num)]
            f.write(f"{names[m]}\t{clean[0]}\t{clean[1]}\t{clean[2]}\t{lat:.5f}\t{lon:.5f}\n")
            n_addr += 1
    print(f"addresses.tsv.gz: {n_addr} адресов, {(OUT / 'addresses.tsv.gz').stat().st_size // 1024} КБ")

    # улица = все её отрезки в одном населённом пункте; точка — середина отрезка, ближайшего к центру тяжести
    groups: dict[tuple[int, str, str], list[tuple[float, float, float]]] = defaultdict(list)
    for name, lat, lon, length in pts.streets:
        m = mun_of(lat, lon)
        if m >= 0:
            groups[(m, place_of(m, lat, lon), name)].append((lat, lon, max(length, 1.0)))
    with gzip.open(OUT / "streets.tsv.gz", "wt", encoding="utf-8", compresslevel=9) as f:
        for (m, place, name), segs in sorted(groups.items(), key=lambda kv: (names[kv[0][0]], kv[0][1], kv[0][2])):
            total = sum(s[2] for s in segs)
            clat, clon = sum(s[0] * s[2] for s in segs) / total, sum(s[1] * s[2] for s in segs) / total
            lat, lon, _ = min(segs, key=lambda s: math.hypot(s[0] - clat, (s[1] - clon) * k))
            f.write(f"{names[m]}\t{place}\t{name.replace(chr(9), ' ')}\t{lat:.5f}\t{lon:.5f}\t{total:.0f}\n")
    print(f"streets.tsv.gz: {len(groups)} улиц, {(OUT / 'streets.tsv.gz').stat().st_size // 1024} КБ")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
