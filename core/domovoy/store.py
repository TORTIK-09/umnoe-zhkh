"""Запись результатов конвейера в SQLite (через SQLAlchemy: смена базы — смена строки подключения)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text

from . import config
from .rank.score import status_array
from .topics import TOPICS


SPARSE_MIN_RISK = 3.0


def db_url(data_dir: str | Path) -> str:
    return f"sqlite:///{(Path(data_dir) / 'domovoy.db').as_posix()}"


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def _iso(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.strftime("%Y-%m-%dT%H:%M:%S").where(s.notna(), None)


def _day(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.strftime("%Y-%m-%d").where(s.notna(), None)


def save(run, data_dir: str | Path, sparse: bool = False, meta_extra: dict | None = None) -> None:
    """sparse — для больших наборов: в house_daily остаются только строки, где есть риск или обращения."""
    path = Path(data_dir) / "domovoy.db"
    if path.exists():
        path.unlink()
    eng = create_engine(db_url(data_dir))
    inp = run.inputs
    days = run.days
    D, H = len(days), len(run.house_ids)

    def put(name: str, df: pd.DataFrame) -> None:
        df.to_sql(name, eng, index=False, if_exists="replace", chunksize=50_000)

    houses = inp.houses.merge(inp.uks.rename(columns={"name": "uk_name"})[["uk_id", "uk_name"]], on="uk_id", how="left")
    put("houses", houses)
    put("uks", inp.uks)
    put("networks", inp.networks)

    a = run.appeals.drop(columns=["lemma_text"], errors="ignore").copy()
    a["terms"] = a["terms"].map(lambda t: _j([{"term": w, "topic": tp} for w, tp in (t or [])]))
    for c in ("registered_at", "closed_at"):
        a[c] = _iso(a[c])
    a["day"] = _day(a["day"])
    put("appeals", a)

    inc = run.incidents.copy()
    for c in ("started", "last", "closed_at"):
        inc[c] = _iso(inc[c])
    put("incidents", inc)

    nets = run.nets.copy()
    if len(nets):
        started = run.incidents.set_index("incident_id")["started"]
        house_of = run.incidents.set_index("incident_id")["house_id"]
        n_ap = run.appeals.groupby("incident_id").size()
        nets["house_starts"] = nets["incident_ids"].map(
            lambda ids: _j([[int(house_of[i]), started[i].strftime("%Y-%m-%d")] for i in ids]))
        nets["appeals"] = nets["incident_ids"].map(lambda ids: int(n_ap.reindex(ids).fillna(0).sum()))
        nets["house_ids"] = nets["house_ids"].map(lambda v: _j([int(x) for x in v]))
        nets["incident_ids"] = nets["incident_ids"].map(_j)
        for c in ("started", "detected_at", "last"):
            nets[c] = _day(nets[c])
    put("net_incidents", nets)
    links = run.net_links.copy()
    if len(links):
        links["known_from"] = _day(links["known_from"])
    put("net_links", links)

    pairs = run.pairs.copy()
    pairs["date"] = _day(pairs["date"])
    for c in pairs.select_dtypes("float").columns:
        pairs[c] = pairs[c].round(4)
    put("pair_daily", pairs)

    day_names = days.strftime("%Y-%m-%d").to_numpy()
    step = max(1, 400_000 // max(H, 1))          # по частям: целая таблица «дни × дома» в память не помещается
    for start in range(0, D, step):
        sl = slice(start, min(D, start + step))
        n = sl.stop - sl.start
        hd = pd.DataFrame({"date": np.repeat(day_names[sl], H), "house_id": np.tile(run.house_ids, n)})
        for mode, sfx in (("fixed", "f"), ("learned", "l")):
            m = run.modes[mode]
            hd[f"risk_{sfx}"] = m.risk[sl].ravel().round(2)
            hd[f"rank_{sfx}"] = m.rank[sl].ravel()
            hd[f"status_{sfx}"] = status_array(m.top_p[sl].ravel())
            hd[f"top_{sfx}"] = m.top_topic[sl].ravel()
            hd[f"scope_{sfx}"] = m.scope[sl].ravel()
        hd["count30"] = run.base_count[sl].ravel()
        hd["base_rank"] = run.base_rank[sl].ravel()
        if sparse:
            hd = hd[(hd["risk_f"] >= SPARSE_MIN_RISK) | (hd["risk_l"] >= SPARSE_MIN_RISK) | (hd["count30"] > 0)]
        hd.to_sql("house_daily", eng, index=False, if_exists="replace" if start == 0 else "append", chunksize=50_000)

    wrows = []
    for w in run.weights_log:
        for f in config.FEATURES:
            wrows.append({"month": pd.Timestamp(w["month"]).strftime("%Y-%m-%d"), "feature": f,
                          "weight": w["weights"][f], "bias": w["bias"], "n_marks": w["n_marks"], "kind": "auto"})
    put("weights", pd.DataFrame(wrows))

    rules = run.rules.copy()
    if len(rules):
        rules["month"] = _day(rules["month"])
    put("precursors", rules if len(rules) else pd.DataFrame(columns=["month", "a", "b", "lift", "support", "median_lag"]))

    uk = run.uk_daily.copy()
    if len(uk):
        uk["date"] = _day(uk["date"])
    put("uk_daily", uk)

    nt = run.new_topics.copy()
    if len(nt):
        nt["as_of"] = _day(nt["as_of"])
        nt["first_seen"] = _day(nt["first_seen"])
        for c in ("terms", "examples", "districts", "appeal_ids"):
            nt[c] = nt[c].map(_j)
    put("new_topics", nt)

    marks = run.marks.copy()
    cols = ["house_id", "date", "result", "note", "source", "topic", "features"]
    if len(marks):
        marks["features"] = marks[config.FEATURES].apply(lambda r: _j({f: round(float(r[f]), 4) for f in config.FEATURES}), axis=1)
        marks["date"] = _day(marks["date"])
        marks["note"] = ""
        marks = marks[cols]
    else:
        marks = pd.DataFrame(columns=cols)
    put("inspections", marks)
    put("corrections", pd.DataFrame(columns=["appeal_id", "topic", "created_at"]))
    put("topic_names", pd.DataFrame(columns=["cluster_id", "name"]))

    meta = {
        "city": config.CITY_NAME, "date_min": days[0].strftime("%Y-%m-%d"),
        "date_max": days[-1].strftime("%Y-%m-%d"), "houses": int(H), "appeals": int(len(run.appeals)),
        "k": config.TOP_K, "timings": run.timings,
    }
    meta.update(meta_extra or {})
    put("meta", pd.DataFrame([{"key": k, "value": _j(v)} for k, v in meta.items()]))

    with eng.begin() as con:
        for stmt in (
            "CREATE INDEX ix_hd_date ON house_daily(date)",
            "CREATE INDEX ix_hd_house ON house_daily(house_id, date)",
            "CREATE INDEX ix_pd_house ON pair_daily(house_id, date)",
            "CREATE INDEX ix_pd_date ON pair_daily(date)",
            "CREATE INDEX ix_ap_house ON appeals(house_id, registered_at)",
            "CREATE INDEX ix_ap_reg ON appeals(registered_at)",
            "CREATE INDEX ix_ap_id ON appeals(appeal_id)",
            "CREATE INDEX ix_inc_house ON incidents(house_id)",
        ):
            con.execute(text(stmt))
    # для API: фильтры ленты обращений, сеть в карточке дома, рейтинг УК и отметки на дату.
    # Каждый — отдельно и без падения: в крошечном городе таблица может оказаться пустой и без колонок.
    for stmt in (
        "CREATE INDEX IF NOT EXISTS ix_ap_channel ON appeals(channel, registered_at)",
        "CREATE INDEX IF NOT EXISTS ix_ap_topic ON appeals(topic, registered_at)",
        "CREATE INDEX IF NOT EXISTS ix_nl_inc ON net_links(incident_id)",
        "CREATE INDEX IF NOT EXISTS ix_uk_date ON uk_daily(date)",
        "CREATE INDEX IF NOT EXISTS ix_insp_house ON inspections(house_id, date)",
    ):
        try:
            with eng.begin() as con:
                con.execute(text(stmt))
        except Exception:
            pass
    eng.dispose()


TOPIC_META = [{"code": c, "name": t.name, "inspectable": t.inspectable} for c, t in TOPICS.items()]
