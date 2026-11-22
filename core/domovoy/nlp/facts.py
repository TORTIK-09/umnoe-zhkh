"""Факты из текста обращения: срок, место, повторность, опасность, эскалация."""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict

from .normalize import clean


@dataclass(frozen=True)
class Facts:
    duration_days: int | None = None
    place: str | None = None
    entrance: int | None = None
    repeat: bool = False
    danger: bool = False
    vulnerable: bool = False
    escalation: bool = False
    blames_uk: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


_ORD = {
    "втор": 2, "трет": 3, "четверт": 4, "четверт": 4, "пят": 5, "шест": 6, "седьм": 7,
    "восьм": 8, "девят": 9, "десят": 10,
}
_CARD = {
    "два": 2, "две": 2, "двое": 2, "три": 3, "трое": 3, "четыре": 4, "четверо": 4,
    "пять": 5, "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10,
}
_ORD_RE = "|".join(k + r"\w*" for k in _ORD)
_CARD_RE = "|".join(_CARD)
_UNIT = r"(дн\w*|ден\w*|сут\w*|недел\w*|месяц\w*)"

_DUR_NUM = re.compile(rf"(\d+)\s*(?:-?\s*(?:й|ю|ый|ой|ий|х|го))?\s*{_UNIT}")
_DUR_ORD = re.compile(rf"\b({_ORD_RE})\s+{_UNIT}")
_DUR_CARD = re.compile(rf"\b({_CARD_RE})\s+{_UNIT}")
_DUR_FIXED = [
    (re.compile(r"\bполгода\b|\bпол года\b"), 180),
    (re.compile(r"\b(целый|уже|почти|больше|более)\s+год\w*\b|\bгод\w*\s+(назад|как)\b"), 365),
    (re.compile(r"\b(целый|уже|почти|больше|более)\s+месяц\w*\b|\bмесяц\s+(назад|как)\b"), 30),
    (re.compile(r"\b(целую|уже|почти|больше|более)\s+недел\w*\b|\bнедел\w+\s+(назад|как)\b"), 7),
    (re.compile(r"\bнесколько\s+(дней|суток)\b"), 3),
    (re.compile(r"\bнесколько\s+недель\b"), 21),
    (re.compile(r"\bнесколько\s+месяцев\b"), 90),
    (re.compile(r"\bс\s+(понедельника|вторника|среды|четверга|пятницы|субботы|воскресенья)\b"), 3),
    (re.compile(r"\bс\s+(прошлой|той)\s+недели\b"), 7),
    (re.compile(r"\bс\s+(прошлого|того)\s+месяца\b"), 30),
    (re.compile(r"\bпозавчера\b"), 2),
    (re.compile(r"\b(со\s+)?вчера\w*\b|\bс\s+утра\b|\bс\s+ночи\b|\bсутки\b"), 1),
]

_ENTR = re.compile(r"(?:подъезд\w*|под\.?|парадн\w*)\s*(?:№|n|номер)?\s*(\d{1,2})\b|\b(\d{1,2})\s*(?:-?\s*(?:й|м|ом|ый|ой|ий|го))?\s*(?:подъезд\w*|парадн\w*)")
_ENTR_ORD = re.compile(rf"\b(перв\w*|{_ORD_RE})\s+подъезд\w*")
_FLOOR = re.compile(r"(?:этаж\w*)\s*(\d{1,2})\b|\b(\d{1,2})\s*(?:-?\s*(?:й|м|ом|ый|ой|ий|го))?\s*этаж\w*")
_PLACES = [("подвал", re.compile(r"\bподвал")), ("чердак", re.compile(r"\bчердак")),
           ("крыша", re.compile(r"\bкрыш|\bкровл")), ("двор", re.compile(r"\bдвор|\bплощадк"))]

