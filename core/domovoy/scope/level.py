"""Уровень причины: квартира / подъезд / дом / сеть."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import config

# темы, где проблема может быть внутри одной квартиры; остальные — всегда общее имущество
IN_APARTMENT = {"heating", "hot_water", "cold_water", "electric", "sewer"}


def incident_stats(appeals: pd.DataFrame, as_of=None) -> pd.DataFrame:
    """Состав каждого инцидента по обращениям, зарегистрированным не позже as_of."""
    a = appeals[appeals["incident_id"].notna()]
    if as_of is not None:
        a = a[a["registered_at"] <= as_of]
    entr = a["entrance"].astype("Float64").fillna(a["f_entrance"].astype("Float64"))
    a = a.assign(_entr=entr)
    g = a.groupby("incident_id", sort=False)
    out = pd.DataFrame({
        "appeals": g.size(),
        "voices": g["voice_id"].nunique(),
        "persons": g["person_key"].nunique(),
        "apartments": g["apartment"].nunique(),
        "entrances": g["_entr"].nunique(),
        "topic": g["topic"].first(),
        "danger": g["f_danger"].max(),
        "vulnerable": g["f_vulnerable"].max(),
        "repeat": g["f_repeat"].mean(),
        "escalation": g["f_escalation"].mean(),
        "blames_uk": g["f_blames_uk"].mean(),
        "duration_text": g["f_duration"].max(),
    }).reset_index()
    units = np.maximum(out["apartments"].to_numpy(), out["persons"].to_numpy())
    entrs = out["entrances"].to_numpy()
    scope = np.where(
        units <= 1, "apartment",
        np.where(entrs >= 2, "house", np.where((entrs == 1) | (units < 3), "entrance", "house")),
    )
    common = ~out["topic"].isin(IN_APARTMENT).to_numpy()
    scope = np.where(common & (scope == "apartment"), "house", scope)
    out["scope_local"] = scope
    return out


def network_incidents(incidents: pd.DataFrame, networks: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Сетевые инциденты за весь период + момент, когда каждый стал известен.

    Возвращает (сетевые инциденты, связь «инцидент → сеть» с колонкой known_from).
    На дату T сетевой инцидент существует, если detected_at <= T.
    """
    node_cols = {"heat": "heat_node", "water": "water_section"}
    inc = incidents[incidents["topic"].isin(config.NETWORK_KIND)].copy()
    inc["kind"] = inc["topic"].map(config.NETWORK_KIND)
    net = networks.set_index("house_id")
    window = pd.Timedelta(days=config.NETWORK_WINDOW_DAYS)
    nets: list[dict] = []
    links: list[tuple] = []
    for kind, col in node_cols.items():
        part = inc[inc["kind"] == kind].copy()
        if part.empty:
            continue
        part["node"] = part["house_id"].map(net[col])
        sizes = net[col].value_counts()
        for node, grp in part.dropna(subset=["node"]).sort_values("started").groupby("node", sort=False):
            need = max(2, min(config.NETWORK_MIN_HOUSES,
                              int(np.ceil(config.NETWORK_MIN_SHARE * sizes.get(node, 1)))))
            need = max(need, 2)
            cluster: list = []

            def flush() -> None:
                houses_seen: list[int] = []
                detected = None
                for r in cluster:
                    if r.house_id not in houses_seen:
                        houses_seen.append(r.house_id)
                        if detected is None and len(houses_seen) >= need:
                            detected = r.started
                if detected is None:
                    return
                net_id = f"{kind}:{node}:{cluster[0].started.date().isoformat()}"
                nets.append({
                    "net_id": net_id, "kind": kind, "node_id": node,
                    "topic": pd.Series([r.topic for r in cluster]).mode().iloc[0],
                    "started": cluster[0].started, "detected_at": detected,
                    "last": max(r.last for r in cluster), "house_ids": houses_seen,
                    "incident_ids": [int(r.incident_id) for r in cluster],
                })
                for r in cluster:
                    links.append((int(r.incident_id), net_id, max(detected, r.started)))

            for r in grp.itertuples(index=False):
                if cluster and r.started - cluster[-1].started > window:
                    flush()
                    cluster = []
                cluster.append(r)
            if cluster:
                flush()
    net_df = pd.DataFrame(nets, columns=["net_id", "kind", "node_id", "topic", "started",
                                         "detected_at", "last", "house_ids", "incident_ids"])
    link_df = pd.DataFrame(links, columns=["incident_id", "net_id", "known_from"])
    return net_df, link_df
