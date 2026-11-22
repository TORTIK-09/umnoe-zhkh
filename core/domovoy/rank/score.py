"""Вероятность системной проблемы для пары «дом × тема» и риск дома."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import config

F = config.FEATURES


def pair_prob(features: pd.DataFrame, weights: dict[str, float], bias: float = config.BIAS) -> np.ndarray:
    if len(features) == 0:
        return np.zeros(0)
    z = np.full(len(features), float(bias))
    for f in F:
        z += weights[f] * features[f].to_numpy(dtype=float)
    return 1.0 / (1.0 + np.exp(-z))


def status_array(p: np.ndarray) -> np.ndarray:
    bounds = np.array([b for b, _ in config.STATUS_BOUNDS])
    names = np.array([n for _, n in config.STATUS_BOUNDS])
    return names[np.searchsorted(bounds, p, side="right").clip(0, len(names) - 1)]


def house_risk(pairs: pd.DataFrame, house_ids: np.ndarray) -> pd.DataFrame:
    """pairs: house_id, topic, scope, p. Возвращает строку на каждый дом города."""
    out = pd.DataFrame({"house_id": house_ids})
    if len(pairs):
        g = pairs.assign(_l=np.log1p(-np.clip(pairs["p"].to_numpy(), 0, 0.999999)))
        risk = 100.0 * (1.0 - np.exp(g.groupby("house_id")["_l"].sum()))
        top = pairs.loc[pairs.groupby("house_id")["p"].idxmax(), ["house_id", "topic", "scope", "p"]]
        out = out.merge(risk.rename("risk").reset_index(), on="house_id", how="left")
        out = out.merge(top.rename(columns={"topic": "top_topic", "p": "top_p"}), on="house_id", how="left")
    else:
        out["risk"] = 0.0
        out["top_topic"] = None
        out["scope"] = None
        out["top_p"] = 0.0
    out["risk"] = out["risk"].fillna(0.0).round(2)
    out["top_p"] = out["top_p"].fillna(0.0)
    out["scope"] = out["scope"].fillna("house")
    out["status"] = status_array(out["top_p"].to_numpy())
    order = np.lexsort((out["house_id"].to_numpy(), -out["risk"].to_numpy()))
    rank = np.empty(len(out), dtype=np.int64)
    rank[order] = np.arange(1, len(out) + 1)
    out["rank"] = rank
    return out
