"""Карта области (спека 5, пункт 13): границы муниципалитетов и координаты домов.

Данные лежат рядом, в папке geo/ (собраны scripts/build_geo.py из выгрузки OpenStreetMap, © участники
OpenStreetMap, лицензия ODbL). Сервер наружу не ходит: адрес дома сопоставляется со справочником на месте.

Координаты отдаются уже в проекции Меркатора: x вправо, y вниз, ширина области — WIDTH единиц.
Положение дома бывает четырёх видов:
  house  — найден сам дом;
  near   — найден соседний дом на той же улице (другая литера, корпус или ближайший номер);
  street — найдена только улица, дом стоит в её середине;
  region — улица не найдена, дом стоит в центре округа.
Всё, кроме house, показывается с пометкой «положение приблизительное».
"""
from __future__ import annotations

import gzip
import json
import math
import re
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text

from domovoy.ingest.address import norm_street as _addr_norm, stem

GEO = Path(__file__).parent / "geo"
WIDTH = 1000.0
ATTRIBUTION = "© участники OpenStreetMap"
OPEN = ("review", "assigned", "in_work", "unknown")        # открытые заявки
APPROX = {"near": "положение приблизительное: найден соседний дом на этой улице",
          "street": "положение приблизительное: дом стоит в середине своей улицы",
          "region": "положение приблизительное: улица не найдена, дом стоит в центре округа"}

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS t_house_geo (
        house_id INTEGER PRIMARY KEY, x REAL NOT NULL, y REAL NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL,
        kind TEXT NOT NULL, place TEXT, region TEXT NOT NULL, sig TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS ix_hgeo_region ON t_house_geo(region)",
)
VERSION = "1"              # меняется вместе с правилами сопоставления — координаты пересчитаются сами
GOLDEN = math.pi * (3 - math.sqrt(5))


# --------------------------------------------------------------------------- проекция
def _merc(lat: float) -> float:
    return math.degrees(math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))


class Projection:
    def __init__(self, lon0: float, lon1: float, lat0: float, lat1: float):
        self.lon0, self.top = lon0, _merc(lat1)
        self.k = WIDTH / (lon1 - lon0)
        self.width, self.height = WIDTH, round((self.top - _merc(lat0)) * self.k, 2)

    def xy(self, lat: float, lon: float) -> tuple[float, float]:
        return round((lon - self.lon0) * self.k, 3), round((self.top - _merc(lat)) * self.k, 3)

    def latlon(self, x: float, y: float) -> tuple[float, float]:
        lat = math.degrees(2 * math.atan(math.exp(math.radians(self.top - y / self.k))) - math.pi / 2)
        return lat, x / self.k + self.lon0


def _rings(geometry: dict) -> list[list[list[float]]]:
    """Все кольца геометрии GeoJSON: внешние и дырки подряд, как их рисует fill-rule evenodd."""
    polys = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    return [ring for poly in polys for ring in poly]


def _centroid(ring: list[tuple[float, float]]) -> tuple[float, float, float]:
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        f = x0 * y1 - x1 * y0
        a, cx, cy = a + f, cx + (x0 + x1) * f, cy + (y0 + y1) * f
    if abs(a) < 1e-12:
        return ring[0][0], ring[0][1], 0.0
    return cx / (3 * a), cy / (3 * a), abs(a) / 2


def _inside(x: float, y: float, ring: list[tuple[float, float]]) -> bool:
    hit = False
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            hit = not hit
    return hit


@lru_cache(maxsize=1)
def regions() -> dict:
    """Границы округов в готовых координатах: {width, height, items: [{name, d, cx, cy, box}]}."""
    gj = json.loads((GEO / "municipalities.geojson").read_text(encoding="utf-8"))
    pts = [c for f in gj["features"] for ring in _rings(f["geometry"]) for c in ring]
    lons, lats = [c[0] for c in pts], [c[1] for c in pts]
    pad_lon, pad_lat = (max(lons) - min(lons)) * 0.02, (max(lats) - min(lats)) * 0.03
    pr = Projection(min(lons) - pad_lon, max(lons) + pad_lon, min(lats) - pad_lat, max(lats) + pad_lat)
    items = []
    for f in gj["features"]:
        rings = [[pr.xy(lat, lon) for lon, lat in ring] for ring in _rings(f["geometry"])]
        d = "".join("M" + "L".join(f"{x:.2f},{y:.2f}" for x, y in ring) + "Z" for ring in rings)
        xs, ys = [p[0] for r in rings for p in r], [p[1] for r in rings for p in r]
        big = max(rings, key=lambda r: _centroid(r)[2])
        cx, cy, _ = _centroid(big)
        if not _inside(cx, cy, big):                    # у вогнутого округа центр тяжести может выпасть наружу
            cx, cy = min(big, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
        items.append({"name": f["properties"]["name"], "d": d, "cx": round(cx, 2), "cy": round(cy, 2),
                      "box": [round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2)]})
    return {"width": pr.width, "height": pr.height, "items": items, "projection": pr}


