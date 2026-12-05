"""Рабочие дни по производственному календарю РФ: праздники, переносы, рабочие субботы.

Спека 5, пункт 1: свои файлы года из data/holidays читаются первыми, встроенный holidays.json —
запасным вариантом. Года нет ни там, ни там — считаем по датам статьи 112 ТК без переносов,
это точнее, чем «все будни рабочие»."""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from . import holidays as H

HERE = Path(__file__).parent


@lru_cache(maxsize=1)
def _calendar() -> tuple[frozenset[date], frozenset[date]]:
    return H.calendar()


def calendar() -> tuple[frozenset[date], frozenset[date]]:
    """Нерабочие дни и рабочие субботы всех известных лет."""
    return _calendar()


def holidays() -> frozenset[date]:
    return _calendar()[0]


@lru_cache(maxsize=1)
def _years() -> frozenset[int]:
    return H.known_years()


def reload() -> None:
    """Забыть прежний календарь: после подтяжки нового года или правки файла вручную."""
    _calendar.cache_clear()
    _years.cache_clear()


def year_of(d: date) -> tuple[list[date], list[date]] | None:
    """Календарь года дня d: свои файлы, потом встроенный список."""
    return H.lookup(d.year)


def is_workday(d: date, hol: frozenset[date] | None = None) -> bool:
    """Рабочий ли день по производственному календарю: будни без праздников плюс рабочие субботы."""
    if hol is None:
        off, extra = _calendar()
        if d.year not in _years():                 # года нет ни в своих файлах, ни во встроенном списке
            return d.weekday() < 5 and (d.month, d.day) not in H.ARTICLE_112
        return d in extra or (d.weekday() < 5 and d not in off)
    return d.weekday() < 5 and d not in hol


def add_workdays(d: date, n: int, hol: frozenset[date] | None = None) -> date:
    """Дата, на которую истекают n рабочих дней после d. День d в счёт не идёт."""
    while n > 0:
        d += timedelta(days=1)
        if is_workday(d, hol):
            n -= 1
    return d
