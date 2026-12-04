"""Дообучение весов риска на результатах проверок.

Логистическая регрессия со штрафом за уход от стартовых (экспертных) весов:
десяток отметок почти ничего не меняет, сотни — меняют заметно.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from .. import config

F = config.FEATURES
RESULT_Y = {"confirmed": 1.0, "partial": 0.5, "rejected": 0.0}


def fit(marks: pd.DataFrame, start: dict[str, float] | None = None, bias: float = config.BIAS,
        lam: float = config.LEARN_LAMBDA) -> tuple[dict[str, float], float]:
    """marks: колонки признаков + y (0..1). Возвращает (веса, смещение)."""
    start = dict(start or config.START_WEIGHTS)
    if marks is None or len(marks) < config.LEARN_MIN_MARKS:
        return start, bias
    X = marks[F].to_numpy(dtype=float)
    y = marks["y"].to_numpy(dtype=float)
    w0 = np.array([start[f] for f in F] + [bias])

    def loss(w):
        z = X @ w[:-1] + w[-1]
        p = 1.0 / (1.0 + np.exp(-z))
        eps = 1e-9
        ll = -(y * np.log(p + eps) + (1 - y) * np.log(1 - p + eps)).sum()
        d = w - w0
        grad = np.append(X.T @ (p - y), (p - y).sum()) + 2 * lam * d
        return ll + lam * (d @ d), grad

    bounds = [(0.0, None)] * len(F) + [(None, None)]
    res = minimize(loss, w0, jac=True, method="L-BFGS-B", bounds=bounds)
    w = res.x if res.success or np.isfinite(res.fun) else w0
    return {f: float(round(v, 4)) for f, v in zip(F, w[:-1])}, float(round(w[-1], 4))
