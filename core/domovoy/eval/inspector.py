"""Виртуальный инспектор: отвечает по скрытой правде, как ответила бы реальная проверка.

Передаёт отметки в обучение через тот же интерфейс, что и живой инспектор.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .metrics import load_defects, problem_matrix


class VirtualInspector:
    def __init__(self, problem: np.ndarray, house_ids: np.ndarray, visits_per_week: int = 20,
                 noise: float = 0.05, seed: int = 0, revisit_days: int = 60) -> None:
        self.problem = problem
        self.hidx = {int(h): i for i, h in enumerate(house_ids)}
        self.visits = visits_per_week
        self.noise = noise
        self.rng = np.random.default_rng(seed)
        self.revisit = revisit_days
        self.last: dict[int, int] = {}

    def marks(self, day_idx: int, ranked_house_ids: list[int]) -> list[tuple[int, str]]:
        """ranked_house_ids — дома со статусом «риск» и выше, по убыванию риска."""
        out: list[tuple[int, str]] = []
        for h in ranked_house_ids:
            if len(out) >= self.visits:
                break
            h = int(h)
            if day_idx - self.last.get(h, -10**6) < self.revisit:
                continue
            self.last[h] = day_idx
            truth = bool(self.problem[day_idx, self.hidx[h]])
            if self.rng.random() < self.noise:
                truth = not truth
            out.append((h, "confirmed" if truth else "rejected"))
        return out


def make(data_dir: str | Path, days: pd.DatetimeIndex, house_ids: np.ndarray, seed: int = 0) -> VirtualInspector:
    defects = load_defects(data_dir)
    return VirtualInspector(problem_matrix(defects, days, house_ids), house_ids, seed=seed)
