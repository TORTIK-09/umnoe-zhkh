"""Справочник «улица → район города» (спека 4): для больших городов, где инспекторы делят город по районам.

Начальные данные — districts.json (собран по открытой карте OpenStreetMap). Рабочая копия живёт в таблице
t_street_districts: администратор может добавить, изменить и убрать улицу. Ручные правки при обновлении
начальных данных не затираются.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text

HERE = Path(__file__).parent
TYPES = (r"улица|ул|проспект|пр-кт|пр-т|просп|пр|переулок|пер|проезд|пр-д|бульвар|б-р|бул|площадь|пл|набережная|наб|"
         r"шоссе|ш|аллея|ал|тупик|туп|линия|дорога|тракт|микрорайон|мкр|посёлок|поселок|пос|снт|ст")
_TYPE = re.compile(rf"(?<![а-яa-z0-9])(?:{TYPES})(?![а-яa-z0-9])\.?")
_STUCK = re.compile(r"^(?i:ул|пер|пр-кт|просп|наб|пл)\.?(?=[А-ЯЁ])")       # «УлКрасная» — тип прилип к названию

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS t_street_districts (
        municipality TEXT NOT NULL, street_key TEXT NOT NULL, street_name TEXT NOT NULL,
        district TEXT, also TEXT, source TEXT NOT NULL DEFAULT 'osm', updated_at TEXT, updated_by INTEGER,
        PRIMARY KEY (municipality, street_key)
    )""",
)


def norm_street(name: str | None) -> str:
    """Ключ улицы: без типа («улица», «пр-кт»), регистра, «ё», точек и лишних пробелов; слова по алфавиту,
    чтобы «Невского Александра» и «Александра Невского» совпали."""
    s = _STUCK.sub("", str(name or "").strip())
    s = s.lower().replace("ё", "е")
    s = _TYPE.sub(" ", s)
    s = re.sub(r"(\d+)\s*-?\s*(?:й|я|ой|ая|ый|ий|го|ти|и)(?![а-я])", r"\1", s)     # «1-й» и «1-я» → «1»
    s = re.sub(r"[^а-яa-z0-9]+", " ", s)
    words = [w for w in s.split() if w]
    return " ".join(sorted(words))


@lru_cache(maxsize=1)
def seed_data() -> dict:
    return json.loads((HERE / "districts.json").read_text(encoding="utf-8"))


DEMO_QUARTERS = ("Северный квартал", "Центральный квартал", "Южный квартал")
DEMO_BIG = 3        # в вымышленном городе районы есть у трёх самых больших муниципалитетов, у остальных — нет


def ensure(con) -> None:
    """Создаёт таблицу и наполняет её начальными данными; ручные правки не трогает.

    Настоящий город — улицы из districts.json. Вымышленный город — условное деление: три самых больших
    муниципалитета разбиты на кварталы по улицам, у остальных районов нет (как у небольших округов в жизни).
    """
    for stmt in SCHEMA:
        con.execute(text(stmt))
    hc = {r[1] for r in con.execute(text("PRAGMA table_info(houses)"))}
    here = [r[0] for r in con.execute(text(
        "SELECT district FROM houses WHERE district IS NOT NULL GROUP BY district ORDER BY COUNT(*) DESC, district"))] \
        if "district" in hc else []
    data = seed_data()
    have = {(r[0], r[1]) for r in con.execute(text("SELECT municipality, street_key FROM t_street_districts"))}
    if data["municipality"] in here:
        rows = [{"m": data["municipality"], "k": s["key"], "n": s["name"], "d": s.get("district"),
                 "a": ";".join(s.get("also") or []) or None, "src": "osm"}
                for s in data["streets"] if (data["municipality"], s["key"]) not in have]
    else:
        # начальные данные чужого города здесь не нужны
        con.execute(text("DELETE FROM t_street_districts WHERE source = 'osm' AND municipality = :m"), {"m": data["municipality"]})
        rows = []
        if "street" in hc and not con.execute(text("SELECT 1 FROM t_street_districts LIMIT 1")).first():
            for mun in here[:DEMO_BIG]:
                streets = sorted({r[0] for r in con.execute(text(
                    "SELECT DISTINCT street FROM houses WHERE district = :m AND street IS NOT NULL"), {"m": mun})})
                seen = set()
                for i, name in enumerate(streets):
                    key = norm_street(name)
                    if key and key not in seen:
                        seen.add(key)
                        rows.append({"m": mun, "k": key, "n": name, "d": DEMO_QUARTERS[i % len(DEMO_QUARTERS)], "a": None, "src": "demo"})
    if rows:
        con.execute(text("INSERT INTO t_street_districts (municipality, street_key, street_name, district, also, source) "
                         "VALUES (:m, :k, :n, :d, :a, :src)"), rows)


