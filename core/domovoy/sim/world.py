"""Скрытый мир: дефекты домов, сценарии-ловушки, события и «сырые» обращения."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from domovoy.config import SimConfig
from domovoy.sim.city import City, Rand

CHANNELS = ("portal", "dispatch", "email", "social", "uk_journal")
CH_BASE = (0.34, 0.26, 0.09, 0.13, 0.18)
CH_URGENT = (0.14, 0.48, 0.02, 0.20, 0.16)
STYLES = ("official", "emotional", "verbose", "terse", "slang", "caps", "sloppy")
STYLE_W = (0.15, 0.20, 0.12, 0.18, 0.13, 0.06, 0.16)

NEW_TOPIC = "new_intercom"
NEW_SUBTOPIC = "smart_intercom"
NEW_TOPIC_START_SHARE = 0.62      # 12-й месяц при 540 днях
HELDOUT_SHARE = 0.75              # отложенные формулировки — только после этой доли периода

SCENARIO_KINDS = (
    "clean_obvious", "typos_and_address_variants", "cross_channel_duplicate", "mass_outage",
    "quiet_chronic", "big_vs_small", "serial_complainer", "collective_letter", "non_housing",
    "multi_topic", "seasonal_heating_start", "network_failure", "new_building_warranty",
    "formal_closure_return", "bad_uk", "uk_downgrades_category", "slow_chain", "repaired",
    "uk_change", "new_topic", "address_without_house", "renamed_street", "backdated",
)
SCENARIO_STEP = {
    "clean_obvious": 1, "typos_and_address_variants": 2, "cross_channel_duplicate": 2,
    "mass_outage": 3, "quiet_chronic": 3, "big_vs_small": 3, "serial_complainer": 4,
    "collective_letter": 4, "non_housing": 4, "multi_topic": 4, "seasonal_heating_start": 5,
    "network_failure": 5, "new_building_warranty": 5, "formal_closure_return": 6, "bad_uk": 6,
    "uk_downgrades_category": 6, "slow_chain": 7, "repaired": 7, "uk_change": 7, "new_topic": 8,
    "address_without_house": 8, "renamed_street": 8, "backdated": 8,
}

# Фоновые события: частота на «опорный» дом (100 квартир, средний возраст, средняя УК) в день
BG_RATE = {
    "heating": 0.0058, "hot_water": 0.0030, "cold_water": 0.0022, "sewer": 0.0022, "roof": 0.0017,
    "elevator": 0.0034, "electric": 0.0025, "gas": 0.0008, "entrance": 0.0027, "yard": 0.0032,
    "facade": 0.0012, "pests": 0.0011,
}
NONPROBLEM_RATE = {  # (тема, подтема, вид обращения) -> частота
    ("neighbors", "noise", "neighbors"): 0.0016, ("neighbors", "conflict", "neighbors"): 0.0008,
    ("billing", "bill", "question"): 0.0013, ("billing", "question", "question"): 0.0008,
    ("other", "thanks", "thanks"): 0.0006, ("other", "unclear", "problem"): 0.0009,
}
BG_SUB = {
    "hot_water": (("no_hot_water", 0.40), ("lukewarm", 0.30), ("rusty_hot", 0.15), ("long_drain", 0.15)),
    "cold_water": (("no_cold_water", 0.25), ("low_pressure", 0.30), ("dirty_water", 0.20), ("pipe_leak", 0.25)),
    "sewer": (("clog", 0.55), ("sewer_smell", 0.25), ("riser_leak", 0.15), ("basement_flood", 0.05)),
    "elevator": (("stuck", 0.50), ("trapped", 0.12), ("noise_shake", 0.20), ("doors", 0.18)),
    "electric": (("outage", 0.30), ("surges", 0.20), ("sparks", 0.10), ("no_light_common", 0.40)),
    "gas": (("gas_smell", 0.40), ("no_gas", 0.20), ("ventilation", 0.40)),
    "entrance": (("dirty", 0.40), ("repair", 0.20), ("door", 0.25), ("windows", 0.15)),
    "pests": (("rats", 0.45), ("insects", 0.55)),
}
SCOPE = {
    "no_heat": "house", "no_hot_water": "house", "lukewarm": "house", "rusty_hot": "house",
    "no_cold_water": "house", "dirty_water": "house", "basement_flood": "house", "icicles": "house",
    "gutter": "house", "garbage": "house", "snow": "house", "playground": "house", "plaster_fall": "house",
    "sewer_smell": "entrance", "attic": "entrance", "stuck": "entrance", "trapped": "entrance",
    "noise_shake": "entrance", "doors": "entrance", "surges": "entrance", "sparks": "entrance",
    "no_light_common": "entrance", "gas_smell": "entrance", "dirty": "entrance", "repair": "entrance",
    "door": "entrance", "windows": "entrance", "chute": "entrance", "rats": "entrance",
    NEW_SUBTOPIC: "entrance",
}
URGENT = frozenset(["no_heat", "no_hot_water", "no_cold_water", "outage", "gas_smell", "no_gas", "sparks",
                    "trapped", "stuck", "basement_flood", "pipe_leak", "leak_radiator", "clog"])
N_APPEALS = {
    "apartment": ((1, 2, 3), (0.80, 0.17, 0.03)),
    "entrance": ((1, 2, 3, 4), (0.62, 0.24, 0.10, 0.04)),
    "house": ((1, 2, 3, 4, 5), (0.50, 0.27, 0.14, 0.06, 0.03)),
}
EXTRA_TOPICS = (("entrance", "dirty"), ("yard", "garbage"), ("elevator", "stuck"), ("hot_water", "lukewarm"),
                ("electric", "no_light_common"), ("entrance", "door"), ("pests", "insects"),
                ("cold_water", "low_pressure"), ("roof", "roof_leak"), ("heating", "cold_radiators"),
                ("sewer", "sewer_smell"), ("yard", "playground"), ("facade", "mold"), ("entrance", "repair"))

# вид дефекта -> стадии: (тема, подтемы, с какого дня (от, до), откуда пишут)
DEFECT_KINDS = {
    "roof_chain": [("roof", ("roof_leak", "roof_leak", "attic", "gutter"), (0, 0), "top"),
                   ("facade", ("mold",), (45, 75), "top"),
                   ("electric", ("sparks", "surges", "outage"), (90, 130), "any")],
    "heating_riser": [("heating", ("riser", "cold_radiators", "riser"), (0, 0), "riser"),
                      ("facade", ("mold",), (60, 100), "riser")],
    "sewer_basement": [("sewer", ("clog", "sewer_smell"), (0, 0), "low"),
                       ("sewer", ("basement_flood", "sewer_smell"), (30, 60), "low"),
                       ("pests", ("rats", "insects"), (80, 120), "low")],
    "elevator_wear": [("elevator", ("noise_shake", "doors"), (0, 0), "upper"),
                      ("elevator", ("stuck", "doors"), (40, 70), "upper"),
                      ("elevator", ("trapped", "stuck"), (90, 130), "upper")],
    "wiring": [("electric", ("surges", "no_light_common"), (0, 0), "any"),
               ("electric", ("sparks", "outage", "surges"), (50, 80), "any")],
    "water_pressure": [("cold_water", ("low_pressure",), (0, 0), "upper"),
                       ("cold_water", ("pipe_leak", "dirty_water", "low_pressure"), (60, 90), "any"),
                       ("hot_water", ("rusty_hot", "lukewarm"), (100, 140), "any")],
    "structural": [("facade", ("crack", "seams"), (0, 0), "any"),
                   ("facade", ("plaster_fall", "balcony", "crack"), (70, 110), "any"),
                   ("facade", ("mold", "crack"), (120, 160), "any")],
}
DEFECT_LEVEL = {"roof_chain": "house", "heating_riser": "entrance", "sewer_basement": "house",
                "elevator_wear": "entrance", "wiring": "house", "water_pressure": "house",
                "structural": "house"}
DEFECT_EXTRA_W = (("roof_chain", 0.28), ("heating_riser", 0.12), ("sewer_basement", 0.12),
                  ("elevator_wear", 0.12), ("wiring", 0.12), ("water_pressure", 0.12), ("structural", 0.12))
WARRANTY_SUBS = (("entrance", "door"), ("elevator", "doors"), ("elevator", "stuck"), ("facade", "crack"),
                 ("facade", "seams"), ("cold_water", "pipe_leak"), ("heating", "leak_radiator"),
                 ("electric", "surges"), ("roof", "roof_leak"), ("gas", "ventilation"), ("facade", "mold"),
                 ("sewer", "sewer_smell"), ("hot_water", "lukewarm"), ("entrance", "repair"))
SERIAL_SUBS = (("entrance", "dirty"), ("yard", "garbage"), ("hot_water", "lukewarm"), ("entrance", "repair"),
               ("cold_water", "low_pressure"), ("facade", "seams"), ("yard", "playground"))
COLLECTIVE_SUBS = (("yard", "playground"), ("entrance", "repair"), ("yard", "garbage"), ("facade", "seams"),
                   ("entrance", "windows"), ("roof", "gutter"), ("entrance", "dirty"))

SURNAMES = ["Иванов", "Смирнов", "Кузнецов", "Попов", "Васильев", "Петров", "Соколов", "Михайлов", "Новиков",
            "Фёдоров", "Морозов", "Волков", "Алексеев", "Лебедев", "Семёнов", "Егоров", "Павлов", "Козлов",
            "Степанов", "Николаев", "Орлов", "Андреев", "Макаров", "Никитин", "Захаров", "Зайцев", "Соловьёв",
            "Борисов", "Яковлев", "Григорьев", "Романов", "Воробьёв", "Сергеев", "Кузьмин", "Фролов",
            "Александров", "Дмитриев", "Королёв", "Гусев", "Киселёв", "Ильин", "Максимов", "Поляков", "Сорокин",
            "Виноградов", "Ковалёв", "Белов", "Медведев", "Антонов", "Тарасов", "Жуков", "Баранов", "Филиппов",
            "Комаров", "Давыдов", "Беляев", "Герасимов", "Богданов", "Осипов", "Сидоров", "Матвеев", "Титов",
            "Марков", "Миронов", "Крылов", "Куликов", "Карпов", "Власов", "Мельников", "Денисов", "Гаврилов",
            "Тихонов", "Казаков", "Афанасьев", "Данилов", "Савельев", "Тимофеев", "Фомин", "Чернов", "Абрамов"]
MALE = ["Александр", "Сергей", "Владимир", "Андрей", "Алексей", "Николай", "Дмитрий", "Михаил", "Иван", "Виктор",
        "Юрий", "Евгений", "Игорь", "Олег", "Павел", "Анатолий", "Валерий", "Геннадий", "Максим", "Роман"]
FEMALE = ["Елена", "Татьяна", "Ольга", "Наталья", "Ирина", "Светлана", "Людмила", "Галина", "Анна", "Мария",
          "Валентина", "Нина", "Екатерина", "Любовь", "Надежда", "Тамара", "Марина", "Юлия", "Вера", "Лидия"]
PATR_M = ["Александрович", "Сергеевич", "Владимирович", "Андреевич", "Алексеевич", "Николаевич", "Дмитриевич",
          "Михайлович", "Иванович", "Викторович", "Юрьевич", "Петрович", "Васильевич", "Анатольевич"]
PATR_F = ["Александровна", "Сергеевна", "Владимировна", "Андреевна", "Алексеевна", "Николаевна", "Дмитриевна",
          "Михайловна", "Ивановна", "Викторовна", "Юрьевна", "Петровна", "Васильевна", "Анатольевна"]
MAIL_DOMAINS = ["nrk-mail.example", "pochta.example", "inbox.example", "novorech.example"]
NICK_WORDS = ["kot", "nrk", "sosed", "dom", "zhitel", "mama", "papa", "sun", "wolf", "lisa", "mir", "sever"]
_TRANSLIT = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                     ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r",
                      "s", "t", "u", "f", "h", "c", "ch", "sh", "sch", "", "y", "", "e", "yu", "ya"]))


def _translit(s: str) -> str:
    return "".join(_TRANSLIT.get(ch, ch) for ch in s.lower())


def p_formal(q: float) -> float:
    """Вероятность формального закрытия заявки управляющей компанией качества q."""
    if q < 0.4:
        return 0.7
    return max(0.02, 0.30 * (0.95 - q) / 0.55)


@dataclass
class World:
    defects: pd.DataFrame
    events: pd.DataFrame
    raw_appeals: pd.DataFrame
    people: pd.DataFrame
    scenarios: pd.DataFrame
    uk_history: pd.DataFrame
    meta: dict = field(default_factory=dict)


class _Sim:
    def __init__(self, city: City, cfg: SimConfig):
        self.city, self.cfg = city, cfg
        self.R = Rand([cfg.seed, 202])
        hs = city.houses
        self.H = len(hs)
        self.D = cfg.days
        self.END = cfg.days * 1440
        self.hid = hs["house_id"].tolist()
        self.apts = hs["apartments"].tolist()
        self.floors = hs["floors"].tolist()
        self.entr = hs["entrances"].tolist()
        self.year = hs["year"].tolist()
        self.elev = hs["elevator"].tolist()
        self.gas = hs["gas"].tolist()
        self.roof = hs["roof"].tolist()
        self.series = hs["series"].tolist()
        self.district = hs["district"].tolist()
        self.uk = hs["uk_id"].tolist()
        self.node = hs["heat_node"].tolist()
        self.section = hs["water_section"].tolist()
        self.q_of = dict(zip(city.uks["uk_id"].tolist(), city.uks["quality"].tolist()))
        self.bad_uks = [u for u, q in self.q_of.items() if q < 0.4]
        self.temp = city.weather["temp"].to_numpy()
        self.precip = city.weather["precip"].to_numpy()
        self.dates = city.weather["date"].tolist()
        self.month = [d.month for d in self.dates]
        day_of = {d: i for i, d in enumerate(self.dates)}
        self.heat = np.zeros(self.D, dtype=bool)
        self.season_starts = []
        for s, e in city.heating_periods:
            for i, d in enumerate(self.dates):
                if s <= d <= e:
                    self.heat[i] = True
            if s in day_of:
                self.season_starts.append(day_of[s])
        # следующий «мокрый» день для кровельных событий
        wet = (self.precip >= 2.0) | ((self.temp > -1) & (self.temp < 4) & np.array([m in (2, 3, 4, 11, 12) for m in self.month]))
        self.next_wet = list(range(self.D))
        nxt = self.D
        for i in range(self.D - 1, -1, -1):
            if wet[i]:
                nxt = i
            self.next_wet[i] = nxt
        self.wet = wet

        self.people: list[tuple] = []
        self.pmap: dict[int, int] = {}
        self.appeals: list[list] = []
        self.events: list[tuple] = []
        self.defects: list[dict] = []
        self.scen: list[dict] = []
        self.next_eid = 1
        self.uk_change: dict[int, tuple[int, int]] = {}   # индекс дома -> (старая УК, день смены)
        self.clean: set[int] = set()
        self.reserved: set[int] = set()
        self.new_buildings = [h for h in range(self.H) if self.year[h] >= cfg.start.year - 1]
        self.n_dup = 0
        self.n_multi = 0
        self.n_backdated = 0

    # ------------------------------------------------------------------ утилиты
    def date_of(self, minute: int):
        return self.cfg.start + timedelta(days=int(minute // 1440))

    def quality_at(self, h: int, day: int) -> float:
        ch = self.uk_change.get(h)
        if ch is not None and day < ch[1]:
            return self.q_of[ch[0]]
        return self.q_of[self.uk[h]]

    def tod(self) -> int:
        """Минута суток: ночью пишут редко."""
        x = self.R.u()
        if x < 0.04:
            hour = self.R.randint(0, 6)
        elif x < 0.40:
            hour = self.R.randint(7, 11)
        elif x < 0.70:
            hour = self.R.randint(12, 17)
        else:
            hour = self.R.randint(18, 23)
        return hour * 60 + self.R.randint(0, 59)

    def person(self, h: int, apt: int) -> int:
        key = h * 1000 + apt
        pid = self.pmap.get(key)
        if pid is not None:
            return pid
        R = self.R
        pid = len(self.people) + 1
        self.pmap[key] = pid
        female = R.chance(0.58)
        surname = R.choice(SURNAMES) + ("а" if female else "")
        name = R.choice(FEMALE if female else MALE)
        patr = R.choice(PATR_F if female else PATR_M)
        phone = "79" + "".join(str(R.randint(0, 9)) for _ in range(9))
        email = f"{_translit(surname)}.{_translit(name)[0]}{R.randint(1, 99)}@{R.choice(MAIL_DOMAINS)}"
        handle = f"@{R.choice(NICK_WORDS)}_{_translit(name)}{R.randint(10, 999)}"
        style = R.weighted(STYLES, STYLE_W)
        channel = R.weighted(CHANNELS, CH_BASE)
        self.people.append((pid, self.hid[h], apt, f"{surname} {name} {patr}", phone, email, handle, style,
                            round(R.u(), 3), channel))
        return pid

    def entrance_of(self, h: int, apt: int) -> int:
        return (apt - 1) // (self.floors[h] * 4) + 1

    def apt_at(self, h: int, mode: str, entrance: int | None = None, pos: int | None = None) -> int:
        R = self.R
        fl = self.floors[h]
        e = entrance if entrance else R.randint(1, self.entr[h])
        if mode == "top":
            f = fl if R.chance(0.7) or fl < 2 else fl - 1
        elif mode == "low":
            f = R.randint(1, min(3, fl))
        elif mode == "upper":
            f = R.randint(max(1, fl // 2 + 1), fl)
        else:
            f = R.randint(1, fl)
        p = pos if pos else R.randint(1, 4)
        return (e - 1) * fl * 4 + (f - 1) * 4 + p

    def distinct(self, n: int, gen) -> list[int]:
        out: list[int] = []
        tries = 0
        while len(out) < n and tries < n * 6:
            a = gen()
            tries += 1
            if a not in out:
                out.append(a)
        while len(out) < n:
            out.append(gen())
        return out

    def default_apts(self, h: int, scope: str, n: int, sub: str) -> list[int]:
        R = self.R
        if scope == "apartment":
            mode = "top" if sub == "roof_leak" else ("low" if sub in ("rats",) else "any")
            home = self.apt_at(h, mode)
            out = [home]
            for _ in range(n - 1):
                if R.chance(0.5):
                    out.append(home)
                else:
                    other = home + R.choice((-4, 4, -1, 1))
                    out.append(other if 1 <= other <= self.apts[h] else home)
            return out
        if scope == "entrance":
            e = R.randint(1, self.entr[h])
            mode = "low" if sub in ("sewer_smell", "rats") else "any"
            return self.distinct(n, lambda: self.apt_at(h, mode, e))
        mode = "low" if sub == "basement_flood" else "any"
        return self.distinct(n, lambda: self.apt_at(h, mode))

    def pick_channel(self, pid: int, urgent: bool, weights=None) -> str:
        R = self.R
        if weights is not None:
            return R.weighted(CHANNELS, weights)
        pref = self.people[pid - 1][9]
        if urgent:
            return R.weighted(CHANNELS, CH_URGENT) if R.chance(0.6) else pref
        return pref if R.chance(0.65) else R.weighted(CHANNELS, CH_BASE)

    # ---------------------------------------------------------------- обращение
    def appeal(self, eid, pid, h, apt, topic, sub, t, ev_day, kind, close, *, is_return=False, n_prior=0,
               scope="apartment", ctx="", urgent=False, channel=None, weights=None, text_group=-1,
               allow_dup=True, dup_of=None, extras=True):
        R = self.R
        clean = h in self.clean
        backdated = False
        if kind == "problem" and extras and not clean and not urgent and eid is not None and R.chance(0.02):
            t += R.randint(7, 30) * 1440
            backdated = True
        if t >= self.END:
            return None
        if channel is None:
            channel = self.pick_channel(pid, urgent, weights)
        extra_t = extra_s = None
        if kind == "problem" and extras and not clean and ctx in ("background", "defect", "warranty") and R.chance(0.04):
            et, es = R.choice(EXTRA_TOPICS)
            if et != topic and (et != "elevator" or self.elev[h]):
                extra_t, extra_s = et, es
                self.n_multi += 1
        closed_a = None
        if close is not None:
            closed_a = max(close, t + R.randint(30, 2880))
            if closed_a >= self.END:
                closed_a = None
        if backdated:
            self.n_backdated += 1
        idx = len(self.appeals)
        self.appeals.append([idx, eid, pid, self.hid[h], apt, self.entrance_of(h, apt), topic, sub, extra_t,
                             extra_s, t, ev_day, channel, kind, dup_of, closed_a, is_return, n_prior, scope,
                             ctx, backdated, clean, text_group])
        if allow_dup and not clean and kind == "problem" and R.chance(0.06):
            used = [channel]
            for _ in range(1 if R.chance(0.8) else 2):
                ch2 = R.weighted(CHANNELS, CH_BASE)
                if ch2 in used:
                    ch2 = next(c for c in CHANNELS if c not in used)
                used.append(ch2)
                t2 = t + R.randint(10, 2 * 1440)
                made = self.appeal(eid, pid, h, apt, topic, sub, t2, ev_day, "duplicate", close,
                                   is_return=is_return, n_prior=n_prior, scope=scope, ctx=ctx, urgent=urgent,
                                   channel=ch2, allow_dup=False, dup_of=idx, extras=False)
                if made is not None:
                    self.n_dup += 1
        return idx

    # ------------------------------------------------------------------ событие
    def event(self, h, topic, sub, t0, source, *, n=1, scope=None, defect_id=None, net_id=None, picker=None,
              urgent=None, allow_formal=True, depth=0, max_depth=2, return_of=None, stop=None, close_h=None,
              spread=None, kind="problem", weights=None, text_group=-1, allow_dup=True, offsets=None,
              n_prior=0, first_delay=None, extras=True):
        if t0 >= self.END or t0 < 0:
            return None
        if stop is not None and t0 >= stop:
            return None
        R = self.R
        t0 = int(t0)
        scope = scope or SCOPE.get(sub, "apartment")
        if urgent is None:
            urgent = sub in URGENT
        day = t0 // 1440
        q = self.quality_at(h, day)
        formal = allow_formal and R.chance(p_formal(q))
        if offsets is not None:
            first = offsets[0]
        elif first_delay is not None:
            first = int(R.uniform(*first_delay))
        elif urgent:
            first = R.randint(10, 720)
        else:
            x = R.u()
            if x < 0.45:
                first = R.randint(20, 1440)
            elif x < 0.75:
                first = R.randint(1440, 3 * 1440)
            elif x < 0.92:
                first = R.randint(4 * 1440, 10 * 1440)
            else:
                first = R.randint(11 * 1440, 40 * 1440)
        t_first = t0 + first
        if t_first >= self.END:
            return None
        if formal:
            close = t_first + int(R.uniform(0.3, 3.0) * 1440)
        elif close_h is not None:
            close = t_first + int(R.uniform(*close_h) * 60)
        elif urgent:
            close = t_first + int(R.uniform(3, 30 + (1 - q) * 60) * 60)
        else:
            close = t_first + int(R.uniform(0.5, 3 + (1 - q) * 18) * 1440)
        if stop is not None:
            close = min(close, max(t_first + 60, stop))
        eid = self.next_eid
        apts = picker(n) if picker else self.default_apts(h, scope, n, sub)
        ev_day = self.date_of(t0)
        made = []
        for i, apt in enumerate(apts):
            if i == 0:
                t = t_first
            elif offsets is not None:
                t = t0 + offsets[i]
            else:
                sp = spread if spread else (2 * 1440 if urgent else max(1440, min(close - t_first, 10 * 1440)))
                t = t_first + R.randint(5, sp)
            pid = self.person(h, apt)
            a = self.appeal(eid, pid, h, apt, topic, sub, t, ev_day, kind, close, is_return=return_of is not None,
                            n_prior=n_prior, scope=scope, ctx=source, urgent=urgent, weights=weights,
                            text_group=text_group, allow_dup=allow_dup, extras=extras)
            if a is not None:
                made.append(apt)
        if not made:
            return None
        self.next_eid += 1
        self.events.append((eid, self.hid[h], topic, sub, t0, source, defect_id, net_id, not formal,
                            close if close < self.END else None, return_of))
        if formal and depth < max_depth:
            t_ret = close + int(R.uniform(5, 15) * 1440)
            prev = list(made)

            def again(k, prev=prev):
                out = [a if R.chance(0.7) else (picker(1)[0] if picker else self.default_apts(h, scope, 1, sub)[0])
                       for a in prev[:k]]
                while len(out) < k:
                    out.append(picker(1)[0] if picker else self.default_apts(h, scope, 1, sub)[0])
                return out

            self.event(h, topic, sub, t_ret, source, n=len(apts), scope=scope, defect_id=defect_id, picker=again,
                       urgent=urgent, depth=depth + 1, max_depth=max_depth, return_of=eid, stop=stop,
                       weights=weights, n_prior=n_prior + 1, first_delay=(20, 1440), extras=extras)
        return eid

    def scenario(self, kind, house=None, node=None, start=None, end=None, **params):
        self.scen.append({
            "scenario_id": f"S{len(self.scen) + 1:03d}", "step": SCENARIO_STEP[kind], "kind": kind,
            "house_id": self.hid[house] if house is not None else None, "node_id": node,
            "start": self.cfg.start + timedelta(days=int(start)) if start is not None else self.dates[0],
            "end": self.cfg.start + timedelta(days=int(min(end, self.D - 1))) if end is not None else self.dates[-1],
            "params": params,
        })

    # ------------------------------------------------------------------ дефекты
    def plan_defects(self):
        R, H, D = self.R, self.H, self.D
        n_def = max(10, round(0.06 * H))
        kinds = list(DEFECT_KINDS)
        while len(kinds) < n_def:
            kinds.append(R.weighted([k for k, _ in DEFECT_EXTRA_W], [w for _, w in DEFECT_EXTRA_W]))
        new_b = set(self.new_buildings)
        age = [self.cfg.start.year - y for y in self.year]
        cand = [h for h in range(H) if h not in new_b and age[h] >= 12]
        weight = {h: (0.4 + age[h] / 40.0) * (1.4 - self.q_of[self.uk[h]]) for h in cand}
        chosen: list[int] = []
        taken: set[int] = set()

        def take(pred=None):
            pool = [h for h in cand if h not in taken and (pred is None or pred(h))]
            if not pool:
                pool = [h for h in cand if h not in taken]
            h = R.weighted(pool, [weight[x] for x in pool])
            taken.add(h)
            return h

        small_done = False
        bad_done = False
        for i, kind in enumerate(kinds):
            pred = None
            if kind == "elevator_wear":
                pred = lambda h: self.elev[h]
            elif kind == "roof_chain" and i == 0:
                pred = lambda h: self.apts[h] >= 60          # «очевидный» дом ступени 1
            elif kind == "structural" and not small_done:
                pred = lambda h: self.apts[h] <= 60          # малый дом для ловушки «большой против малого»
                small_done = True
            elif kind == "sewer_basement" and not bad_done:
                pred = lambda h: self.q_of[self.uk[h]] < 0.4  # дефект у плохой УК — формальные закрытия
                bad_done = True
            chosen.append(take(pred))

        n_rep = max(1, round(H / 300))
        n_chg = max(1, round(H / 400))
        order = list(range(1, len(kinds)))
        R.shuffle(order)
        rep_idx = [i for i in order if self.q_of[self.uk[chosen[i]]] >= 0.4][:n_rep] or order[:n_rep]
        rest = [i for i in order if i not in rep_idx]
        chg_idx = [i for i in rest if self.q_of[self.uk[chosen[i]]] >= 0.5][:n_chg] or rest[:n_chg]
        slow_guaranteed = False

        for i, (kind, h) in enumerate(zip(kinds, chosen)):
            did = i + 1
            loud = R.chance(0.22)
            onset = R.randint(-60, int(0.72 * D))
            fixed = None
            if i == 0:                                   # ступень 1: чистый очевидный дом
                loud, onset = True, R.randint(15, 40)
                self.clean.add(h)
            elif i in rep_idx:
                onset = R.randint(0, int(0.25 * D))
                fixed = onset + int(R.uniform(0.30, 0.45) * D)
            elif kind in ("roof_chain", "sewer_basement") and not slow_guaranteed:
                onset = R.randint(0, max(1, int(0.08 * D)))
                slow_guaranteed = True
            if i in chg_idx:
                change_day = int(R.uniform(0.40, 0.60) * D)
                self.uk_change[h] = (R.choice(self.bad_uks), change_day)
            stages = []
            for topic, subs, (lo, hi), mode in DEFECT_KINDS[kind]:
                stages.append((topic, subs, R.randint(lo, hi), mode))
            level = DEFECT_LEVEL[kind]
            if kind in ("structural", "wiring") and R.chance(0.4):
                level = "entrance"
            ne = self.entr[h]
            if level == "entrance" or ne == 1:
                entrances = [R.randint(1, ne)]
            else:
                entrances = R.sample(range(1, ne + 1), max(2, (ne + 1) // 2))
            self.defects.append({
                "defect_id": did, "h": h, "kind": kind, "level": level, "onset": onset, "fixed": fixed,
                "stages": stages, "loud": loud, "entrances": entrances, "pos": R.randint(1, 4),
                "clean": i == 0, "n_events": 0, "n_appeals": 0, "last_stage": 0,
            })

    def run_defects(self):
        R, D = self.R, self.D
        for d in self.defects:
            h, did = d["h"], d["defect_id"]
            stop = d["fixed"] * 1440 if d["fixed"] is not None else None
            clean = d["clean"]
            if clean:
                interval = R.uniform(5, 9)
            elif d["loud"]:
                interval = R.uniform(9, 16)
            else:
                interval = R.uniform(10, 25)
            accel = R.uniform(0.975, 1.0)
            floor_iv = 4.0 if clean else (6.0 if d["loud"] else 7.0)
            t = d["onset"] + R.uniform(2, 10)
            before = len(self.appeals)
            while t < D:
                if stop is not None and t * 1440 >= stop:
                    break
                age_d = t - d["onset"]
                active = [s for s in d["stages"] if s[2] <= age_d]
                if len(active) > 1 and not R.chance(0.55):
                    stage = R.choice(active[:-1])
                else:
                    stage = active[-1]
                topic, subs, _from, mode = stage
                day = int(t)
                ok = day >= 0
                if ok and topic == "heating":
                    if not self.heat[day]:
                        nxt = next((x for x in range(day, D) if self.heat[x]), None)
                        if nxt is None:
                            break
                        t = nxt + R.uniform(0, 5)
                        continue
                if ok and topic == "roof" and subs[0] == "roof_leak":
                    day = self.next_wet[day]
                    if day >= D:
                        break
                if ok:
                    sub = R.choice(subs)
                    if sub == "seams" and not ("1-46" in self.series[h] or "111" in self.series[h]
                                               or "121" in self.series[h] or "панель" in self.series[h]):
                        sub = "crack"
                    if clean:
                        n = R.randint(3, 6)
                    elif d["loud"]:
                        n = R.randint(2, 3)
                    else:
                        n = 1 if R.chance(0.7) else 2
                    ents, pos = d["entrances"], d["pos"]

                    def picker(k, mode=mode, ents=ents, pos=pos):
                        if mode == "riser":
                            return self.distinct(k, lambda: self.apt_at(
                                h, "any", ents[0], pos if R.chance(0.8) else (pos % 4) + 1))
                        return self.distinct(k, lambda: self.apt_at(h, mode, R.choice(ents)))

                    eid = self.event(h, topic, sub, day * 1440 + self.tod(), "defect", n=n,
                                     scope="entrance" if d["level"] == "entrance" else "house",
                                     defect_id=did, picker=picker, max_depth=2, stop=stop,
                                     first_delay=(20, 2 * 1440), spread=3 * 1440)
                    if eid is not None:
                        d["n_events"] += 1
                        d["last_stage"] = max(d["last_stage"], d["stages"].index(stage))
                interval = max(floor_iv, interval * accel)
                t = max(t, day) + interval * R.uniform(0.7, 1.3)
            d["n_appeals"] = len(self.appeals) - before
            if d["fixed"] is not None and d["fixed"] + 3 < D:        # благодарность после ремонта
                for _ in range(R.randint(1, 2)):
                    apt = self.apt_at(h, "any", R.choice(d["entrances"]))
                    t_th = (d["fixed"] + R.randint(1, 10)) * 1440 + self.tod()
                    self.appeal(None, self.person(h, apt), h, apt, "other", "thanks", t_th, self.date_of(t_th),
                                "thanks", t_th + 1440, weights=(0.45, 0.05, 0.2, 0.3, 0.0), allow_dup=False)

    def defect_scenarios(self):
        D = self.D
        defect_houses = {d["h"] for d in self.defects}
        for d in self.defects:
            h = d["h"]
            end = d["fixed"] if d["fixed"] is not None else D - 1
            base = dict(house=h, start=max(0, d["onset"]), end=end)
            if d["clean"]:
                self.scenario("clean_obvious", defect_id=d["defect_id"], defect_kind=d["kind"],
                              n_appeals=d["n_appeals"], **base)
            elif not d["loud"] and d["n_events"] >= 2:
                self.scenario("quiet_chronic", defect_id=d["defect_id"], defect_kind=d["kind"],
                              n_events=d["n_events"], n_appeals=d["n_appeals"], **base)
            if len(d["stages"]) >= 3 and d["last_stage"] >= 2:
                self.scenario("slow_chain", defect_id=d["defect_id"], defect_kind=d["kind"],
                              stages=[[s[0], s[2]] for s in d["stages"]], **base)
            if d["fixed"] is not None:
                self.scenario("repaired", house=h, start=max(0, d["onset"]), end=d["fixed"],
                              defect_id=d["defect_id"], fixed_at=str(self.cfg.start + timedelta(days=d["fixed"])))
            if h in self.uk_change:
                old, day = self.uk_change[h]
                self.scenario("uk_change", house=h, start=day, end=D - 1, defect_id=d["defect_id"],
                              old_uk_id=old, new_uk_id=self.uk[h],
                              change_date=str(self.cfg.start + timedelta(days=day)))
        # большой здоровый дом против малого дефектного
        small = [d for d in self.defects if not d["clean"] and d["n_events"] >= 2]
        small.sort(key=lambda d: (self.apts[d["h"]], d["defect_id"]))
        big = sorted((h for h in range(self.H) if h not in defect_houses and h not in self.reserved
                      and h not in self.new_buildings), key=lambda h: (-self.apts[h], h))
        for d, b in zip(small[:max(1, self.H // 400)], big):
            self.scenario("big_vs_small", house=d["h"], start=max(0, d["onset"]), end=D - 1,
                          defect_id=d["defect_id"], small_apartments=self.apts[d["h"]],
                          big_house_id=self.hid[b], big_apartments=self.apts[b])
        # формальные закрытия и возвраты
        hidx = {hid: i for i, hid in enumerate(self.hid)}
        returns: dict[int, int] = {}
        for ev in self.events:
            if ev[10] is not None and ev[5] == "defect":
                returns[ev[1]] = returns.get(ev[1], 0) + 1
        if not returns:
            for ev in self.events:
                if ev[10] is not None:
                    returns[ev[1]] = returns.get(ev[1], 0) + 1
        top = sorted(returns.items(), key=lambda kv: (-kv[1], kv[0]))[:max(1, min(10, self.H // 100))]
        for house_id, cnt in top:
            self.scenario("formal_closure_return", house=hidx[house_id], n_returns=cnt)

    # ------------------------------------------------------------ иные сценарии
    def healthy(self, pred=None) -> int:
        defect_houses = {d["h"] for d in self.defects}
        pool = [h for h in range(self.H) if h not in defect_houses and h not in self.reserved
                and h not in self.new_buildings and (pred is None or pred(h))]
        if not pool:
            pool = [h for h in range(self.H) if h not in defect_houses and h not in self.reserved]
        h = self.R.choice(pool)
        self.reserved.add(h)
        return h

    def run_outages(self):
        R, D = self.R, self.D
        for _ in range(max(2, self.H // 40)):
            h = self.healthy(lambda x: self.apts[x] >= 80)
            day = R.randint(5, D - 4)
            options = [("electric", "outage"), ("cold_water", "no_cold_water"), ("hot_water", "no_hot_water")]
            if self.heat[day]:
                options.append(("heating", "no_heat"))
            topic, sub = R.choice(options)
            n = min(R.randint(20, 60), max(20, int(self.apts[h] * 0.5)))
            t0 = day * 1440 + self.tod()
            length = R.randint(1, 2)
            offsets = sorted(min(int(R.expo(300)) + 5, length * 1440 - 1) for _ in range(n))
            before = len(self.appeals)
            self.event(h, topic, sub, t0, "outage", n=n, scope="house", urgent=True, allow_formal=False,
                       picker=lambda k: self.distinct(k, lambda: self.apt_at(h, "any")),
                       close_h=(length * 24, length * 24 + 16), offsets=offsets, extras=False)
            self.scenario("mass_outage", house=h, start=day, end=day + length, topic=topic,
                          n_appeals=len(self.appeals) - before)

    def run_networks(self):
        R, D, H = self.R, self.D, self.H
        nodes: dict[str, list[int]] = {}
        sections: dict[str, list[int]] = {}
        for h in range(H):
            nodes.setdefault(self.node[h], []).append(h)
            sections.setdefault(self.section[h], []).append(h)
        node_ids, section_ids = list(nodes), list(sections)
        heat_days = [d for d in range(D - 2) if self.heat[d]
                     and not any(s <= d < s + 12 for s in self.season_starts)]
        plan: list[tuple[int, str, str]] = []
        if heat_days:
            n_heat = max(2, round(R.randint(10, 15) * (H / 1500) * len(heat_days) / 215))
            w = [1.0 + max(0.0, -float(self.temp[d])) / 8.0 for d in heat_days]
            for _ in range(n_heat):
                plan.append((R.weighted(heat_days, w), "heat", R.choice(node_ids)))
        for _ in range(max(1, round(6 * (H / 1500) * D / 540))):
            plan.append((R.randint(3, D - 3), "water", R.choice(section_ids)))
        plan.sort()
        for k, (day, kind, node_id) in enumerate(plan):
            net_id = f"NET-{k + 1:03d}"
            if kind == "heat":
                topic, sub = R.weighted([("heating", "no_heat"), ("hot_water", "no_hot_water")], [0.65, 0.35])
                houses = nodes[node_id]
            else:
                topic, sub = R.weighted([("cold_water", "no_cold_water"), ("cold_water", "dirty_water")], [0.7, 0.3])
                houses = sections[node_id]
            t0 = day * 1440 + self.tod()
            total = 0
            for h in houses:
                n = min(R.randint(3, 15), max(3, self.apts[h] // 8))
                offsets = sorted(R.randint(10, 36 * 60) for _ in range(n))
                before = len(self.appeals)
                self.event(h, topic, sub, t0 + R.randint(0, 180), "network", n=n, scope="house", net_id=net_id,
                           urgent=True, allow_formal=False, close_h=(38, 60), offsets=offsets, extras=False,
                           picker=lambda k, h=h: self.distinct(k, lambda: self.apt_at(h, "any")))
                total += len(self.appeals) - before
            self.scenario("network_failure", node=node_id, start=day, end=day + 2, net_id=net_id, net_kind=kind,
                          topic=topic, house_ids=[self.hid[h] for h in houses], n_appeals=total)

    def run_seasonal(self):
        R = self.R
        for s in self.season_starts:
            if s >= self.D - 1:
                continue
            count = 0
            for h in range(self.H):
                age = self.cfg.start.year - self.year[h]
                if not R.chance(0.24 + (0.14 if age > 40 else 0.0)):
                    continue
                sub = R.weighted(["no_heat", "cold_radiators", "riser"], [0.5, 0.35, 0.15])
                n = R.weighted([1, 2, 3, 4], [0.4, 0.3, 0.2, 0.1])
                t0 = s * 1440 + R.randint(0, 10 * 1440 - 1)
                eid = self.event(h, "heating", sub, t0, "background", n=n, scope="house", allow_formal=False,
                                 urgent=True, close_h=(24, 120),
                                 picker=lambda k, h=h: self.distinct(k, lambda: self.apt_at(h, "any")))
                count += eid is not None
            self.scenario("seasonal_heating_start", start=s, end=s + 10, n_houses=count)

    def run_serial(self):
        R, D = self.R, self.D
        for _ in range(max(1, self.H // 120)):
            h = self.healthy()
            apt = self.apt_at(h, "any")
            pid = self.person(h, apt)
            p = list(self.people[pid - 1])
            p[7] = R.choice(("emotional", "verbose", "official"))
            self.people[pid - 1] = tuple(p)
            subs = R.sample(SERIAL_SUBS, R.randint(2, 3))
            target = R.randint(27, 50)
            span = min(D - 30, R.randint(120, 300))
            start = R.randint(5, D - span - 10)
            times = sorted(start * 1440 + R.randint(0, span * 1440) for _ in range(target))
            count = 0
            for k, t0 in enumerate(times):
                if count >= target:
                    break
                topic, sub = R.choice(subs)
                before = len(self.appeals)
                eid = self.next_eid
                ch = self.pick_channel(pid, False)
                close = t0 + R.randint(1, 5) * 1440
                a = self.appeal(eid, pid, h, apt, topic, sub, t0, self.date_of(t0), "problem",
                                close, n_prior=min(k, 5), ctx="serial", channel=ch,
                                allow_dup=False, extras=False)
                if a is None:
                    continue
                self.next_eid += 1
                self.events.append((eid, self.hid[h], topic, sub, t0, "serial", None, None, True,
                                    close if close < self.END else None, None))
                if R.chance(0.25) and count + 1 < target:
                    ch2 = next(c for c in CHANNELS if c != ch and c != "uk_journal")
                    if self.appeal(eid, pid, h, apt, topic, sub, t0 + R.randint(20, 1440), self.date_of(t0),
                                   "duplicate", close, n_prior=min(k, 5), ctx="serial", channel=ch2,
                                   allow_dup=False, dup_of=a, extras=False) is not None:
                        self.n_dup += 1
                count += len(self.appeals) - before
            self.scenario("serial_complainer", house=h, start=start, end=start + span, person_id=pid,
                          apartment=apt, n_appeals=count)

    def run_conflicts(self):
        R, D = self.R, self.D
        for _ in range(max(1, self.H // 200)):
            h = self.healthy(lambda x: self.floors[x] >= 3)
            a1 = self.apt_at(h, "any")
            a2 = a1 + 4 if a1 + 4 <= self.apts[h] else a1 - 4
            pids = (self.person(h, a1), self.person(h, a2))
            n = R.randint(15, 30)
            start = R.randint(3, max(4, D // 3))
            span = min(D - start - 3, R.randint(90, 240))
            made = 0
            for _ in range(n):
                t = (start + R.randint(0, span)) * 1440 + self.tod()
                who = 0 if R.chance(0.7) else 1
                sub = "noise" if R.chance(0.6) else "conflict"
                if self.appeal(None, pids[who], h, (a1, a2)[who], "neighbors", sub, t, self.date_of(t),
                               "neighbors", t + R.randint(1, 10) * 1440, allow_dup=False) is not None:
                    made += 1
            self.scenario("non_housing", house=h, start=start, end=start + span, n_appeals=made,
                          apartments=[a1, a2])

    def run_collective(self):
        R, D = self.R, self.D
        for g in range(max(1, self.H // 35)):
            h = self.healthy(lambda x: self.apts[x] >= 40)
            self.reserved.discard(h)
            topic, sub = R.choice(COLLECTIVE_SUBS)
            day = R.randint(3, D - 6)
            n = R.randint(5, 15)
            offsets = sorted(R.randint(30, 3 * 1440) for _ in range(n))
            before = len(self.appeals)
            eid = self.event(h, topic, sub, day * 1440 + self.tod(), "background", n=n, scope="house",
                             kind="collective", allow_formal=False, urgent=False, close_h=(5 * 24, 25 * 24),
                             weights=(0.65, 0.0, 0.35, 0.0, 0.0), text_group=g, allow_dup=False, offsets=offsets,
                             picker=lambda k, h=h: self.distinct(k, lambda: self.apt_at(h, "any")))
            if eid is not None:
                self.scenario("collective_letter", house=h, start=day, end=day + 3, event_id=eid,
                              n_appeals=len(self.appeals) - before)

    def run_new_topic(self):
        R, D = self.R, self.D
        start = round(NEW_TOPIC_START_SHARE * D)
        names = list(dict.fromkeys(self.district))
        chosen = R.sample(names, 2)
        houses = [h for h in range(self.H) if self.district[h] in chosen]
        remaining = D - start
        total = 0
        used = 0
        for h in houses:
            if not R.chance(0.45):
                continue
            used += 1
            for _ in range(1 + R.poisson(4.5 * remaining / 205)):
                t0 = (start + min(R.expo(45), remaining * R.u())) * 1440 + self.tod()
                n = R.weighted([1, 2, 3, 4], [0.45, 0.30, 0.15, 0.10])
                before = len(self.appeals)
                self.event(h, NEW_TOPIC, NEW_SUBTOPIC, max(t0, start * 1440 + 1), "new_topic", n=n,
                           scope="entrance", allow_formal=False, urgent=False, first_delay=(20, 2 * 1440),
                           close_h=(24, 15 * 24), spread=4 * 1440, extras=False)
                total += len(self.appeals) - before
        self.scenario("new_topic", start=start, end=D - 1, topic=NEW_TOPIC, districts=chosen, n_houses=used,
                      n_appeals=total)
        self.new_topic_start = start
        self.new_topic_districts = chosen

    def run_warranty(self):
        R, D = self.R, self.D
        for h in self.new_buildings:
            before = len(self.appeals)
            for _ in range(4 + R.poisson(12 * D / 540)):
                topic, sub = R.choice(WARRANTY_SUBS)
                if topic == "elevator" and not self.elev[h]:
                    continue
                day = min(D - 1, int(D * R.u() ** 1.3))
                if topic == "heating" and not self.heat[day]:
                    topic, sub = "facade", "crack"
                t0 = day * 1440 + self.tod()
                scope = SCOPE.get(sub, "apartment")
                n = R.weighted(*N_APPEALS[scope])
                self.event(h, topic, sub, t0, "warranty", n=n, scope=scope)
            self.scenario("new_building_warranty", house=h, year=self.year[h],
                          n_appeals=len(self.appeals) - before)

    # ---------------------------------------------------------------------- фон
    def season_weights(self) -> dict[str, np.ndarray]:
        D = self.D
        month = np.array(self.month)
        temp = self.temp
        one = np.ones(D)
        winter = np.isin(month, (11, 12, 1, 2, 3))
        summer = np.isin(month, (6, 7, 8))
        roll = np.convolve(self.precip, np.ones(3), mode="full")[:D] / 6.0
        thaw = (winter | (month == 4)) & (temp > -2) & (temp < 4)
        return {
            "heating": np.where(self.heat, 1.0 + np.clip(-temp, 0, 30) / 15.0, 0.03),
            "hot_water": np.where(summer, 1.3, 1.0),
            "cold_water": one,
            "sewer": one,
            "roof": 0.3 + np.clip(roll, 0, 2.5) + np.where(thaw, 1.2, 0.0),
            "elevator": one,
            "electric": np.where(winter, 1.15, 1.0),
            "gas": one,
            "entrance": one,
            "yard": np.where(winter, 1.4, 1.0),
            "facade": np.where(winter, 1.3, 0.9),
            "pests": np.where(summer, 1.4, 0.9),
        }

    def bg_subtopic(self, topic: str, day: int, h: int) -> str:
        R = self.R
        m = self.month[day]
        winter = m in (11, 12, 1, 2, 3)
        if topic == "heating":
            if not self.heat[day]:
                return "leak_radiator"
            warm = self.temp[day] > 2
            return R.weighted(["no_heat", "cold_radiators", "riser", "leak_radiator", "overheating"],
                              [0.18, 0.42 if not warm else 0.2, 0.15, 0.15, 0.25 if warm else 0.06])
        if topic == "roof":
            icy = winter and self.temp[day] > -10
            return R.weighted(["roof_leak", "icicles", "attic", "gutter"],
                              [0.5 if self.wet[day] else 0.15, 0.4 if icy else 0.0, 0.12, 0.13])
        if topic == "yard":
            chute = self.floors[h] >= 9 and self.year[h] < 2000
            return R.weighted(["garbage", "snow", "playground", "chute"],
                              [0.45, 0.40 if winter else 0.0, 0.05 if winter else 0.15, 0.14 if chute else 0.0])
        if topic == "facade":
            panel = self.series[h] in ("1-464", "111-90", "121", "1-468", "панель-97", "панель-новая")
            return R.weighted(["mold", "seams", "crack", "plaster_fall", "balcony"],
                              [0.40 if winter else 0.25, 0.28 if panel else 0.0, 0.2, 0.12, 0.13])
        subs = BG_SUB[topic]
        return R.weighted([s for s, _ in subs], [w for _, w in subs])

    def run_background(self):
        R, H, D = self.R, self.H, self.D
        g = R.g
        apts = np.array(self.apts, dtype=float)
        age = self.cfg.start.year - np.array(self.year, dtype=float)
        q = np.array([self.q_of[u] for u in self.uk])
        base = (apts / 100.0) ** 0.85 * np.clip(0.6 + 0.012 * age, 0.6, 1.6) * (1.35 - 0.6 * q)
        factor = {
            "elevator": np.array(self.elev, dtype=float),
            "gas": np.array(self.gas, dtype=float),
            "roof": np.array([1.4 if r == "скатная" else 1.0 for r in self.roof]) * (apts / 100.0) ** -0.35,
            "yard": (apts / 100.0) ** -0.35,
        }
        season = self.season_weights()
        evs: list[tuple[int, int, str]] = []
        for topic, rate in BG_RATE.items():
            s = season[topic]
            lam = rate * base * factor.get(topic, 1.0) * s.sum()
            cnt = g.poisson(lam)
            tot = int(cnt.sum())
            if not tot:
                continue
            hs = np.repeat(np.arange(H), cnt)
            ds = g.choice(D, size=tot, p=s / s.sum())
            evs.extend(zip(ds.tolist(), hs.tolist(), [topic] * tot))
        evs.sort()
        for day, h, topic in evs:
            sub = self.bg_subtopic(topic, day, h)
            scope = SCOPE.get(sub, "apartment")
            n = R.weighted(*N_APPEALS[scope])
            self.event(h, topic, sub, day * 1440 + self.tod(), "background", n=n, scope=scope)

        # обращения не по части инспекции
        dom = np.array([d.day for d in self.dates])
        bill_season = np.where(dom <= 12, 1.8, 0.5)
        rows: list[tuple[int, int, str, str, str]] = []
        people_factor = (apts / 100.0) ** 0.9
        for (topic, sub, kind), rate in NONPROBLEM_RATE.items():
            s = bill_season if sub == "bill" else np.ones(D)
            cnt = g.poisson(rate * people_factor * s.sum())
            tot = int(cnt.sum())
            if not tot:
                continue
            hs = np.repeat(np.arange(H), cnt)
            ds = g.choice(D, size=tot, p=s / s.sum())
            rows.extend(zip(ds.tolist(), hs.tolist(), [topic] * tot, [sub] * tot, [kind] * tot))
        rows.sort()
        w_thanks = (0.45, 0.05, 0.20, 0.30, 0.0)
        w_question = (0.45, 0.20, 0.17, 0.10, 0.08)
        for day, h, topic, sub, kind in rows:
            apt = self.apt_at(h, "any")
            pid = self.person(h, apt)
            t = day * 1440 + self.tod()
            weights = w_thanks if kind == "thanks" else (w_question if kind == "question" else None)
            self.appeal(None, pid, h, apt, topic, sub, t, self.date_of(t), kind, t + R.randint(1, 12) * 1440,
                        weights=weights, allow_dup=(kind == "neighbors" and R.chance(0.5)))

    # -------------------------------------------------------------------- итог
    def finish(self) -> World:
        cfg = self.cfg
        t0 = datetime(cfg.start.year, cfg.start.month, cfg.start.day)
        self.appeals.sort(key=lambda a: (a[10], a[0]))
        new_id = {a[0]: i + 1 for i, a in enumerate(self.appeals)}

        def ts(minute):
            return t0 + timedelta(minutes=int(minute)) if minute is not None else None

        rows = []
        for a in self.appeals:
            rows.append((new_id[a[0]], a[1], a[2], a[3], a[4], a[5], a[6], a[7], a[8], a[9], ts(a[10]), a[11],
                         a[12], a[13], new_id[a[14]] if a[14] is not None else None, ts(a[15]), a[16], a[17],
                         a[18], a[19], a[20], a[21], a[22]))
        raw = pd.DataFrame(rows, columns=[
            "raw_id", "event_id", "person_id", "house_id", "apartment", "entrance", "topic", "subtopic",
            "extra_topic", "extra_subtopic", "registered_at", "event_date", "channel", "kind", "duplicate_of",
            "closed_at", "is_return", "n_prior", "scope", "ctx", "backdated", "clean", "text_group"])
        raw["event_id"] = raw["event_id"].astype("Int64")
        raw["duplicate_of"] = raw["duplicate_of"].astype("Int64")
        raw["registered_at"] = pd.to_datetime(raw["registered_at"])
        raw["closed_at"] = pd.to_datetime(raw["closed_at"])

        events = pd.DataFrame(
            [(e[0], e[1], e[2], e[3], ts(e[4]), e[5], e[6], e[7], e[8], ts(e[9]), e[10]) for e in self.events],
            columns=["event_id", "house_id", "topic", "subtopic", "start", "source", "defect_id", "net_id",
                     "fixed_properly", "closed_at", "return_of"])
        events["defect_id"] = events["defect_id"].astype("Int64")
        events["return_of"] = events["return_of"].astype("Int64")
        events["start"] = pd.to_datetime(events["start"])
        events["closed_at"] = pd.to_datetime(events["closed_at"])

        defects = pd.DataFrame(
            [(d["defect_id"], self.hid[d["h"]], d["kind"], d["level"], cfg.start + timedelta(days=d["onset"]),
              cfg.start + timedelta(days=d["fixed"]) if d["fixed"] is not None else None,
              [(s[0], s[2]) for s in d["stages"]], d["loud"], list(d["entrances"])) for d in self.defects],
            columns=["defect_id", "house_id", "kind", "level", "onset", "fixed_at", "stages", "loud", "entrances"])

        people = pd.DataFrame(self.people, columns=["person_id", "house_id", "apartment", "fio", "phone", "email",
                                                    "handle", "style", "verbosity", "channel"])
        scenarios = pd.DataFrame(self.scen, columns=["scenario_id", "step", "kind", "house_id", "node_id", "start",
                                                     "end", "params"])
        scenarios["house_id"] = scenarios["house_id"].astype("Int64")

        hist = []
        for h in range(self.H):
            if h in self.uk_change:
                old, day = self.uk_change[h]
                hist.append((self.hid[h], old, cfg.start))
                hist.append((self.hid[h], self.uk[h], cfg.start + timedelta(days=day)))
            else:
                hist.append((self.hid[h], self.uk[h], cfg.start))
        uk_history = pd.DataFrame(hist, columns=["house_id", "uk_id", "from_date"])

        meta = {
            "heldout_from": t0 + timedelta(minutes=int(self.END * HELDOUT_SHARE)),
            "new_topic_start": cfg.start + timedelta(days=self.new_topic_start),
            "new_topic_districts": self.new_topic_districts,
            "clean_houses": sorted(self.hid[h] for h in self.clean),
            "bad_uks": list(self.bad_uks),
        }
        return World(defects=defects, events=events, raw_appeals=raw, people=people, scenarios=scenarios,
                     uk_history=uk_history, meta=meta)

    def global_scenarios(self):
        alias = self.city.street_aliases.iloc[0]
        self.scenario("typos_and_address_variants", note="опечатки, капс, сокращения, варианты записи адреса")
        self.scenario("cross_channel_duplicate", n_duplicates=self.n_dup)
        self.scenario("multi_topic", n_appeals=self.n_multi)
        self.scenario("address_without_house", share=0.03)
        self.scenario("renamed_street", street=str(alias["street"]), old_name=str(alias["old_name"]), share=0.30)
        self.scenario("backdated", n_appeals=self.n_backdated)
        for uk in self.bad_uks:
            n = sum(1 for u in self.uk if u == uk)
            self.scenario("bad_uk", uk_id=uk, n_houses=n)
            self.scenario("uk_downgrades_category", uk_id=uk, share=0.6)

    def run(self) -> World:
        self.plan_defects()
        self.run_defects()
        self.run_outages()
        self.run_networks()
        self.run_seasonal()
        self.run_serial()
        self.run_conflicts()
        self.run_collective()
        self.run_new_topic()
        self.run_warranty()
        self.run_background()
        self.defect_scenarios()
        self.global_scenarios()
        return self.finish()


def simulate(city: City, cfg: SimConfig) -> World:
    return _Sim(city, cfg).run()
