"""Разбор ответов ведомств на обращения жителей (спека 2).

Для каждого ответа определяется исход (done, promise, redirect, refusal, formal, empty, explain),
извлекается срок обещания, дата ответа, меры надзора, кто отвечал, организация, цитата-основание.
Словари признаков и шаблоны дат лежат в answers.json, а не в коде.

Пересчёт на готовой базе, без сборки города:
    python -m domovoy.real.answers --data data/real
"""
from __future__ import annotations

import argparse
import calendar
import json
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date as date_cls, datetime, timedelta
from itertools import groupby
from pathlib import Path

import pandas as pd
from sqlalchemy import text

DICT_PATH = Path(__file__).with_name("answers.json")

OUTCOME_ORDER = ["empty", "formal", "done", "promise", "redirect", "refusal", "explain"]
SUBSTANTIVE = ("done", "promise", "redirect", "refusal")      # исходы с признаком в тексте
EMPTY_OR_FORMAL = {"empty", "formal"}
CASE_KINDS = ["broken_promise", "open_promise", "returned", "ping_pong", "ignored"]

ANSWER_DAYS = 30          # срок ответа по закону об обращениях граждан — оценка даты ответа
PROMISE_GRACE = 14        # дней после срока обещания, после которых новая жалоба — «невыполненное»
OPEN_PROMISE_DAYS = 90    # обещание без срока: жалоба позже чем через столько дней после ответа
RETURNED_DAYS = 60        # «вернулись после устранено»: в пределах стольких дней после ответа
IGNORED_DAYS = 90         # «без ответа по существу»: новая жалоба в пределах стольких дней
PING_PONG_DAYS = 180      # две и больше переадресации за столько дней
EVIDENCE_LEN = 200
MAX_DUE_DAYS = 1100       # срок дальше трёх лет от обращения — не срок обещания

OUTCOME_COLS = ["appeal_id", "outcome", "outcomes_all", "due_date", "answer_date", "answer_date_source",
                "measures", "answered_by", "org_raw", "evidence", "confidence"]
CASE_COLS = ["case_id", "kind", "house_id", "group_code", "first_appeal_id", "next_appeal_id",
             "due_date", "days_after", "serial"]

# ---------------------------------------------------------------- обращения с псевдонимом
# В ответах стоят «Уважаемый(ая) Имя Отчество!» с псевдонимом заявителя — в интерфейс и в цитаты
# они не попадают. Встречаются без пробела после скобки и не в начале («Добрый день! Уважаемый …»).
_NAME = r"[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?"
_HELLO = r"(?:[Зз]дравствуйте|[Дд]обрый\s+(?:день|вечер)|[Дд]оброе\s+утро|[Дд]оброго\s+времени\s+суток)"
_DEAR = r"(?i:уважаем[а-яё]{0,3})\s*(?:\(\s*(?i:ая)\s*\))?"
GREETING_RES = [
    # «Уважаемый(ая)Имя Фамилия!», «Уважаемый Имя Отчество, …», «УВАЖАЕМАЯ Имя Отчество⏎»
    re.compile(_DEAR + r"\s*[^!,.\n]{0,90}?(?:[!,.]|(?=\n)|$)"),
    # то же без знака препинания в пределах 90 знаков: до трёх слов с заглавной буквы
    re.compile(_DEAR + rf"[ \t]*(?:{_NAME}[ \t]*){{1,3}}"),
    # «Здравствуйте, Имя Отчество!», «Добрый день!»
    re.compile(rf"{_HELLO}\s*(?:,\s*(?:{_NAME}[ \t]*){{1,3}})?\s*[!.,]?"),
    # «Фамилия Имя Отчество!», «Имя Отчество,» — имя с отчеством в любом месте текста
    re.compile(rf"(?:{_NAME}\s+){{1,2}}[А-ЯЁ][а-яё]+(?:вич|вна|чна|ьич)(?![а-яё])\s*[!,?]?"),
]
# «Имя Отчество, здравствуйте!», «Фамилия Имя Отчество, № [скрыто]» — только в начале текста
GREETING_HEAD = re.compile(rf"\s*(?:{_NAME}\s+){{1,2}}{_NAME}\s*(?:[!,]|(?=\n)|$)\s*(?:№\s*\[скрыто\])?")
# подпись с именем должностного лица в конце ответа
SIGNATURE = re.compile(r"С\s+уважением[\s\S]{0,300}$")
# конец предложения: не режем по «ул.», «д.», «г.»
SENT_END = re.compile(r"(?<=[а-яёА-ЯЁ\d»\")]{4})[.!?]+(?=\s|[А-ЯЁ«]|$)")


