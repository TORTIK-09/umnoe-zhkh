"""Город «Новоречинск»: районы, улицы, дома, управляющие компании, сети, погода."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd

from domovoy.config import SimConfig


class Rand:
    """Быстрые скалярные случайные числа поверх numpy Generator (детерминированно по зерну)."""

    _N = 8192

    def __init__(self, seed_seq):
        self.g = np.random.default_rng(seed_seq)
        self._buf = self.g.random(self._N).tolist()
        self._i = 0

    def u(self) -> float:
        i = self._i
        if i >= self._N:
            self._buf = self.g.random(self._N).tolist()
            i = 0
        self._i = i + 1
        return self._buf[i]

    def uniform(self, a: float, b: float) -> float:
        return a + (b - a) * self.u()

    def randint(self, a: int, b: int) -> int:
        """Целое из [a, b] включительно."""
        return a + int(self.u() * (b - a + 1))

    def chance(self, p: float) -> bool:
        return self.u() < p

    def choice(self, seq):
        return seq[int(self.u() * len(seq))]

    def weighted(self, items, weights):
        x = self.u() * sum(weights)
        acc = 0.0
        for item, w in zip(items, weights):
            acc += w
            if x < acc:
                return item
        return items[-1]

    def shuffle(self, lst: list) -> list:
        for i in range(len(lst) - 1, 0, -1):
            j = int(self.u() * (i + 1))
            lst[i], lst[j] = lst[j], lst[i]
        return lst

    def sample(self, seq, k: int) -> list:
        lst = list(seq)
        k = min(k, len(lst))
        for i in range(k):
            j = i + int(self.u() * (len(lst) - i))
            lst[i], lst[j] = lst[j], lst[i]
        return lst[:k]

    def expo(self, mean: float) -> float:
        return -mean * math.log(1.0 - self.u())

    def poisson(self, lam: float) -> int:
        if lam <= 0:
            return 0
        limit, k, p = math.exp(-lam), 0, 1.0
        while True:
            p *= self.u()
            if p <= limit:
                return k
            k += 1


# (название, годы застройки от/до, доля домов)
DISTRICTS = [
    ("Центральный", 1932, 1962, 0.13),
    ("Заводской", 1950, 1975, 0.14),
    ("Привокзальный", 1955, 1982, 0.12),
    ("Нагорный", 1960, 1985, 0.12),
    ("Заречный", 1968, 1990, 0.14),
    ("Северный", 1975, 1996, 0.13),
    ("Приречный", 1985, 2010, 0.11),
    ("Юбилейный", 2004, 2023, 0.11),
]

STREETS = [
    ("ул.", "Ленина"), ("пр-т", "Мира"), ("ул.", "Советская"), ("ул.", "Гагарина"),
    ("пр-т", "Победы"), ("ул.", "Садовая"), ("ул.", "Школьная"), ("ул.", "Лесная"),
    ("ул.", "Молодёжная"), ("ул.", "Набережная"), ("пр-т", "Строителей"), ("ул.", "Октябрьская"),
    ("ул.", "Комсомольская"), ("ул.", "Пушкина"), ("ул.", "Кирова"), ("ул.", "Чкалова"),
    ("ул.", "Чапаева"), ("ул.", "Горького"), ("ул.", "Первомайская"), ("ул.", "Пролетарская"),
    ("ул.", "Заводская"), ("ул.", "Железнодорожная"), ("ул.", "Трудовая"), ("ул.", "Полевая"),
    ("ул.", "Луговая"), ("пр-т", "Космонавтов"), ("ул.", "Энергетиков"), ("ул.", "Металлургов"),
    ("ул.", "Химиков"), ("ул.", "Текстильщиков"), ("ул.", "Геологов"), ("ул.", "Лермонтова"),
    ("ул.", "Некрасова"), ("ул.", "Чехова"), ("ул.", "Толстого"), ("ул.", "Маяковского"),
    ("ул.", "Суворова"), ("ул.", "Кутузова"), ("ул.", "Жукова"), ("ул.", "Калинина"),
    ("ул.", "Дзержинского"), ("ул.", "Фрунзе"), ("ул.", "Свердлова"), ("ул.", "Куйбышева"),
    ("ул.", "Орджоникидзе"), ("ул.", "Менделеева"), ("ул.", "Ломоносова"), ("ул.", "Циолковского"),
    ("ул.", "Мичурина"), ("ул.", "Тимирязева"), ("ул.", "Вокзальная"), ("ул.", "Парковая"),
    ("ул.", "Спортивная"), ("ул.", "Солнечная"), ("ул.", "Весенняя"), ("ул.", "Рябиновая"),
    ("ул.", "Берёзовая"), ("ул.", "Сосновая"), ("ул.", "Кленовая"), ("ул.", "Озёрная"),
    ("ул.", "Степная"), ("ул.", "Тополиная"), ("пер.", "Почтовый"), ("пер.", "Аптечный"),
    ("б-р", "Сиреневый"), ("б-р", "Каштановый"),
]
OLD_STREET_NAMES = ["Жданова", "Ворошилова", "Будённого", "Коминтерна"]

UK_NAMES = [
    "УК «Уютный дом»", "ЖЭУ-3", "УК «Жилкомсервис»", "УК «Наш дом»", "ООО «Домоуправ»",
    "УК «Комфорт»", "ЖЭК № 7", "УК «Заречье»", "УК «Северная»", "ООО «ЖилСтройСервис»",
    "УК «Центр»", "ЖЭУ-12", "УК «Надёжная»", "УК «Гарант»", "ООО «Теплый стан»",
    "УК «Новый квартал»", "УК «Привокзальная»", "ЖЭК № 2", "УК «Жилищник»", "УК «Доверие»",
    "ООО «Ремжилсервис»", "УК «Нагорная»", "УК «Речная»", "УК «Эталон»", "ЖЭУ-5",
    "УК «Содружество»", "УК «Стандарт»", "ООО «Городская управляющая компания»",
    "УК «Квартал»", "УК «Мастер»",
]

MAP_W, MAP_H = 1200, 800


@dataclass
class City:
    houses: pd.DataFrame
    uks: pd.DataFrame
    heat_nodes: pd.DataFrame
    water_sections: pd.DataFrame
    streets: pd.DataFrame
    districts: pd.DataFrame
    weather: pd.DataFrame
    street_aliases: pd.DataFrame
    heating_periods: list = field(default_factory=list)  # [(date начала, date конца)]


def _split(total: int, weights: list[float], minimum: int) -> list[int]:
    """Разложить total на части пропорционально весам, каждая не меньше minimum."""
    s = sum(weights)
    parts = [max(minimum, int(total * w / s)) for w in weights]
    i = 0
    while sum(parts) < total:
        parts[i % len(parts)] += 1
        i += 1
    while sum(parts) > total:
        j = max(range(len(parts)), key=lambda k: parts[k])
        parts[j] -= 1
    return parts


def _chunks(n: int, lo: int, hi: int, pick_lo: int, pick_hi: int, R: Rand) -> list[int]:
    """Разбить n на куски размером lo..hi."""
    out, rem = [], n
    while rem > 0:
        if rem <= hi:
            out.append(rem)
            break
        size = R.randint(pick_lo, pick_hi)
        if rem - size < lo:
            size = rem - lo
            if size > hi:
                size = rem // 2
        out.append(size)
        rem -= size
    return out


def _house_passport(year: int, R: Rand) -> tuple:
    if year < 1958:
        series = "сталинский кирпич"
        floors = R.weighted([3, 4, 5], [0.3, 0.4, 0.3])
        entrances = R.randint(2, 5)
        roof = "скатная"
    elif year < 1973:
        series = R.weighted(["1-447", "1-464"], [0.5, 0.5])
        floors = R.weighted([4, 5], [0.15, 0.85])
        entrances = R.randint(2, 6)
        roof = R.weighted(["скатная", "плоская"], [0.5, 0.5])
    elif year < 1992:
        series = R.weighted(["111-90", "121", "1-468"], [0.4, 0.35, 0.25])
        floors = R.weighted([5, 9, 12], [0.22, 0.66, 0.12])
        entrances = R.randint(1, 8) if floors == 9 else R.randint(1, 5)
        roof = "плоская"
    elif year < 2006:
        series = R.weighted(["панель-97", "кирпич-90"], [0.6, 0.4])
        floors = R.weighted([9, 10, 14], [0.5, 0.35, 0.15])
        entrances = R.randint(1, 6)
        roof = "плоская"
    else:
        series = R.weighted(["монолит", "панель-новая"], [0.65, 0.35])
        floors = R.weighted([10, 12, 16, 17], [0.3, 0.25, 0.3, 0.15])
        entrances = R.randint(1, 4)
        roof = "плоская"
    elevator = floors >= 6
    if year < 1995:
        gas = floors <= 9 and R.chance(0.85)
    else:
        gas = R.chance(0.1)
    return series, floors, entrances, roof, elevator, gas


def build_city(cfg: SimConfig) -> City:
    R = Rand([cfg.seed, 101])
    n = cfg.n_houses
    nd = len(DISTRICTS)

    # --- улицы по районам ---------------------------------------------------
    per_district = _split(n, [d[3] for d in DISTRICTS], 4)
    n_streets = max(12, min(len(STREETS), n // 25))
    street_pool = R.shuffle(list(STREETS))[:n_streets]
    streets_per_d = _split(n_streets, [d[3] for d in DISTRICTS], 1)

    cell_w, cell_h = MAP_W / 4, MAP_H / 2
    districts_rows, streets_rows, house_rows = [], [], []
    pos = 0
    hid = 0
    new_year_hi = cfg.start.year - 2
    for di, (dname, y_lo, y_hi, _w) in enumerate(DISTRICTS):
        dx = (di % 4) * cell_w + 12
        dy = (di // 4) * cell_h + 12
        dw, dh = cell_w - 24, cell_h - 24
        districts_rows.append((dname, round(dx, 1), round(dy, 1), round(dw, 1), round(dh, 1)))
        s_d = streets_per_d[di]
        my_streets = street_pool[pos:pos + s_d]
        pos += s_d
        counts = _split(per_district[di], [R.uniform(0.6, 1.4) for _ in range(s_d)], 2)
        for si, ((stype, sname), m) in enumerate(zip(my_streets, counts)):
            sy = dy + dh * (si + 0.5) / s_d
            x1, x2 = dx + 8, dx + dw - 8
            streets_rows.append((sname, stype, dname, round(x1, 1), round(sy, 1), round(x2, 1), round(sy, 1)))
            slots = max(1, (m + 1) // 2)
            step = (x2 - x1) / slots
            num, korpus_k, korpus_left = 0, 0, 0
            for i in range(m):
                if korpus_left > 0:
                    korpus_k += 1
                    korpus_left -= 1
                else:
                    num += 1
                    korpus_k = 0
                    if m - i >= 3 and R.chance(0.09):
                        korpus_k = 1
                        korpus_left = R.randint(1, 2)
                year = min(R.randint(y_lo, y_hi), new_year_hi)
                series, floors, entrances, roof, elevator, gas = _house_passport(year, R)
                hid += 1
                w = round(min(18.0, step * 0.8) * (0.55 + 0.45 * entrances / 8), 1)
                h = 8.0
                x = round(x1 + (i // 2 + 0.5) * step - w / 2, 1)
                y = round(sy - 6 - h if i % 2 == 0 else sy + 6, 1)
                korpus = str(korpus_k) if korpus_k else ""
                address = f"{stype} {sname}, д. {num}" + (f", к. {korpus}" if korpus else "")
                house_rows.append([hid, dname, sname, num, korpus, address, x, y, w, h, year, series,
                                   floors, entrances, entrances * floors * 4, roof, elevator, gas,
                                   0, "", ""])

    # --- новостройки (гарантийные дома) --------------------------------------
    n_new = max(1, n // 150)
    last_district = [r for r in house_rows if r[1] == DISTRICTS[-1][0]]
    for r in R.sample(last_district, n_new):
        year = cfg.start.year - R.randint(0, 1)
        series, floors, entrances, roof, elevator, gas = _house_passport(year, R)
        r[10:18] = [year, series, floors, entrances, entrances * floors * 4, roof, elevator, gas]

    # --- управляющие компании ----------------------------------------------
    n_uk = max(6, min(len(UK_NAMES), n // 60))
    n_bad = max(1, round(n_uk * 0.15))
    names = R.shuffle(list(UK_NAMES))[:n_uk]
    bad_idx = R.sample(range(n_uk), n_bad)
    uk_rows = []
    for i in range(n_uk):
        q = R.uniform(0.2, 0.38) if i in bad_idx else R.uniform(0.5, 0.95)
        uk_rows.append((i + 1, names[i], round(q, 3)))
    home = {i + 1: i % nd for i in range(n_uk)}
    by_district = {di: [u for u, d in home.items() if d == di] for di in range(nd)}
    d_index = {d[0]: i for i, d in enumerate(DISTRICTS)}
    all_uk = [u[0] for u in uk_rows]
    for r in house_rows:
        local = by_district[d_index[r[1]]]
        r[18] = R.choice(local) if local and R.chance(0.7) else R.choice(all_uk)

    # --- тепловые пункты и водопроводные участки -----------------------------
    heat_rows, water_rows = [], []
    for dname, *_ in DISTRICTS:
        rows = [r for r in house_rows if r[1] == dname]
        i = 0
        for size in _chunks(len(rows), 4, 10, 5, 8, R):
            node_id = f"ТП-{len(heat_rows) + 1:03d}"
            grp = rows[i:i + size]
            i += size
            for r in grp:
                r[19] = node_id
            heat_rows.append((node_id, dname, round(sum(r[6] for r in grp) / size, 1),
                              round(sum(r[7] for r in grp) / size, 1)))
        rows_x = sorted(rows, key=lambda r: (r[6], r[0]))
        i = 0
        for size in _chunks(len(rows_x), 8, 25, 10, 20, R):
            sec_id = f"ВУ-{len(water_rows) + 1:03d}"
            for r in rows_x[i:i + size]:
                r[20] = sec_id
            i += size
            water_rows.append((sec_id, dname))

    houses = pd.DataFrame(house_rows, columns=[
        "house_id", "district", "street", "number", "korpus", "address", "x", "y", "w", "h",
        "year", "series", "floors", "entrances", "apartments", "roof", "elevator", "gas",
        "uk_id", "heat_node", "water_section"])
    houses["elevator"] = houses["elevator"].astype(bool)
    houses["gas"] = houses["gas"].astype(bool)

    # --- переименованная улица ---------------------------------------------
    sizes = houses.groupby("street", sort=False).size()
    renamed = sizes.idxmax()
    aliases = pd.DataFrame([(renamed, R.choice(OLD_STREET_NAMES))], columns=["street", "old_name"])

    # --- погода ------------------------------------------------------------
    days = [cfg.start + timedelta(days=i) for i in range(cfg.days)]
    doy = np.array([d.timetuple().tm_yday for d in days])
    base = 4.5 - 16.0 * np.cos(2 * np.pi * (doy - 20) / 365.0)
    innov = R.g.normal(0.0, 3.2, cfg.days)
    noise = np.zeros(cfg.days)
    acc = 0.0
    for i in range(cfg.days):
        acc = 0.75 * acc + innov[i]
        noise[i] = acc
    temp = np.round(base + noise, 1)
    wet = R.g.random(cfg.days) < 0.38
    precip = np.round(np.where(wet, R.g.gamma(1.2, 3.5, cfg.days), 0.0), 1)
    weather = pd.DataFrame({"date": days, "temp": temp, "precip": precip})

    end = days[-1]
    heating = []
    for y in range(cfg.start.year - 1, end.year + 1):
        s = date(y, 10, 1) + timedelta(days=R.randint(-4, 6))
        e = date(y + 1, 5, 3) + timedelta(days=R.randint(0, 10))
        if e >= cfg.start and s <= end:
            heating.append((s, e))

    return City(
        houses=houses,
        uks=pd.DataFrame(uk_rows, columns=["uk_id", "name", "quality"]),
        heat_nodes=pd.DataFrame(heat_rows, columns=["node_id", "district", "x", "y"]),
        water_sections=pd.DataFrame(water_rows, columns=["section_id", "district"]),
        streets=pd.DataFrame(streets_rows, columns=["street", "type", "district", "x1", "y1", "x2", "y2"]),
        districts=pd.DataFrame(districts_rows, columns=["name", "x", "y", "w", "h"]),
        weather=weather,
        street_aliases=aliases,
        heating_periods=heating,
    )
