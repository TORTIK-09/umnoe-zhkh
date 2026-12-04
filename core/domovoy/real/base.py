"""Чтение настоящих наборов данных и сведение их к общим таблицам.

Обращения → дома, заявители, группы тем, «голоса»; журнал надзора → протоколы и их дома.
Фамилии из журнала надзора здесь отбрасываются и дальше не попадают никуда.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from ..nlp.normalize import _morph
from ..topics import TOPIC_NAMES

ROOT = Path(__file__).resolve().parents[3]
DATASETS = ROOT / "datasets"
APPEALS_FILE = "hackathon-zhkh-v14/appeals.parquet"
NADZOR_FILE = "Жилищный надзор 2026.xlsx"
GROUPS_FILE = Path(__file__).with_name("groups.json")

VOICE_DAYS = 30            # один заявитель, один дом, одна группа тем за N дней — один голос
SERIAL_PER_YEAR = 20       # столько обращений за любые 365 дней делают заявителя «серийным»
UNKNOWN_UK = "Компания не определена"
_HOUSE = re.compile(r"^(?P<street>.+?),\s*д\.\s*(?P<num>\d[^,]*?)(?:,\s*корп\.\s*(?P<korp>\S+))?$")
_TYPE = re.compile(r"^(ул\.|пр-кт|пер\.|мкр\.|б-р|пл\.|наб\.|проезд|шоссе|аллея|тупик)\s+")


@dataclass
class Real:
    appeals: pd.DataFrame          # r_appeals
    houses: pd.DataFrame           # r_houses + поля для конвейера
    persons: pd.DataFrame          # r_persons
    protocols: pd.DataFrame        # r_protocols
    protocol_houses: pd.DataFrame  # r_protocol_houses
    groups: list[dict]


def _clean(s: pd.Series) -> pd.Series:
    return s.fillna("").astype(str).str.strip()


def short_municipality(agency: str) -> str:
    a = agency.strip()
    if "Калининград" in a:
        return "Калининград"
    return a.replace(" муниципальный округ", " округ").replace(" городской округ", " округ")


def load_groups(path: Path = GROUPS_FILE) -> tuple[list[dict], list[tuple]]:
    g = json.loads(Path(path).read_text(encoding="utf-8"))
    rules = [(re.compile(a), re.compile(b), grp, topic) for a, b, grp, topic in g["rules"]]
    return g["groups"], rules


def group_of(subject: str, subsubject: str, rules: list[tuple]) -> tuple[str, str | None]:
    s, ss = subject.lower().replace("ё", "е"), subsubject.lower().replace("ё", "е")
    for rs, rss, grp, topic in rules:
        if rs.search(s) and rss.search(ss):
            return grp, topic
    return "other", "other"


def _voices(df: pd.DataFrame) -> np.ndarray:
    """Голос: обращения одного заявителя об одном доме и группе тем в пределах VOICE_DAYS от первого."""
    out = np.zeros(len(df), dtype=np.int64)
    last: dict[tuple, tuple] = {}
    nxt = 1
    order = np.argsort(df["date"].to_numpy(), kind="stable")
    cols = (df["person_id"].to_numpy(), df["house_id"].to_numpy(), df["group_code"].to_numpy(),
            df["date"].to_numpy())
    for i in order:
        person, house, grp, day = cols[0][i], cols[1][i], cols[2][i], cols[3][i]
        if pd.isna(house):
            out[i] = nxt
            nxt += 1
            continue
        key = (int(person), int(house), grp)
        hit = last.get(key)
        if hit and (day - hit[0]) <= np.timedelta64(VOICE_DAYS, "D"):
            out[i] = hit[1]
        else:
            out[i] = nxt
            last[key] = (day, nxt)
            nxt += 1
    return out


def _serial(df: pd.DataFrame) -> pd.Series:
    """Заявитель серийный, если в каком-то окне 365 дней у него SERIAL_PER_YEAR обращений и больше."""
    flags = {}
    for person, days in df.groupby("person_id")["date"]:
        d = np.sort(days.to_numpy())
        ok = False
        if len(d) >= SERIAL_PER_YEAR:
            span = d[SERIAL_PER_YEAR - 1:] - d[:len(d) - SERIAL_PER_YEAR + 1]
            ok = bool((span <= np.timedelta64(365, "D")).any())
        flags[person] = int(ok)
    return pd.Series(flags, name="serial")


# Формы собственности — только заглавными и отдельным словом: иначе «МП» находится внутри «коМПания»
UK_DIRECT = re.compile(
    r"(?i:\bуправлени\w*[^.]{0,160}?(?<!не )осуществля\w+)[^.«\"]{0,80}?"
    r"((?<![А-Яа-яЁё])(?:ООО|АО|МУП|МП|ТСЖ|ТСН|ЖСК)(?![А-Яа-яЁё])[^«\"“.]{0,40}[«\"“]([^»\"”]{2,70})[»\"”])")


def norm_org(form_and_name: str) -> str:
    s = re.sub(r"[«»\"“”]", " ", form_and_name.upper().replace("Ё", "Е"))
    return re.sub(r"\s+", " ", s).strip()


@lru_cache(maxsize=16384)
def personal_org_name(name: str) -> bool:
    """Reject person-shaped labels, including an isolated probable surname."""
    label = re.sub(r"^(?:(?:ДЛ|ЮЛ)\s+)?\w+\s+", "", norm_org(name), count=1)
    if full_person(label) or _OFFICIAL.search(name):
        return True
    words = label.split()
    if not 1 <= len(words) <= 2 or not all(re.fullmatch(r"[А-ЯЁ-]+", w) for w in words):
        return False
    tags = [_morph.parse(word)[0] for word in words]
    if len(tags) == 1:
        return tags[0].is_known and "Surn" in tags[0].tag
    return (any(word.is_known and "Surn" in word.tag for word in tags)
            and any(word.is_known and "Name" in word.tag for word in tags))


def house_companies(appeals: pd.DataFrame) -> pd.Series:
    """Компания дома по прямой формуле в ответах («…управление которыми осуществляет ООО «…»»).

    Грубая привязка для показа; полноценный справочник организаций — отдельная часть работы.
    """
    a = appeals[appeals["house_id"].notna()]
    found = a["answer"].str.extract(UK_DIRECT)[0].dropna()
    found = found[~found.str.contains("скрыто", case=False)]
    names = found[~found.map(personal_org_name)].map(norm_org)
    pick = (pd.DataFrame({"house_id": a.loc[names.index, "house_id"].astype(int), "name": names})
            .groupby("house_id")["name"].agg(lambda s: s.value_counts().index[0]))
    return pick


def load_appeals(datasets: Path = DATASETS) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, list[dict]]:
    raw = pd.read_parquet(Path(datasets) / APPEALS_FILE)
    df = pd.DataFrame({
        "appeal_id": np.arange(1, len(raw) + 1),
        "date": pd.to_datetime(raw["appeal_date"], errors="coerce"),
        "oktmo": _clean(raw["municipality"]),
        "agency": _clean(raw["agency"]),
        "subject": _clean(raw["subject"]),
        "subsubject": _clean(raw["subsubject"]),
        "address_raw": _clean(raw["address"]),
        "description": _clean(raw["description"]),
        "answer": _clean(raw["answer"]),
        "_name": _clean(raw["applicant_name"]),
    })
    df["src_row"] = df["appeal_id"]                      # номер строки исходного файла
    df = df[df["date"].notna()].sort_values("date", kind="stable").reset_index(drop=True)
    df["appeal_id"] = np.arange(1, len(df) + 1)          # по времени — так же нумерует конвейер
    # муниципалитет: по ведомству, а где его нет — по коду ОКТМО
    both = df[(df["oktmo"] != "") & (df["agency"] != "")]
    by_code = both.groupby("oktmo")["agency"].agg(lambda s: s.value_counts().index[0])
    agency = df["agency"].where(df["agency"] != "", df["oktmo"].map(by_code).fillna(""))
    df["municipality"] = agency.map(lambda a: short_municipality(a) if a else "Не указан")

    groups, rules = load_groups()
    pairs = {(s, ss): group_of(s, ss, rules) for s, ss in set(zip(df["subject"], df["subsubject"]))}
    df["group_code"] = [pairs[(s, ss)][0] for s, ss in zip(df["subject"], df["subsubject"])]
    df["topic_hint"] = [pairs[(s, ss)][1] for s, ss in zip(df["subject"], df["subsubject"])]

    df["person_id"] = pd.factorize(df["_name"])[0] + 1

    m = df["address_raw"].str.extract(_HOUSE)
    has = m["street"].notna()
    key = (df["municipality"] + "|" + df["address_raw"]).where(has)
    codes, uniq = pd.factorize(key)
    df["house_id"] = pd.array(np.where(codes >= 0, codes + 1, pd.NA), dtype="Int64")

    rows1 = df[has].drop_duplicates("house_id")
    first = rows1.set_index("house_id")
    street_full = m.loc[rows1.index, "street"].to_numpy()
    houses = pd.DataFrame({
        "house_id": first.index.astype(int),
        "district": first["municipality"].to_numpy(),
        "municipality": first["municipality"].to_numpy(),
        "street": [_TYPE.sub("", s) for s in street_full],
        "street_full": street_full,
        "number": m.loc[rows1.index, "num"].str.strip().to_numpy(),
        "korpus": m.loc[rows1.index, "korp"].fillna("").to_numpy(),
    })
    houses["address"] = [f"{a}" if d == "Калининград" else f"{a} ({d})"
                         for a, d in zip(first["address_raw"], first["municipality"])]
    houses["appeals_total"] = houses["house_id"].map(df.groupby("house_id").size()).fillna(0).astype(int)

    df["voice_id"] = _voices(df)
    persons = df.groupby("person_id").size().rename("appeals_total").to_frame()
    persons["serial"] = _serial(df).reindex(persons.index).fillna(0).astype(int)
    persons = persons.reset_index()

    uk = house_companies(df)
    houses["uk_name"] = houses["house_id"].map(uk).fillna(UNKNOWN_UK)
    return df.drop(columns=["_name"]), houses.sort_values("house_id").reset_index(drop=True), persons, groups


# --------------------------------------------------------------------------- журнал надзора
_TOWNS = [
    ("зеленоградск", "Зеленоградский округ"), ("светлогорск", "Светлогорский округ"), ("пионерск", "Пионерский округ"),
    ("гурьев", "Гурьевский округ"), ("балтийск", "Балтийский округ"), ("светлый", "Светловский округ"),
    ("светлом", "Светловский округ"), ("черняховск", "Черняховский округ"), ("советск", "Советский округ"),
    ("гусев", "Гусевский округ"), ("гвардейск", "Гвардейский округ"), ("неман", "Неманский округ"),
    ("янтарн", "Янтарный округ"), ("полесск", "Полесский округ"), ("багратионовск", "Багратионовский округ"),
    ("краснознаменск", "Краснознаменский округ"), ("правдинск", "Правдинский округ"), ("славск", "Славский округ"),
    ("озерск", "Озёрский округ"), ("ладушкин", "Ладушкинский округ"), ("мамоново", "Мамоновский округ"),
    ("нестеров", "Нестеровский округ"), ("калининград", "Калининград"),
]
_ADDR_STOP = {
    "ул", "улица", "пер", "переулок", "пркт", "проспект", "просп", "пр", "кт", "бр", "бульвар", "пл", "площадь",
    "наб", "набережная", "проезд", "шоссе", "аллея", "тупик", "мкр", "дом", "корп", "корпус", "обл", "область",
    "калининградская", "калининград", "калининграде", "пос", "поселок", "город", "района", "район", "гор",
    "кор", "пом", "помещение", "лит", "литер", "стр", "кв",
}
_NUMBER = r"\d+[а-яё]?(?:\s*[-–—/]\s*\d+[а-яё]?)?"
_BLOCK = r"(?:корпус|корп|кор|к)\.?\s*"
_TOK = re.compile(rf"[а-яё]+|{_NUMBER}(?:\s*,?\s*{_BLOCK}\d+[а-яё]?"
                  rf"(?:\s*,\s*(?:{_BLOCK})?\d+[а-яё]?)*)?")
_STREET_TYPE = r"(?:ул(?:ица)?|проспект|просп|пр-кт|пер(?:еулок)?|пл(?:ощадь)?|шоссе|бульвар|наб(?:ережная)?)"
_TOWN = re.compile(r"\b(пионерски(?:й|м)|пионерском|" + "|".join(stem + r"(?:ск)?(?:а|е|у|ом|и)?"
                   + "|" + stem + r"(?:ск)?(?:ий|ой|ого|ом|ый)\s+(?:р-н|район\w*|округ\w*|г\.?\s*о\.?)"
                   for stem, _ in _TOWNS) + r")(?![а-яё])")
_FORMS = r"ООО|АО|ОАО|ПАО|ЗАО|МУП|МП|МКП|МБУ|МКУ|ГП|ГБУ|ТСЖ|ТСН|ЖСК|ЖК|СНО|НКО|ИП|УК|УО|МУК|ЖЭУ|Фонд|Администрация"


def _words(s: str) -> list[str]:
    return [w for w in re.findall(r"[а-яё]+", s.lower().replace("ё", "е")) if len(w) >= 3 and w not in _ADDR_STOP]


def join_house_letters(text: str) -> str:
    """68 «А» и 58 Д — литеры дома. Не присоединяем предлог «в г. …»."""
    text = re.sub(r'(\d)\s*[«"“]([а-яёa-z])[»"”]', r"\1\2", text, flags=re.I)
    return re.sub(r"(\d)\s+([А-ЯЁ])(?=\s*(?:[,;).]|$)|\s+в\s+г)", r"\1\2", text)


def house_numbers(token):
    """Expand explicit blocks while preserving the original building number."""
    parts = re.split(rf"\s*,?\s*{_BLOCK}(?=\d)", token, maxsplit=1)
    number = re.sub(r"\s+", "", parts[0])
    if len(parts) == 1:
        return [number]
    return [f"{number} корп. {block}" for block in re.findall(r"\d+[а-яё]?", parts[1])]


def split_address(cell: str) -> tuple[str | None, list[tuple[list[str], str]]]:
    """Ячейка адреса журнала → (муниципалитет, [(слова улицы, номер дома)])."""
    text = join_house_letters(str(cell)).lower().replace("ё", "е")
    # Литера в кавычках — часть номера. Диапазон и дробь также обозначают полный адрес.
    text = text.translate(str.maketrans({"–": "-", "—": "-", "a": "а", "b": "в", "c": "с"}))
    # Apartment and non-residential unit numbers never identify another building.
    text = re.sub(r"\b(?:кв(?:артира)?|пом(?:ещение)?|офис|комната)\.?\s*№?\s*\d+[а-я]?"
                  r"(?:\s*[-–—,]\s*\d+[а-я]?)*", " ", text)
    towns = set()
    def remove_town(match):
        if (re.search(rf"\b{_STREET_TYPE}\.?\s+$", text[:match.start()]) or
                re.match(rf"\s+{_STREET_TYPE}\b", text[match.end():])):
            return match[0]
        towns.add(next(name for stem, name in _TOWNS if match[0].startswith(stem)))
        return " "
    text = _TOWN.sub(remove_town, text)
    # A named but unrecognized city cannot be inferred from a similarly named street elsewhere.
    if not towns and re.search(r"(?:^|[,;\n])\s*(?:г\.|город)\s*[а-я]{3,}", text):
        return None, []
    town = next(iter(towns)) if len(towns) == 1 else None
    segs: list[tuple[list[str], list[str]]] = []
    words: list[str] = []
    nums: list[str] = []
    for tok in _TOK.findall(text):
        if tok[0].isdigit():
            if words:
                nums.extend(house_numbers(tok))
            continue
        if len(tok) < 3 or tok in _ADDR_STOP:
            continue
        if nums:
            segs.append((words, nums))
            words, nums = [], []
        words.append(tok)
    if words and nums:
        segs.append((words, nums))
    return town, [(w, n) for w, ns in segs for n in ns] if len(towns) <= 1 else []


def article_norm(v) -> str:
    s = str(v).lower().replace(",", ".").replace("ст.", " ст ").replace("ч.", " ч ").strip()
    part = re.search(r"\bч\s*(\d+)", s)
    article_text = s[part.end():].lstrip(". ") if part and part.start() == 0 else s
    nums = re.findall(r"\d+(?:\.\d+)*", article_text)
    if not nums:
        return "иное"
    art = max((n for n in nums if "." in n), key=len, default=nums[-1])
    if len(art) == 4 and art.isdigit():          # «19.5» без точки не восстановить надёжно
        return "иное"
    return f"{art} ч.{part.group(1)}" if part and part.group(1) != art else art


# Initials can have missing dots. Match the first official even when a cell lists several.
_INITIALS = r"[А-ЯЁ]\s*(?:\.\s*|\s+)[А-ЯЁ]\.?(?![а-яёА-ЯЁ])"
# Фамилия может быть набрана и заглавными целиком («ИВАНОВ А.Н.»)
_OFFICIAL = re.compile(rf"(?<![а-яёА-ЯЁ])([А-ЯЁ][а-яёА-ЯЁ]+(?:-[А-ЯЁ]?[а-яёА-ЯЁ]+)*)\s+{_INITIALS}")
_FULL_NAME = re.compile(r"\b(?=([А-ЯЁ-]{2,})\s+([А-ЯЁ-]{2,})\s+"
                        r"(?:[А-ЯЁ-]+(?:вич|ьич|ич|вна|ична|инична)|[А-ЯЁ-]{2,}\s+(?:оглы|кызы))\b)", re.I)
_ONE_INITIAL = re.compile(r"(?<![а-яёА-ЯЁ])[А-ЯЁ][а-яёА-ЯЁ]+\s+[А-ЯЁ]\.\s*$")
_POSITION = re.compile(r"\b(?:ген(?:еральн\w+)?\.?\s*)?(?:директор\w*|дир\.|руководител\w+|председател\w+|управляющ\w+|"
                       r"начальник\w*|инженер\w*|мастер\w*)\s+[А-ЯЁ][а-яёА-ЯЁ-]+\s*$", re.I)


def _surname_like(word: str) -> bool:
    """Похоже ли слово на фамилию: так его разбирает словарь или оно кончается как типичная фамилия."""
    w = word.strip(" ,.;:()")
    if len(w) < 4 or not w[0].isupper() or any(ch.isdigit() for ch in w):
        return False
    if any("Surn" in p.tag for p in _morph.parse(w)[:2]):
        return True
    return bool(re.search(r"(?:ов|ев|ёв|ин|ын|ова|ева|ёва|ина|ына|ский|ская|цкий|цкая|енко|ук|юк|чук|ян|швили|дзе)$", w.lower()))


def full_person(text):
    # A company followed by an official whose surname ends in -вич can look like three names.
    return next((m for m in _FULL_NAME.finditer(text)
                 if any(p.is_known and "Name" in p.tag for p in _morph.parse(m[2]))), None)


def org_without_names(v, known_surnames=frozenset()) -> tuple[str, str]:
    """The journal may put one or more officials before or after the legal entity."""
    s = re.sub(r"\s+", " ", str(v)).strip()
    kind = "ЮЛ"
    marker = re.match(r"^(ДЛ|ЮЛ|ФЛ)\b\.?\s*", s, re.I)
    if marker:
        kind, s = marker[1].upper(), s[marker.end():]
    form = re.search(rf"\b({_FORMS})\b", s, re.I)
    if kind == "ФЛ" or not form:
        return ("ФЛ" if kind != "ЮЛ" or _OFFICIAL.search(s) or full_person(s) else kind), ""
    if form[1].upper() == "ИП":
        return kind, ""
    s = s[form.start():]
    person = _OFFICIAL.search(s) or full_person(s)
    if person:
        s = s[:person.start()]
    # Some cells omit the initials that identify the same official in other records.
    for token in re.finditer(r"[а-яё]+(?:-[а-яё]+)*", s, re.I):
        if token[0].casefold() in known_surnames:
            s = s[:token.start()]
            break
    s = re.sub(r"\s*\((?:ЮЛ|ДЛ)\)\s*$", "", s, flags=re.I)
    # Запасные шаги: фамилия с одним инициалом, после должности или просто последним словом.
    # Лучше потерять слово названия, чем оставить в базе фамилию.
    for rx in (_ONE_INITIAL, _POSITION):
        hit = rx.search(s)
        if hit:
            s = s[:hit.start()]
    words = s.split()
    quoted = bool(re.search(r'[«"“][^»"”]*$', " ".join(words[:-1]))) if words else False
    if len(words) >= 3 and not quoted and _surname_like(words[-1]) and not re.search(r'[»"”]$', words[-1]):
        s = " ".join(words[:-1])
    s = re.sub(r'[«»"“”]', ' ', s)
    return kind, re.sub(r"\s+", " ", s).strip(" ,.();:")


def decision_norm(v) -> tuple[str, float | None]:
    if v is None or (isinstance(v, float) and np.isnan(v)) or str(v).strip() == "":
        return "нет решения", None
    try:
        return "штраф", float(str(v).replace(" ", "").replace(",", "."))
    except ValueError:
        pass
    s = str(v).lower()
    if "предупрежд" in s:
        return "предупреждение", None
    if "прекращ" in s or "малозначит" in s:
        return "прекращено", None
    if "возвра" in s:
        return "возвращено", None
    if "дисквалиф" in s:
        return "дисквалификация", None
    return "иное", None


def load_protocols(houses: pd.DataFrame, datasets: Path = DATASETS) -> tuple[pd.DataFrame, pd.DataFrame]:
    x = pd.read_excel(Path(datasets) / NADZOR_FILE, sheet_name=0, header=None, skiprows=2, usecols=range(22))
    x = x[x[5].notna() & x[6].notna()].reset_index(drop=True)
    known_surnames = {match[1].casefold() for cell in x[7].dropna()
                      for match in _OFFICIAL.finditer(str(cell))}
    rows, links = [], []
    # указатель домов: (муниципалитет, номер) → [(house_id, слова улицы)]
    index: dict[tuple[str, str], list[tuple[int, list[str]]]] = {}
    for h in houses.itertuples(index=False):
        num = str(h.number).lower().replace(" ", "")
        block = str(h.korpus).strip().lower() if pd.notna(h.korpus) else ""
        if block:
            num += f" корп. {block}"
        candidate = (int(h.house_id), _words(h.street_full))
        index.setdefault((h.municipality, num), []).append(candidate)
        index.setdefault((None, num), []).append(candidate)
    for i, r in x.iterrows():
        pid = i + 1
        date = pd.to_datetime(r[5], errors="coerce")
        if pd.isna(date):
            continue
        basis_raw = str(r[3]).lower() if r[3] is not None else ""
        basis = "предписание" if "предпис" in basis_raw else ("обращение" if re.search(r"\d", basis_raw) else "иное")
        kind, org = org_without_names(r[7], known_surnames)
        decision, fine = decision_norm(r[15])
        paid = pd.to_numeric(r[20], errors="coerce")
        rows.append({
            "protocol_id": pid, "date": date.strftime("%Y-%m-%d"), "article": article_norm(r[6]),
            "basis": basis, "subject_kind": kind, "org_raw": org, "decision": decision,
            "fine": fine, "paid": None if pd.isna(paid) else float(paid),
            "appealed": int(isinstance(r[16], str) and r[16].strip() != ""),
        })
        if not isinstance(r[4], str) or not r[4].strip():
            continue
        town, parts = split_address(r[4])
        for words, num in parts:
            cands = index.get((town, num), [])
            best, score = None, 0.0
            for hid, hw in cands:
                if not hw or hw[-1] not in words:
                    continue
                if all(w in words for w in hw):
                    s = 1.0
                elif all(w in hw for w in words):
                    s = 0.7
                else:
                    continue
                if s > score:
                    best, score = hid, s
                elif s == score:
                    best = None              # два равных кандидата — не привязываем
            links.append({"protocol_id": pid, "house_id": best, "confidence": score if best else 0.0,
                          "address_raw": " ".join(words) + ", " + num + (f" ({town})" if town else "")})
    pr = pd.DataFrame(rows)
    ph = pd.DataFrame(links, columns=["protocol_id", "house_id", "confidence", "address_raw"])
    ph["house_id"] = ph["house_id"].astype("Int64")
    return pr, ph.drop_duplicates(["protocol_id", "house_id", "address_raw"]).reset_index(drop=True)


def load(datasets: Path = DATASETS) -> Real:
    appeals, houses, persons, groups = load_appeals(datasets)
    protocols, protocol_houses = load_protocols(houses, datasets)
    return Real(appeals, houses, persons, protocols, protocol_houses, groups)


def category_name(topic_hint: str | None) -> str | None:
    """Подсказка темы для классификатора — тем же названием, каким её даёт портал."""
    return TOPIC_NAMES.get(topic_hint) if topic_hint else None