def available() -> bool:
    return all((GEO / n).is_file() for n in ("municipalities.geojson", "addresses.tsv.gz", "streets.tsv.gz"))


# --------------------------------------------------------------------------- ключи улиц и номеров
_ORDINAL = re.compile(r"(\d+)\s*-?\s*(?:й|я|ой|ая|ый|ий|го|ти|и)(?![а-яё])")
_LATIN = str.maketrans("abcekmhopxt", "авсекмнорхт")


def street_key(name: str | None) -> tuple[str, ...]:
    """Ключ улицы: без типа, регистра и окончаний, слова по алфавиту («Невского Александра» = «Александра
    Невского», «Каштановая Аллея» = «Каштановая аллея»). Разбор слов — тот же, что у адресов обращений."""
    s = _ORDINAL.sub(r"\1", str(name or "").lower().replace("ё", "е"))
    return tuple(sorted(stem(w) for w in _addr_norm(s).split()))


def number_key(number, korpus=None) -> str:
    """«12 Б», «12б» → «12б»; корпус — «12к1» (в OpenStreetMap пишут «12 к1», у нас корпус отдельным полем)."""
    s = str(number or "").lower().replace("ё", "е").translate(_LATIN)
    s = re.sub(r"\s*(?:корпус|корп\.?|кор\.?|к\.?)\s*(?=\d)", "к", s)
    s = re.sub(r"[\s«»\"'.]", "", s)
    k = str(korpus if korpus is not None else "").strip().lower()
    if k.endswith(".0"):
        k = k[:-2]
    if k and k not in ("nan", "none", "0") and "к" not in s:
        s += "к" + k
    return s


def number_parts(num: str) -> list[str]:
    """Под какими номерами искать точку: «13;15» — это и 13, и 15; «12-14» — и 12, и 14; сам номер — первым."""
    out = [num]
    for part in re.split(r"[;,]", num):
        m = re.fullmatch(r"(\d+[а-я]?)-(\d+[а-я]?)", part)
        ends = [m.group(1), m.group(2)] if m and int(re.match(r"\d+", m.group(1)).group()) < int(re.match(r"\d+", m.group(2)).group()) else [part]
        out += [e for e in ends if e and e not in out]
    return out


def _digits(num: str) -> int | None:
    m = re.match(r"\d+", num)
    return int(m.group()) if m else None


