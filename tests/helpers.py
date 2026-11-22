"""Сборка маленьких наборов данных вручную — для тестов инцидентов, признаков и риска."""
from __future__ import annotations

import numpy as np
import pandas as pd

from domovoy.incidents.link import link
from domovoy.ingest.load import assign_voices
from domovoy.scope.level import network_incidents
from domovoy.signals.features import Engine

D0 = pd.Timestamp("2025-05-01")


def houses(n: int = 40, apartments=None, entrances: int = 4, per_node: int = 8) -> pd.DataFrame:
    apartments = apartments or {}
    return pd.DataFrame({
        "house_id": np.arange(1, n + 1),
        "apartments": [apartments.get(i, 80) for i in range(1, n + 1)],
        "entrances": entrances, "floors": 5, "year": 1975, "uk_id": [1 + i % 3 for i in range(n)],
        "district": "Центральный", "street": "Ленина", "number": np.arange(1, n + 1), "korpus": None,
    })


def networks(h: pd.DataFrame, per_node: int = 8) -> pd.DataFrame:
    node = (h["house_id"] - 1) // per_node + 1
    return pd.DataFrame({"house_id": h["house_id"], "heat_node": node, "water_section": node})


def weather(days: int = 400, temp: float = 5.0) -> pd.DataFrame:
    return pd.DataFrame({"date": pd.date_range(D0, periods=days), "temp": temp, "precip": 0.0})


def appeals(rows: list[dict]) -> pd.DataFrame:
    """row: day, house, topic, person, apartment=None, entrance=None, closed=None (день закрытия), флаги."""
    out = []
    for i, r in enumerate(rows):
        when = D0 + pd.Timedelta(days=r["day"], hours=10, minutes=i % 50)
        out.append({
            "appeal_id": i + 1, "house_id": r["house"], "topic": r["topic"], "registered_at": when,
            "day": when.normalize(), "person_key": str(r.get("person", f"p{i}")),
            "apartment": r.get("apartment"), "entrance": r.get("entrance"),
            "closed_at": (D0 + pd.Timedelta(days=r["closed"], hours=18)) if r.get("closed") is not None else pd.NaT,
            "confident_address": True, "text": "", "channel": "portal",
            "f_entrance": None, "f_duration": r.get("duration"), "f_danger": r.get("danger", False),
            "f_vulnerable": False, "f_repeat": r.get("repeat", False), "f_escalation": False,
            "f_blames_uk": False,
        })
    df = pd.DataFrame(out)
    df["house_id"] = df["house_id"].astype("Int64")
    df["apartment"] = df["apartment"].astype("Int64")
    df["entrance"] = df["entrance"].astype("Int64")
    df["closed_at"] = pd.to_datetime(df["closed_at"])
    return df


def background(n_houses: int, days: int, topic: str = "heating", every: int = 120, seed: int = 0) -> list[dict]:
    """Редкие одиночные обращения по всем домам — чтобы у города была «норма»."""
    rng = np.random.default_rng(seed)
    rows = []
    for h in range(1, n_houses + 1):
        d = int(rng.integers(0, every))
        while d < days:
            rows.append({"day": d, "house": h, "topic": topic, "person": f"bg{h}_{d}",
                         "apartment": int(rng.integers(1, 80))})
            d += int(rng.integers(every // 2, every * 2))
    return rows


def run_features(rows: list[dict], h: pd.DataFrame | None = None, days: int = 200, temp: float = 5.0):
    """Возвращает (признаки по дням: dict[day_index] -> DataFrame, appeals, incidents, nets)."""
    h = houses() if h is None else h
    a = assign_voices(appeals(sorted(rows, key=lambda r: r["day"])))
    a, inc = link(a)
    nets, links = network_incidents(inc, networks(h))
    idx = pd.date_range(D0, periods=days)
    eng = Engine(a, inc, links, h, weather(days + 5, temp), idx)
    feats = {t: f for t, (_, f) in enumerate(eng.run())}
    return feats, a, inc, nets


def pair(feats: pd.DataFrame, house: int, topic: str) -> dict | None:
    m = feats[(feats["house_id"] == house) & (feats["topic"] == topic)]
    return m.iloc[0].to_dict() if len(m) else None