class Resolver:
    """Район по улице. Сначала точное совпадение ключа; иначе — запись с инициалом («А.Невского») или
    одной фамилией («Гагарина»), если она однозначно указывает на один район."""

    def __init__(self, rows):
        self.exact = {(m, k): d for m, k, d in rows}
        self.by_mun: dict[str, list[tuple[set, str]]] = {}
        for m, k, d in rows:
            self.by_mun.setdefault(m, []).append((set(k.split()), d))
        self._cache: dict = {}

    def get(self, municipality: str | None, street: str | None) -> str | None:
        if not municipality or not street:
            return None
        key = (municipality, norm_street(street))
        if key in self.exact:
            return self.exact[key]
        if key not in self._cache:
            words = key[1].split()
            full = [w for w in words if len(w) > 1]
            initials = [w for w in words if len(w) == 1 and w.isalpha()]
            found = set()
            if full and all(len(w) >= 4 for w in full):
                for have, d in self.by_mun.get(municipality, ()):
                    rest = have - set(full)
                    if set(full) <= have and len(rest) <= max(1, len(initials)) and all(any(r.startswith(i) for r in rest) for i in initials):
                        found.add(d)
            self._cache[key] = found.pop() if len(found) == 1 else None
        return self._cache[key]


def lookup(con) -> Resolver:
    return Resolver(con.execute(text(
        "SELECT municipality, street_key, district FROM t_street_districts WHERE district IS NOT NULL AND district != ''")).fetchall())


def districts_of(con, municipality: str | None = None) -> dict[str, list[str]]:
    """Какие районы есть в каждом муниципалитете (из справочника)."""
    out: dict[str, list[str]] = {}
    for m, d in con.execute(text("SELECT DISTINCT municipality, district FROM t_street_districts "
                                 "WHERE district IS NOT NULL AND district != '' ORDER BY 1, 2")):
        if municipality is None or m == municipality:
            out.setdefault(m, []).append(d)
    return out


def inspector_districts(con, user_id: int) -> list[str]:
    # Схема заявок может ещё не быть инициализирована при первом входе.
    if not con.execute(text("SELECT 1 FROM pragma_table_info('t_inspectors') WHERE name = 'districts'")).scalar():
        return []
    value = con.execute(text("SELECT districts FROM t_inspectors WHERE user_id = :u"), {"u": user_id}).scalar()
    return [district.strip() for district in (value or "").split(";") if district.strip()]


def upsert(con, municipality: str, street_name: str, district: str | None, actor_id: int | None) -> dict:
    name = " ".join(str(street_name or "").split())
    key = norm_street(name)
    if not municipality or not key:
        raise ValueError("Укажите муниципалитет и название улицы")
    district = " ".join(str(district or "").split()) or None
    con.execute(text(
        "INSERT INTO t_street_districts (municipality, street_key, street_name, district, source, updated_at, updated_by) "
        "VALUES (:m, :k, :n, :d, 'manual', :at, :u) ON CONFLICT(municipality, street_key) DO UPDATE SET "
        "street_name = excluded.street_name, district = excluded.district, source = 'manual', updated_at = excluded.updated_at, "
        "updated_by = excluded.updated_by"),
        {"m": municipality, "k": key, "n": name[:200], "d": district, "at": datetime.now().isoformat(timespec="seconds"), "u": actor_id})
    return {"municipality": municipality, "street_key": key, "street_name": name, "district": district}


def remove(con, municipality: str, street_key: str) -> int:
    return con.execute(text("DELETE FROM t_street_districts WHERE municipality = :m AND street_key = :k"),
                       {"m": municipality, "k": street_key}).rowcount