class Gazetteer:
    """Справочник адресных точек одного округа."""

    def __init__(self):
        self.houses: dict[tuple, dict[str, list[tuple[str, float, float]]]] = {}     # улица → номер → [(пункт, lat, lon)]
        self.streets: dict[tuple, list[tuple[str, float, float, float]]] = {}       # улица → [(пункт, lat, lon, длина)]
        self.place_size: dict[str, int] = {}
        self._alias: dict[tuple, tuple | None] = {}

    def add_house(self, place, street, number, lat, lon):
        nums = self.houses.setdefault(street_key(street), {})
        for n in number_parts(number_key(number)):
            nums.setdefault(n, []).append((place, lat, lon))
        self.place_size[place] = self.place_size.get(place, 0) + 1

    def add_street(self, place, street, lat, lon, length):
        self.streets.setdefault(street_key(street), []).append((place, lat, lon, length))

    def canon(self, key: tuple) -> tuple | None:
        """Ключ улицы в справочнике. Сокращения («Ст. Лейт. Сибирякова», «А. Невского», «Гагарина» вместо
        «Юрия Гагарина») принимаются, только если указывают на одну улицу округа."""
        if key in self.houses or key in self.streets:
            return key
        if key not in self._alias:
            full = [w for w in key if len(w) >= 4 and not w.isdigit()]
            found = set()
            if full:
                for have in set(self.houses) | set(self.streets):
                    rest = list(have)
                    ok = True
                    for w in sorted(key, key=len, reverse=True):
                        hit = next((r for r in rest if r == w), None) or next(
                            (r for r in rest if not w.isdigit() and r.startswith(w)), None)
                        if hit is None:
                            ok = False
                            break
                        rest.remove(hit)
                    # лишнее слово в справочнике допускаем одно («Юрия»), и только при длинной фамилии у нас
                    if ok and len(rest) <= (1 if len(rest) < len(have) and max(map(len, full)) >= 5 else 0):
                        found.add(have)
            hit = self._same(found)
            if hit is None and any(len(w) == 1 for w in key) and full:
                # у нас «Ю. Гагарина», в справочнике просто «улица Гагарина»: инициал можно опустить
                hit = self.canon(tuple(w for w in key if len(w) > 1))
            self._alias[key] = hit
        return self._alias[key]

    def _same(self, found: set) -> tuple | None:
        """Несколько записей — это одна улица, если они отличаются только сокращением («Александра Невского»
        и «А. Невского»); тогда берём ту, где больше домов."""
        if not found:
            return None
        best = max(found, key=lambda k: (len(self.houses.get(k, ())), k))
        for other in found:
            a, b = sorted(best), sorted(other)
            if len(a) != len(b) or not all(x.startswith(y) or y.startswith(x) for x, y in zip(a, b)):
                return None
        return best

    def _pick(self, cands: list[tuple]) -> tuple:
        """Одна и та же улица есть в нескольких посёлках округа — берём самый большой населённый пункт."""
        return max(cands, key=lambda c: (self.place_size.get(c[0], 0), c[0]))

    def find(self, street, number, korpus=None) -> tuple[float, float, str, str] | None:
        """(lat, lon, вид, населённый пункт) или None, если в округе нет такой улицы."""
        key = self.canon(street_key(street))
        if key is None:
            return None
        nums = self.houses.get(key, {})
        want = number_key(number, korpus)
        if want in nums:
            place, lat, lon = self._pick(nums[want])
            return lat, lon, "house", place
        base = number_key(number)
        m = re.fullmatch(r"(\d+[а-я]?)-(\d+[а-я]?)", base)
        if m:
            a, b = m.group(1), m.group(2)
            if _digits(a) < _digits(b):
                tries = [(a, "house"), (b, "house")]                    # «10-14» — один дом на несколько номеров
            else:
                tries = [(f"{a}/{b}", "house"), (f"{a}к{b}", "house"), (a, "near")]   # «15-1» — корпус или квартира
        else:
            tries = [(base, "near")]                                    # корпуса в справочнике нет — сам дом
        tries.append((re.sub(r"\D.*", "", base), "near"))               # без литеры — соседний дом
        for cand, kind in tries:
            if cand and cand != want and cand in nums:
                place, lat, lon = self._pick(nums[cand])
                return lat, lon, kind, place
        n = _digits(base)
        if n is not None and nums:
            # ближайший по номеру дом той же стороны улицы, не дальше шести номеров
            best = None
            for other, cands in nums.items():
                m = _digits(other)
                if m is None or abs(m - n) > 6:
                    continue
                rank = (abs(m - n) + (0 if m % 2 == n % 2 else 0.5), other)
                if best is None or rank < best[0]:
                    best = (rank, cands)
            if best:
                place, lat, lon = self._pick(best[1])
                return lat, lon, "near", place
        if key in self.streets:
            place, lat, lon, _ = max(self.streets[key], key=lambda s: (self.place_size.get(s[0], 0), s[3]))
            return lat, lon, "street", place
        if nums:
            place, lat, lon = self._pick([c for cs in nums.values() for c in cs])
            return lat, lon, "street", place
        return None


@lru_cache(maxsize=1)
def gazetteers() -> dict[str, Gazetteer]:
    out: dict[str, Gazetteer] = {}
    with gzip.open(GEO / "addresses.tsv.gz", "rt", encoding="utf-8") as f:
        for line in f:
            mun, place, street, number, lat, lon = line.rstrip("\n").split("\t")
            out.setdefault(mun, Gazetteer()).add_house(place, street, number, float(lat), float(lon))
    with gzip.open(GEO / "streets.tsv.gz", "rt", encoding="utf-8") as f:
        for line in f:
            mun, place, street, lat, lon, length = line.rstrip("\n").split("\t")
            out.setdefault(mun, Gazetteer()).add_street(place, street, float(lat), float(lon), float(length))
    return out


