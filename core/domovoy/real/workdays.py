"""Рабочие дни: суббота, воскресенье и праздники из holidays.json не считаются."""
from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent


@lru_cache(maxsize=1)
def holidays() -> frozenset[date]:
    data = json.loads((HERE / "holidays.json").read_text(encoding="utf-8"))
    return frozenset(date.fromisoformat(d) for d in data["days"])


def is_workday(d: date, hol: frozenset[date] | None = None) -> bool:
    return d.weekday() < 5 and d not in (holidays() if hol is None else hol)


def add_workdays(d: date, n: int, hol: frozenset[date] | None = None) -> date:
    """Дата, на которую истекают n рабочих дней после d. День d в счёт не идёт."""
    hol = holidays() if hol is None else hol
    while n > 0:
        d += timedelta(days=1)
        if is_workday(d, hol):
            n -= 1
    return d