_REPEAT = re.compile(
    r"уже\s+(обращал|писал|звонил|жаловал|подавал|оставлял|сообщал)|повторн|неоднократно|"
    r"\b(во?|уже)\s+(втор\w+|трет\w+|четверт\w+|пят\w+|десят\w+|сот\w+|котор\w+|очередн\w+)\s+раз|"
    r"сколько\s+можно|\bопять\b|\bснова\b|до\s+сих\s+пор|\bникак\s+не|\bтак\s+и\s+не|"
    r"заявк\w+\s+(закрыл|закрыт)|закрыли\s+заявк|ничего\s+не\s+(сделал|измен|почин)"
)
_DANGER = re.compile(
    r"искр|запах\w*\s+газ|пахнет\s+газ|утечк\w+\s+газ|\bгар[ьи]|\bдым|обруш|обвал|рухн|упад[её]т|упасть\s+на|"
    r"угроз\w+\s+жизн|опасн|аварийн|затоп|залив|ожог|бь[её]т\s+током|пожар|замыкани|возгоран|"
    r"травм|провал|отравл"
)
_VULN = re.compile(
    r"\bреб[её]н|\bдет(и|ей|ям|ьми)\b|малыш|младен|грудн|пожил|пенсионер|инвалид|беременн|ветеран|"
    r"лежач|бабушк|дедушк|старик|престарел|многодетн"
)
_ESCAL = re.compile(
    r"прокуратур|\bв\s+суд\b|\bсуд(ом|а|у)?\b|жилинспекц|жилищн\w+\s+инспекц|\bгжи\b|роспотребнадзор|"
    r"губернатор|\bмэр|президент|\bсми\b|телевиден|журналист|вышестоящ|ростехнадзор|депутат"
)
_UK = re.compile(r"управляющ\w+\s+компан\w+|\bук\b|\bжэк\w*|\bжэу\b|\bдез\b|\bтсж\b|управляшк\w*|\bуправляющ\w+")
_INACT = re.compile(
    r"не\s+реагир|игнорир|бездейств|отпис|ничего\s+не\s+дела|не\s+принима|не\s+отвеча|футбол|обеща|"
    r"не\s+приход|не\s+приш|не\s+приезж|кормят\s+завтрак|разводят\s+рук|плевать|наплевать|трубк\w+\s+не\s+бер|"
    r"не\s+бер\w+\s+трубк|никто\s+не"
)


def _unit_days(unit: str) -> int:
    if unit.startswith("недел"):
        return 7
    if unit.startswith("месяц"):
        return 30
    return 1


def _ord_value(word: str) -> int | None:
    if word.startswith("перв"):
        return 1
    for k, v in _ORD.items():
        if word.startswith(k):
            return v
    return None


def _duration(t: str) -> int | None:
    best: int | None = None

    def take(v: int) -> None:
        nonlocal best
        if 0 < v <= 3650 and (best is None or v > best):
            best = v

    for m in _DUR_NUM.finditer(t):
        take(int(m.group(1)) * _unit_days(m.group(2)))
    for m in _DUR_ORD.finditer(t):
        v = _ord_value(m.group(1))
        if v:
            take(v * _unit_days(m.group(2)))
    for m in _DUR_CARD.finditer(t):
        take(_CARD[m.group(1)] * _unit_days(m.group(2)))
    if best is None:
        for rx, v in _DUR_FIXED:
            if rx.search(t):
                take(v)
                break
    return best


def extract(text: str) -> Facts:
    t = clean(text)
    if not t.strip():
        return Facts()
    entrance = None
    m = _ENTR.search(t)
    if m:
        entrance = int(m.group(1) or m.group(2))
    else:
        m2 = _ENTR_ORD.search(t)
        if m2:
            entrance = _ord_value(m2.group(1))
    if entrance is not None and not (1 <= entrance <= 30):
        entrance = None
    parts: list[str] = []
    if entrance:
        parts.append(f"подъезд {entrance}")
    fm = _FLOOR.search(t)
    if fm:
        parts.append(f"этаж {fm.group(1) or fm.group(2)}")
    for name, rx in _PLACES:
        if rx.search(t):
            parts.append(name)
    return Facts(
        duration_days=_duration(t),
        place=", ".join(parts) if parts else None,
        entrance=entrance,
        repeat=bool(_REPEAT.search(t)),
        danger=bool(_DANGER.search(t)),
        vulnerable=bool(_VULN.search(t)),
        escalation=bool(_ESCAL.search(t)),
        blames_uk=bool(_UK.search(t) and _INACT.search(t)),
    )
