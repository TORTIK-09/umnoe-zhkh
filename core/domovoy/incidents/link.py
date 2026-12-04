"""Обращения → инциденты. Склейка последовательная по времени, поэтому причинная:
принадлежность обращения инциденту не зависит от того, что случилось позже."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import config
from ..topics import TOPICS


def linkable(appeals: pd.DataFrame) -> pd.Series:
    return (appeals["house_id"].notna() & appeals["confident_address"]
            & appeals["topic"].map(lambda t: TOPICS[t].inspectable))


def link(appeals: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = appeals.sort_values("registered_at", kind="stable").reset_index(drop=True)
    mask = linkable(df).to_numpy()
    inc_of = np.full(len(df), -1, dtype=np.int64)
    incidents: list[dict] = []
    reopen_window = pd.Timedelta(days=config.REOPEN_WINDOW_DAYS)
    state: dict[tuple[int, str], dict] = {}
    it = zip(range(len(df)), df["house_id"], df["topic"], df["registered_at"], df["closed_at"])
    for i, house, topic, when, closed in it:
        if not mask[i]:
            continue
        key = (int(house), topic)
        cur = state.get(key)
        window = pd.Timedelta(days=config.INCIDENT_WINDOW_DAYS.get(topic, config.INCIDENT_WINDOW_DEFAULT))
        new, reopened_from = True, None
        if cur is not None:
            closed_before = max((c for c in cur["closures"] if c <= when), default=None)
            is_closed = closed_before is not None and closed_before >= cur["last"]
            if is_closed:
                if when - closed_before <= reopen_window:
                    reopened_from = cur["incident_id"]
            elif when - cur["last"] <= window:
                new = False
        if new:
            cur = {"incident_id": len(incidents) + 1, "house_id": key[0], "topic": topic,
                   "started": when, "last": when, "closures": [], "reopened_from": reopened_from}
            incidents.append(cur)
            state[key] = cur
        cur["last"] = when
        if not pd.isna(closed):
            cur["closures"].append(closed)
        inc_of[i] = cur["incident_id"]
    df["incident_id"] = pd.array(np.where(inc_of < 0, pd.NA, inc_of), dtype="Int64")
    rows = []
    for c in incidents:
        last_close = max(c["closures"], default=pd.NaT)
        closed_at = last_close if (not pd.isna(last_close) and last_close >= c["last"]) else pd.NaT
        rows.append((c["incident_id"], c["house_id"], c["topic"], c["started"], c["last"], closed_at,
                     c["reopened_from"]))
    inc = pd.DataFrame(rows, columns=["incident_id", "house_id", "topic", "started", "last",
                                      "closed_at", "reopened_from"])
    inc["reopened_from"] = inc["reopened_from"].astype("Int64")
    inc["closed_at"] = pd.to_datetime(inc["closed_at"])
    return df, inc