def greeting_spans(t: str) -> list[tuple[int, int]]:
    """Участки текста с обращением к заявителю и подписью — их нельзя показывать."""
    spans: list[tuple[int, int]] = []
    m = GREETING_HEAD.match(t)
    if m:
        spans.append(m.span())
    for rx in GREETING_RES:
        spans.extend(m.span() for m in rx.finditer(t))
    m = SIGNATURE.search(t)
    if m:
        spans.append(m.span())
    spans.sort()
    merged: list[tuple[int, int]] = []
    for s, e in spans:
        while e < len(t) and t[e] in " \t!.,":          # хвост «, здравствуйте !»
            e += 1
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def strip_greetings(t: str | None, spans: list[tuple[int, int]] | None = None) -> str:
    """Текст ответа без обращений к заявителю и без подписи — для показа в интерфейсе."""
    t = t or ""
    out, pos = [], 0
    for s, e in (greeting_spans(t) if spans is None else spans):
        out.append(t[pos:s])
        pos = e
    out.append(t[pos:])
    return " ".join(p.strip() for p in out if p.strip())


# ---------------------------------------------------------------- словари
@dataclass
class Outcome:
    code: str
    label: str
    patterns: list[re.Pattern]
    not_before: re.Pattern | None = None
    max_len: int | None = None
    min_len: int | None = None


@dataclass
class AnswerDict:
    outcomes: dict[str, Outcome]
    answer_dates: list[re.Pattern]
    due_dates: list[tuple[str, re.Pattern]]
    months: dict[str, int]
    measures: dict[str, re.Pattern]
    answered_by: list[tuple[str, re.Pattern]]
    org: re.Pattern
    raw: dict = field(default_factory=dict)


def _load_dict(path: Path = DICT_PATH) -> AnswerDict:
    d = json.loads(path.read_text(encoding="utf-8"))
    months = {k.lower(): int(v) for k, v in d["months"].items()}
    month_alt = "|".join(sorted(months, key=len, reverse=True))

    def rx(p: str) -> re.Pattern:
        return re.compile(p.replace("{MONTH}", month_alt), re.I)

    outcomes = {}
    for e in d["outcomes"]:
        words = e.get("not_before") or []
        # слово прямо перед признаком; между ними допускается ещё одно слово («не были выполнены»)
        nb = re.compile(r"(?<![а-яё])(?:" + "|".join(words) + r")\s+(?:[а-яё-]+\s+)?$", re.I) if words else None
        outcomes[e["code"]] = Outcome(e["code"], e.get("label", e["code"]), [rx(p) for p in e.get("patterns", [])],
                                      nb, e.get("max_len"), e.get("min_len"))
    forms = "|".join(sorted(d["org_forms"], key=len, reverse=True))
    return AnswerDict(
        outcomes=outcomes,
        answer_dates=[rx(p) for p in d.get("answer_date_patterns", [])],
        due_dates=[(p["kind"], rx(p["pattern"])) for p in d.get("date_patterns", [])],
        months=months,
        measures={name: rx(p) for name, p in d.get("measures", {}).items()},
        answered_by=[(e["name"], rx(e["pattern"])) for e in d.get("answered_by", [])],
        # форма собственности — заглавными, как в документах; иначе «ао» найдётся внутри слов
        org=re.compile(rf"(?<![А-Яа-яЁёA-Za-z])(?:{forms})\s*[«\"“]\s*[^»\"”«“\n]{{2,70}}?\s*[»\"”]"),
        raw=d,
    )


_DICT: AnswerDict | None = None


def answer_dict() -> AnswerDict:
    """Словари из answers.json (читаются один раз)."""
    global _DICT
    if _DICT is None:
        _DICT = _load_dict()
    return _DICT


def outcome_labels() -> dict[str, str]:
    return {o.code: o.label for o in answer_dict().outcomes.values()}


