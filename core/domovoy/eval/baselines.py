"""Базовые подходы: «топ по числу жалоб за 30 дней» и «порог N жалоб в месяц».

Базовым подходам отдаётся наше сопоставление адресов — сравнение в их пользу.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import config


def count30(appeals: pd.DataFrame, days: pd.DatetimeIndex, house_ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Возвращает (count[D,H], rank[D,H]); rank 1 — больше всего жалоб."""
    D, H = len(days), len(house_ids)
    hidx = {int(h): i for i, h in enumerate(house_ids)}
    a = appeals[appeals["house_id"].notna()]
    d = (a["registered_at"].dt.normalize() - days[0]).dt.days.to_numpy()
    h = a["house_id"].map(hidx).to_numpy()
    ok = (d >= 0) & (d < D) & ~pd.isna(h)
    daily = np.zeros((D, H), dtype=np.int32)
    np.add.at(daily, (d[ok], h[ok].astype(np.int64)), 1)
    cs = np.cumsum(daily, axis=0)
    w = config.BASELINE_WINDOW
    count = cs.copy()
    count[w:] = cs[w:] - cs[:-w]
    order = np.argsort(-count, axis=1, kind="stable")
    rank = np.empty_like(order)
    np.put_along_axis(rank, order, np.arange(1, H + 1)[None, :].repeat(D, axis=0), axis=1)
    return count, rank.astype(np.int32)