def locate(municipality: str | None, street: str | None, number, korpus=None) -> tuple[float, float, str, str, str] | None:
    """Где стоит дом: (lat, lon, вид, населённый пункт, округ, в котором лежит точка). None — места нет.

    Сначала ищем в своём округе. Если такой улицы там нет вовсе, смотрим остальные: округ в данных — это
    ведомство, принявшее обращение, и он не всегда совпадает с местом дома. Чужой округ принимается, только
    когда ответ один: точный адрес есть в единственном округе области или улица есть в единственном.
    """
    reg = regions()
    all_g = gazetteers()
    own = all_g.get(municipality) if municipality else None
    hit = own.find(street, number, korpus) if own and street else None
    if hit:
        return (*hit, municipality)
    if street:
        other = [(m, h) for m, g in all_g.items() if m != municipality and (h := g.find(street, number, korpus))]
        exact = [x for x in other if x[1][2] == "house"]
        pick = exact[0] if len(exact) == 1 else other[0] if len(other) == 1 and not exact else None
        if pick:
            return (*pick[1], pick[0])
    item = next((r for r in reg["items"] if r["name"] == municipality), None)
    if item is None:
        return None
    pr: Projection = reg["projection"]
    return (*pr.latlon(item["cx"], item["cy"]), "region", "", municipality)


# --------------------------------------------------------------------------- координаты домов в базе
def ensure(con) -> dict:
    """Проставляет координаты домам, у которых их ещё нет или изменился адрес. Возвращает доли по видам."""
    for stmt in SCHEMA:
        con.execute(text(stmt))
    have = {int(r[0]): r[1] for r in con.execute(text("SELECT house_id, sig FROM t_house_geo"))}
    pr: Projection = regions()["projection"]
    rows, alive = [], set()
    for hid, mun, street, number, korpus in con.execute(text(
            "SELECT house_id, district, street, number, korpus FROM houses ORDER BY house_id")).fetchall():
        alive.add(int(hid))
        sig = f"{VERSION}|{mun}|{street}|{number}|{korpus}"
        if have.get(int(hid)) == sig:
            continue
        hit = locate(mun, street, number, korpus)
        if hit is None:
            continue
        lat, lon, kind, place, region = hit
        x, y = pr.xy(lat, lon)
        if kind == "region":
            # дома без найденной улицы не складываем в одну точку: раскладываем вокруг центра округа по спирали
            # (место зависит только от номера дома, поэтому при дозаписи новых домов старые не сдвигаются)
            r, a = 0.09 * math.sqrt(int(hid) % 997 + 1), int(hid) * GOLDEN
            x, y = round(x + r * math.cos(a), 3), round(y + r * math.sin(a), 3)
            lat, lon = pr.latlon(x, y)
        rows.append({"h": int(hid), "x": x, "y": y, "lat": round(lat, 6), "lon": round(lon, 6), "k": kind,
                     "p": place or None, "r": region, "s": sig})
    gone = [h for h in have if h not in alive]
    if gone:
        con.execute(text("DELETE FROM t_house_geo WHERE house_id = :h"), [{"h": h} for h in gone])
    if rows:
        con.execute(text("INSERT OR REPLACE INTO t_house_geo (house_id, x, y, lat, lon, kind, place, region, sig) "
                         "VALUES (:h, :x, :y, :lat, :lon, :k, :p, :r, :s)"), rows)
    return coverage(con)


def coverage(con) -> dict:
    """Сколько домов стоит по найденным координатам — для отчёта и подписи на карте."""
    total = con.execute(text("SELECT COUNT(*) FROM houses")).scalar() or 0
    kinds = {k: int(n) for k, n in con.execute(text("SELECT kind, COUNT(*) FROM t_house_geo GROUP BY kind"))}
    placed = sum(kinds.values())
    return {"houses": int(total), "placed": placed, "exact": kinds.get("house", 0), "near": kinds.get("near", 0),
            "street": kinds.get("street", 0), "region": kinds.get("region", 0),
            "share_exact": round(kinds.get("house", 0) / total, 4) if total else 0.0,
            "share_found": round((kinds.get("house", 0) + kinds.get("near", 0)) / total, 4) if total else 0.0}
