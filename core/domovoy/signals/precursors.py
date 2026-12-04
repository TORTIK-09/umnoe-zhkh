"""Цепочки-предвестники: после темы А в доме заметно чаще случайного приходит тема Б."""
from __future__ import annotations

from collections import defaultdict

import numpy as np
import pandas as pd

from .. import config


def mine_arrays(house: np.ndarray, topic: np.ndarray, start: np.ndarray, n_houses: int,
                span_days: int, topics: list[str]) -> pd.DataFrame:
    """house/topic/start — массивы учтённых (несетевых, неквартирных) инцидентов."""
    cols = ["a", "b", "lift", "support", "median_lag"]
    if len(house) == 0 or span_days < config.PRECURSOR_WINDOW_DAYS * 2:
        return pd.DataFrame(columns=cols)
    order = np.lexsort((start, house))
    house, topic, start = house[order], topic[order], start[order]
    n_t = len(topics)
    n_a = np.bincount(topic, minlength=n_t).astype(float)
    follow: dict[tuple[int, int], list[int]] = defaultdict(list)
    bounds = np.flatnonzero(np.diff(house)) + 1
    for seg_t, seg_s in zip(np.split(topic, bounds), np.split(start, bounds)):
        m = len(seg_t)
        if m < 2:
            continue
        for i in range(m - 1):
            seen: set[int] = set()
            a = seg_t[i]
            for j in range(i + 1, m):
                lag = seg_s[j] - seg_s[i]
                if lag > config.PRECURSOR_WINDOW_DAYS:
                    break
                b = seg_t[j]
                if b != a and b not in seen and lag > 0:
                    seen.add(b)
                    follow[(a, b)].append(int(lag))
    rows = []
    exposure = max(1.0, n_houses * span_days)
    for (a, b), lags in follow.items():
        support = len(lags)
        if support < config.PRECURSOR_MIN_SUPPORT or n_a[a] == 0:
            continue
        p_cond = support / n_a[a]
        p_base = 1.0 - np.exp(-n_a[b] / exposure * config.PRECURSOR_WINDOW_DAYS)
        if p_base <= 0:
            continue
        lift = p_cond / p_base
        if lift >= config.PRECURSOR_MIN_LIFT:
            rows.append((topics[a], topics[b], round(float(lift), 2), support, float(np.median(lags))))
    return pd.DataFrame(rows, columns=cols).sort_values("lift", ascending=False).reset_index(drop=True)


def mine(incidents: pd.DataFrame, as_of, n_houses: int, topics: list[str]) -> pd.DataFrame:
    """Удобная обёртка над таблицей инцидентов (колонки house_id, topic, started)."""
    inc = incidents[incidents["started"] < as_of]
    if inc.empty:
        return pd.DataFrame(columns=["a", "b", "lift", "support", "median_lag"])
    t_idx = {t: i for i, t in enumerate(topics)}
    inc = inc[inc["topic"].isin(t_idx)]
    d0 = inc["started"].min().normalize()
    start = (inc["started"].dt.normalize() - d0).dt.days.to_numpy()
    span = int((pd.Timestamp(as_of).normalize() - d0).days)
    return mine_arrays(inc["house_id"].to_numpy(), inc["topic"].map(t_idx).to_numpy(), start,
                       n_houses, span, topics)