# ---------------------------------------------------------------- исход и цитата
def _in_spans(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(s <= pos < e for s, e in spans)


def _first_match(t: str, oc: Outcome, spans: list[tuple[int, int]]) -> re.Match | None:
    """Самый ранний признак исхода в тексте; отрицание и будущее время перед признаком его снимают."""
    best = None
    for rx in oc.patterns:
        for m in rx.finditer(t):
            if best is not None and m.start() >= best.start():
                break
            if _in_spans(m.start(), spans):
                continue
            if oc.not_before is not None and oc.not_before.search(t[max(0, m.start() - 40):m.start()]):
                continue
            best = m
            break
    return best


def _fragment(t: str, start: int, end: int, spans: list[tuple[int, int]], limit: int = EVIDENCE_LEN) -> str | None:
    """Кусок текста до `limit` знаков вокруг [start, end): предложение с признаком, без обращений."""
    lo, hi = 0, len(t)
    for s, e in spans:
        if e <= start:
            lo = max(lo, e)
        elif s >= end:
            hi = min(hi, s)
    a = lo
    for m in SENT_END.finditer(t, lo, start):
        a = m.end()
    m = SENT_END.search(t, end, hi)
    b = m.end() if m else hi
    if b - a > limit:
        if end - start >= limit:
            a, b = start, start + limit
        else:
            sentence = a
            a = max(sentence, start - (limit - (end - start)) // 2)
            b = min(b, a + limit)
            a = max(sentence, b - limit)
            # не рвём слова на краях, если признак при этом остаётся внутри
            if a > sentence and not t[a - 1].isspace():
                sp = t.find(" ", a, start)
                a = sp + 1 if sp >= 0 else a
            if b < len(t) and not t[b].isspace() and not t[b - 1].isspace():
                sp = t.rfind(" ", end, b)
                b = sp if sp >= 0 else b
    return t[a:b].strip() or None


def _matches(t: str, ad: AnswerDict, spans: list[tuple[int, int]]) -> dict[str, re.Match]:
    found = {}
    for code in SUBSTANTIVE:
        m = _first_match(t, ad.outcomes[code], spans)
        if m is not None:
            found[code] = m
    return found


def evidence_for(answer: str | None, code: str) -> str | None:
    """Цитата из ответа, по которой найден исход `code` (например, обещание внутри ответа «устранено»)."""
    t = answer or ""
    ad = answer_dict()
    if code not in SUBSTANTIVE or not t.strip():
        return None
    spans = greeting_spans(t)
    m = _first_match(t, ad.outcomes[code], spans)
    return _fragment(t, m.start(), m.end(), spans) if m else None


# ---------------------------------------------------------------- даты
def _to_date(v) -> date_cls | None:
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    try:
        return pd.Timestamp(v).date()
    except (ValueError, TypeError):
        return None


def _month_end(y: int, m: int) -> date_cls:
    return date_cls(y, m, calendar.monthrange(y, m)[1])


def _nearest(make, ref: date_cls) -> date_cls | None:
    """Года в тексте нет: ближайшая такая дата не раньше опорной."""
    for y in (ref.year, ref.year + 1):
        try:
            d = make(y)
        except ValueError:
            continue
        if d >= ref:
            return d
    return None


def parse_answer_date(t: str, appeal_date) -> tuple[str | None, str | None]:
    """Дата ответа: «по состоянию на …» из текста, иначе дата обращения + 30 дней (оценка).

    Сроки обещаний («до 15.06.2026», «во II квартале») датой ответа не считаются.
    """
    base = _to_date(appeal_date)
    if base is None:
        return None, None
    ad = answer_dict()
    best = None
    for rx in ad.answer_dates:
        for m in rx.finditer(t or ""):
            g = m.groupdict()
            try:
                mon = int(g["m"]) if g.get("m") else ad.months[g["mon"].lower()]
                d = date_cls(int(g["y"]), mon, int(g["d"]))
            except (ValueError, KeyError):
                continue
            # дата раньше обращения или через год после него — это не дата ответа
            if base <= d <= base + timedelta(days=365) and (best is None or d > best):
                best = d
    if best is not None:
        return best.isoformat(), "text"
    return (base + timedelta(days=ANSWER_DAYS)).isoformat(), "estimate"


_QUARTER_ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4}
_QUARTER_WORD = {"перв": 1, "втор": 2, "трет": 3, "четв": 4}
_UNIT_DAYS = {"дн": 1, "сут": 1, "календарн": 1, "недел": 7, "месяц": 30}


def parse_due_date(t: str, appeal_date, answer_date=None, answer_date_source: str | None = None) -> str | None:
    """Срок обещания из текста ответа; если срока в тексте нет — None.

    «В течение N дней» отсчитывается от даты ответа. Если года нет («до конца мая»), берётся ближайшая
    такая дата не раньше даты ответа; когда дата ответа — оценка, опорой служит дата обращения:
    оценка — это крайний срок по закону, сам ответ мог прийти раньше.
    """
    base = _to_date(appeal_date)
    if base is None:
        return None
    ad = answer_dict()
    if answer_date is None:
        answer_date, answer_date_source = parse_answer_date(t, appeal_date)
    answered = _to_date(answer_date) or base + timedelta(days=ANSWER_DAYS)
    ref = answered if answer_date_source == "text" else base

    found: list[tuple[int, date_cls]] = []
    for kind, rx in ad.due_dates:
        for m in rx.finditer(t or ""):
            g = m.groupdict()
            year = int(g["y"]) if g.get("y") else None
            if year is not None and year < 100:
                year += 2000
            if year is None and g.get("cur"):
                year = ref.year
            d = None
            try:
                if kind == "exact":
                    d = date_cls(year, int(g["m"]), int(g["d"]))
                elif kind == "day_month":
                    mon, day = ad.months[g["mon"].lower()], int(g["d"])
                    d = date_cls(year, mon, day) if year else _nearest(lambda y: date_cls(y, mon, day), ref)
                elif kind == "month_end":
                    mon = ad.months[g["mon"].lower()]
                    d = _month_end(year, mon) if year else _nearest(lambda y: _month_end(y, mon), ref)
                elif kind == "month_now":
                    d = _month_end(ref.year, ref.month)
                elif kind == "year_end":
                    d = date_cls(year or ref.year, 12, 31)
                elif kind == "quarter":
                    q = (_QUARTER_ROMAN.get((g.get("qr") or "").upper())
                         or (int(g["qa"]) if g.get("qa") else None)
                         or _QUARTER_WORD.get((g.get("qw") or "").lower()[:4]))
                    if q:
                        d = _month_end(year, q * 3) if year else _nearest(lambda y: _month_end(y, q * 3), ref)
                elif kind == "days":
                    n, unit = int(g["n"]), g["u"].lower()
                    days = -(-n * 7 // 5) if unit == "рабоч" else n * _UNIT_DAYS.get(unit, 1)
                    d = answered + timedelta(days=days)
                elif kind == "period":
                    d = answered + timedelta(days=7 if g["u"].lower().startswith("недел") else 30)
            except (ValueError, KeyError, TypeError):
                d = None
            if d is not None and base <= d <= base + timedelta(days=MAX_DUE_DAYS):
                found.append((m.start(), d))
    if not found:
        return None
    return min(found)[1].isoformat()


# ---------------------------------------------------------------- остальные поля
def _extract_org(t: str, ad: AnswerDict) -> str | None:
    """Первая названная организация с формой собственности: «ООО «УКЛР»». Просто слова в кавычках не берём."""
    for m in ad.org.finditer(t):
        name = re.sub(r"\s+", " ", m.group(0)).strip()
        if "скрыто" not in name.lower():
            return name
    return None


def _extract_measures(t: str, ad: AnswerDict) -> list[str]:
    return [name for name, rx in ad.measures.items() if rx.search(t)]


def _answered_by(body: str, ad: AnswerDict) -> str:
    head = body[:400]
    for name, rx in ad.answered_by:
        if rx.search(head):
            return name
    return "иное"


def parse_answer(answer: str | None, appeal_date) -> dict:
    """Разбор одного ответа. Возвращает словарь с полями таблицы a_outcomes (measures — списком)."""
    ad = answer_dict()
    t = answer if isinstance(answer, str) else ""
    answer_date, source = parse_answer_date(t, appeal_date)
    if not t.strip():
        return {"outcome": "empty", "outcomes_all": json.dumps(["empty"]), "due_date": None,
                "answer_date": answer_date, "answer_date_source": source, "measures": [],
                "answered_by": None, "org_raw": None, "evidence": None, "confidence": 1.0}

    spans = greeting_spans(t)
    body = strip_greetings(t, spans)
    found = _matches(t, ad, spans)
    matched = [c for c in SUBSTANTIVE if c in found]
    evidence = None
    if matched:
        outcome = matched[0]
        m = found[outcome]
        evidence = _fragment(t, m.start(), m.end(), spans)
        confidence = 0.8 if len(matched) == 1 else 0.6
    else:
        formal = ad.outcomes["formal"]
        fm = _first_match(t, formal, spans) if len(body) <= (formal.max_len or 200) else None
        if fm is not None or len(body) < (formal.min_len or 0):
            outcome, confidence = "formal", 0.7
        else:
            outcome, confidence = "explain", 0.5
        if fm is not None:
            evidence = _fragment(t, fm.start(), fm.end(), spans)
        elif body:
            # признака нет: показываем начало ответа после обращения
            start = next((i for i in range(len(t)) if not t[i].isspace() and not _in_spans(i, spans)), None)
            if start is not None:
                evidence = _fragment(t, start, start + 1, spans)
        matched = [outcome]

    due = (parse_due_date(t, appeal_date, answer_date, source) if "promise" in matched else None)
    return {
        "outcome": outcome,
        "outcomes_all": json.dumps(matched, ensure_ascii=False),
        "due_date": due,
        "answer_date": answer_date,
        "answer_date_source": source,
        "measures": _extract_measures(t, ad),
        "answered_by": _answered_by(body, ad),
        "org_raw": _extract_org(t, ad),
        "evidence": evidence,
        "confidence": confidence,
    }


def parse_answers(df: pd.DataFrame) -> pd.DataFrame:
    """Разбор ответов для всего DataFrame.

    Ожидает колонки: appeal_id, answer, date (дата обращения). Возвращает колонки a_outcomes.
    """
    rows = []
    for appeal_id, answer, day in zip(df["appeal_id"], df["answer"], df["date"]):
        p = parse_answer(answer, day)
        p["appeal_id"] = int(appeal_id)
        p["measures"] = json.dumps(p["measures"], ensure_ascii=False)
        rows.append(p)
    return pd.DataFrame(rows, columns=OUTCOME_COLS)


# ---------------------------------------------------------------- случаи
def _has_promise(r: dict) -> bool:
    if r.get("outcome") == "promise":
        return True
    allc = r.get("outcomes_all")
    if isinstance(allc, str):
        return '"promise"' in allc
    return isinstance(allc, (list, tuple, set)) and "promise" in allc


def find_cases(appeals_with_outcomes: pd.DataFrame) -> pd.DataFrame:
    """Находит случаи: невыполненные обещания, возвраты после «устранено», переадресации по кругу,
    обращения без ответа по существу.

    Ожидает колонки: appeal_id, house_id, group_code, date, person_id, voice_id, outcome, due_date, serial;
    необязательные: outcomes_all (обещание внутри ответа с другим исходом) и answer_date
    (без неё — дата обращения + 30 дней). Случаи считаются только для обращений с домом.

    Окна `returned` и `open_promise` — от даты ответа, `ignored` — от даты обращения.
    `days_after`: для broken_promise — дней после срока обещания; для open_promise и returned —
    дней после ответа; для ignored — дней после обращения; для ping_pong — дней между переадресациями.
    """
    if appeals_with_outcomes.empty:
        return pd.DataFrame(columns=CASE_COLS)

    a = appeals_with_outcomes[appeals_with_outcomes["house_id"].notna()].copy()
    a["date"] = pd.to_datetime(a["date"])
    answered = pd.to_datetime(a["answer_date"], errors="coerce") if "answer_date" in a.columns else pd.NaT
    a["_answered"] = pd.Series(answered, index=a.index).fillna(a["date"] + pd.Timedelta(days=ANSWER_DAYS))
    a["_due"] = pd.to_datetime(a["due_date"], errors="coerce") if "due_date" in a.columns else pd.NaT
    if "serial" not in a.columns:
        a["serial"] = 0

    cases: list[dict] = []

    def add(kind: str, r: dict, x: dict, days: int, due=None) -> None:
        cases.append({
            "case_id": len(cases) + 1, "kind": kind, "house_id": int(r["house_id"]),
            "group_code": r["group_code"], "first_appeal_id": int(r["appeal_id"]),
            "next_appeal_id": int(x["appeal_id"]),
            "due_date": due.date().isoformat() if due is not None else None,
            "days_after": int(days), "serial": int(x.get("serial") or 0),
        })

    # одна сортировка на всё: группы «дом + группа тем» идут подряд, внутри — по дате
    a = a[a["group_code"].notna()].sort_values(["house_id", "group_code", "date", "appeal_id"])
    for _, group in groupby(a.to_dict("records"), key=lambda r: (r["house_id"], r["group_code"])):
        rows = list(group)

        def later_voice(i: int, ok):
            """Первый более поздний голос (не тот же голос того же заявителя), для которого верно условие."""
            r = rows[i]
            voice = r.get("voice_id")
            for x in rows[i + 1:]:
                if x["date"] <= r["date"]:
                    continue
                if pd.notna(voice) and x.get("voice_id") == voice:
                    continue
                if ok(x):
                    return x
            return None

        for i, r in enumerate(rows):
            oc, ans = r.get("outcome"), r["_answered"]
            if _has_promise(r):
                due = r["_due"]
                if pd.notna(due):
                    limit = due + pd.Timedelta(days=PROMISE_GRACE)
                    x = later_voice(i, lambda x: x["date"] > limit)
                    if x is not None:
                        add("broken_promise", r, x, (x["date"] - due).days, due)
                else:
                    limit = ans + pd.Timedelta(days=OPEN_PROMISE_DAYS)
                    x = later_voice(i, lambda x: x["date"] > limit)
                    if x is not None:
                        add("open_promise", r, x, (x["date"] - ans).days)
            if oc == "done":
                limit = ans + pd.Timedelta(days=RETURNED_DAYS)
                x = later_voice(i, lambda x: ans < x["date"] <= limit)
                if x is not None:
                    add("returned", r, x, (x["date"] - ans).days)
            elif oc in EMPTY_OR_FORMAL:
                limit = r["date"] + pd.Timedelta(days=IGNORED_DAYS)
                x = later_voice(i, lambda x: x["date"] <= limit)
                if x is not None:
                    add("ignored", r, x, (x["date"] - r["date"]).days)

        # переадресация по кругу: один случай на цепочку, а не на каждую переадресацию
        red = [r for r in rows if r.get("outcome") == "redirect"]
        i = 0
        while i < len(red):
            first = red[i]
            end = first["date"] + pd.Timedelta(days=PING_PONG_DAYS)
            chain = [x for x in red[i + 1:] if x["date"] <= end]
            later = [x for x in chain if x["date"] > first["date"]]
            if later:
                add("ping_pong", first, later[0], (later[0]["date"] - first["date"]).days)
            i += 1 + len(chain)

    return pd.DataFrame(cases, columns=CASE_COLS)


# ---------------------------------------------------------------- запись в базу
def make_proof(outcomes: pd.DataFrame, cases: pd.DataFrame) -> dict:
    """Отчёт для страницы «Проверка качества»: только то, что действительно посчитано."""
    n = int(len(outcomes))
    by_outcome = {c: int((outcomes["outcome"] == c).sum()) for c in OUTCOME_ORDER}
    promises = outcomes["outcomes_all"].fillna("").astype(str).str.contains('"promise"', regex=False)
    by_kind = {k: int((cases["kind"] == k).sum()) for k in CASE_KINDS}
    serial_by_kind = {k: int(((cases["kind"] == k) & (cases["serial"] == 1)).sum()) for k in CASE_KINDS}
    return {
        "outcomes_parsed": n,
        "by_outcome": by_outcome,
        "promises": int(promises.sum()),
        "promises_with_due": int((promises & outcomes["due_date"].notna()).sum()),
        "answer_date_from_text": int((outcomes["answer_date_source"] == "text").sum()),
        "with_org": int(outcomes["org_raw"].notna().sum()),
        "cases_found": int(len(cases)),
        "cases_by_kind": by_kind,
        "cases_serial_by_kind": serial_by_kind,
        "accuracy_measured": False,
        "note": ("Точность правил не измерена: размеченной вручную выборки ответов пока нет. "
                 "Ниже — только подсчёты: сколько ответов разобрано, как распределились исходы, "
                 "у скольких обещаний назван срок и сколько найдено случаев каждого вида."),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }


def build_answers(appeals_with_outcomes: pd.DataFrame, eng) -> dict:
    """Сохранить разбор ответов в базу: таблицы a_outcomes, a_cases, a_proof (прежние заменяются).

    Ожидает обращения, склеенные с результатом parse_answers. Возвращает отчёт a_proof.
    """
    outcomes_df = appeals_with_outcomes[OUTCOME_COLS].copy()
    outcomes_df["measures"] = outcomes_df["measures"].map(
        lambda m: json.dumps(m, ensure_ascii=False) if isinstance(m, list) else (m or "[]"))
    cases_df = find_cases(appeals_with_outcomes)
    proof = make_proof(outcomes_df, cases_df)

    with eng.begin() as con:
        outcomes_df.to_sql("a_outcomes", con, index=False, if_exists="replace", chunksize=50_000)
        cases_df.to_sql("a_cases", con, index=False, if_exists="replace", chunksize=50_000)
        for name, cols in (("ix_a_outcomes_appeal", "a_outcomes(appeal_id)"),
                           ("ix_a_outcomes_outcome", "a_outcomes(outcome)"),
                           ("ix_a_cases_house", "a_cases(house_id)"),
                           ("ix_a_cases_kind", "a_cases(kind)"),
                           ("ix_a_cases_first", "a_cases(first_appeal_id)")):
            con.execute(text(f"CREATE INDEX IF NOT EXISTS {name} ON {cols}"))
        con.execute(text("DROP TABLE IF EXISTS a_proof"))
        con.execute(text("CREATE TABLE a_proof (outcomes_parsed INTEGER, cases_found INTEGER, "
                         "cases_by_kind TEXT, note TEXT, created_at TEXT, report TEXT)"))
        con.execute(text("INSERT INTO a_proof (outcomes_parsed, cases_found, cases_by_kind, note, created_at, report) "
                         "VALUES (:o, :c, :b, :n, :t, :r)"),
                    {"o": proof["outcomes_parsed"], "c": proof["cases_found"],
                     "b": json.dumps(proof["cases_by_kind"], ensure_ascii=False),
                     "n": proof["note"], "t": proof["created_at"],
                     "r": json.dumps(proof, ensure_ascii=False)})
    return proof


def rebuild(data_dir: str | Path, log=print) -> dict:
    """Пересчитать a_outcomes, a_cases, a_proof на готовой базе. Другие таблицы не меняются."""
    from sqlalchemy import create_engine

    from .. import store

    path = Path(data_dir) / "domovoy.db"
    if not path.exists():
        raise SystemExit(f"Нет базы {path}")
    t0 = time.time()
    with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as db:
        cols = {r[1] for r in db.execute("PRAGMA table_info(appeals)")}
        need = {"appeal_id", "day", "house_id", "group_code", "person_id", "answer"}
        if not need <= cols:
            raise SystemExit("В таблице appeals нет колонок настоящего города: " + ", ".join(sorted(need - cols)))
        voice = "voice30" if "voice30" in cols else "voice_id"
        a = pd.read_sql_query(
            f"SELECT appeal_id, day AS date, house_id, group_code, CAST(person_id AS INTEGER) AS person_id, "
            f"CAST({voice} AS INTEGER) AS voice_id, answer FROM appeals ORDER BY appeal_id", db)
        has_persons = bool(db.execute("SELECT 1 FROM sqlite_master WHERE name = 'r_persons'").fetchone())
        serial = (pd.read_sql_query("SELECT person_id, serial FROM r_persons", db)
                  if has_persons else pd.DataFrame(columns=["person_id", "serial"]))
    log(f"  обращений прочитано: {len(a)}")

    t1 = time.time()
    outcomes = parse_answers(a)
    t_parse = time.time() - t1
    m = a.merge(outcomes, on="appeal_id", how="left")
    m["serial"] = m["person_id"].map(serial.set_index("person_id")["serial"]).fillna(0).astype(int)

    eng = create_engine(store.db_url(data_dir))
    try:
        proof = build_answers(m, eng)
    finally:
        eng.dispose()
    proof["seconds_parse"] = round(t_parse, 1)
    proof["seconds_total"] = round(time.time() - t0, 1)
    log(f"  разбор ответов: {t_parse:.0f} с, всего {proof['seconds_total']:.0f} с")
    log("  исходы: " + ", ".join(f"{k} {v}" for k, v in proof["by_outcome"].items()))
    log(f"  обещаний {proof['promises']}, из них со сроком {proof['promises_with_due']}; "
        f"дата ответа из текста у {proof['answer_date_from_text']}")
    log("  случаи: " + ", ".join(f"{k} {v}" for k, v in proof["cases_by_kind"].items()))
    return proof


def main() -> None:
    ap = argparse.ArgumentParser(description="Пересчёт таблиц контроля ответов на готовой базе")
    ap.add_argument("--data", default="data/real", help="папка с domovoy.db")
    rebuild(ap.parse_args().data)


if __name__ == "__main__":
    main()
