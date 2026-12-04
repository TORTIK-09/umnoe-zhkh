"""Рабочие дни по производственному календарю РФ (holidays.json): праздники, переносы, рабочие субботы."""
from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent


@lru_cache(maxsize=1)
def _calendar() -> tuple[frozenset[date], frozenset[date]]:
    data = json.loads((HERE / "holidays.json").read_text(encoding="utf-8"))
    return (frozenset(date.fromisoformat(d) for d in data["days"]),
            frozenset(date.fromisoformat(d) for d in data.get("working_weekends", [])))


def holidays() -> frozenset[date]:
    return _calendar()[0]


def is_workday(d: date, hol: frozenset[date] | None = None) -> bool:
    """Рабочий ли день по производственному календарю: будни без праздников плюс рабочие субботы."""
    if hol is None:
        off, extra = _calendar()
        return d in extra or (d.weekday() < 5 and d not in off)
    return d.weekday() < 5 and d not in hol


def add_workdays(d: date, n: int, hol: frozenset[date] | None = None) -> date:
    """Дата, на которую истекают n рабочих дней после d. День d в счёт не идёт."""
    while n > 0:
        d += timedelta(days=1)
        if is_workday(d, hol):
            n -= 1
    return d
