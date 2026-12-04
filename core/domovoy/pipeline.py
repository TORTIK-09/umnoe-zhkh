"""Весь конвейер: входные файлы → понимание → инциденты → признаки → риск."""
from __future__ import annotations

import pickle
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import config
from .eval import baselines
from .incidents.link import link
from .ingest.address import norm_street
from .ingest.load import Inputs, assign_voices, load_inputs
from .learn import weights as learn
from .nlp import classify, novelty
from .nlp.normalize import lemma
from .rank import score
from .scope.level import network_incidents
from .signals.features import Engine, TOPICS as engine_topics

F = config.FEATURES
STATUS_FLAG = np.array(config.STATUS_FLAGGED)
KEEP_P = 0.08


@dataclass
class ModeResult:
    risk: np.ndarray        # [D, H]
    rank: np.ndarray        # [D, H]
    top_p: np.ndarray       # [D, H]
    flag: np.ndarray        # [D, H] статус «риск» и выше
    top_topic: np.ndarray   # [D, H] object
    scope: np.ndarray       # [D, H] object


@dataclass
class Run:
    inputs: Inputs
    appeals: pd.DataFrame
    incidents: pd.DataFrame
    nets: pd.DataFrame
    net_links: pd.DataFrame
    days: pd.DatetimeIndex
    house_ids: np.ndarray
    pairs: pd.DataFrame                 # строки пар с p >= 0.05 по дням
    modes: dict[str, ModeResult]
    weights_log: list[dict]
    marks: pd.DataFrame
    rules: pd.DataFrame
    uk_daily: pd.DataFrame
    new_topics: pd.DataFrame
    base_count: np.ndarray
    base_rank: np.ndarray
    timings: dict[str, float] = field(default_factory=dict)


def _mode_arrays(D: int, H: int) -> ModeResult:
    return ModeResult(np.zeros((D, H), np.float32), np.zeros((D, H), np.int32), np.zeros((D, H), np.float32),
                      np.zeros((D, H), bool), np.full((D, H), None, object), np.full((D, H), "house", object))


def _fill(mr: ModeResult, d: int, hr: pd.DataFrame) -> None:
    mr.risk[d] = hr["risk"].to_numpy()
    mr.rank[d] = hr["rank"].to_numpy()
    mr.top_p[d] = hr["top_p"].to_numpy()
    mr.flag[d] = np.isin(hr["status"].to_numpy(), STATUS_FLAG)
    mr.top_topic[d] = hr["top_topic"].to_numpy(dtype=object)
    mr.scope[d] = hr["scope"].to_numpy(dtype=object)


def compute(data_dir: str | Path, inspector=None, corrections: dict[int, str] | None = None,
            log=print, reuse_stage1: bool = False, start=None) -> Run:
    """inspector(day_idx, [house_id по убыванию риска]) -> [(house_id, result)] или None.

    start — первый день расчёта риска. Обращения до него остаются в данных и работают как история
    (нужно длинным наборам: таблица «дни × дома» за весь период не помещается в память).
    """
    t0 = time.time()
    timings: dict[str, float] = {}

    def lap(name: str) -> None:
        nonlocal t0
        timings[name] = round(time.time() - t0, 1)
        log(f"  {name}: {timings[name]} с")
        t0 = time.time()

    stage = Path(data_dir) / "stage1.pkl"
    if reuse_stage1 and stage.exists():
        inputs, appeals, incidents, nets, net_links = pickle.loads(stage.read_bytes())
        lap("загрузка сохранённого разбора")
    else:
        inputs = load_inputs(Path(data_dir) / "input")
        lap("загрузка и адреса")
        appeals = classify.understand(inputs.appeals, corrections=corrections)
        lap("понимание текста")
        appeals = assign_voices(appeals)
        appeals, incidents = link(appeals)
        nets, net_links = network_incidents(incidents, inputs.networks)
        lap("инциденты и сети")
        if reuse_stage1:
            stage.write_bytes(pickle.dumps((inputs, appeals, incidents, nets, net_links)))

    first_day = appeals["day"].min()
    if start is not None:
        first_day = max(first_day, pd.Timestamp(start))
    days = pd.date_range(first_day, appeals["day"].max(), freq="D")
    house_ids = np.sort(inputs.houses["house_id"].to_numpy())
    D, H = len(days), len(house_ids)
    base_count, base_rank = baselines.count30(appeals, days, house_ids)

    engine = Engine(appeals, incidents, net_links, inputs.houses, inputs.weather, days)
    modes = {"fixed": _mode_arrays(D, H), "learned": _mode_arrays(D, H)}
    w_fixed, b_fixed = dict(config.START_WEIGHTS), config.BIAS
    w_learn, b_learn = dict(w_fixed), b_fixed
    weights_log = [{"month": days[0], "mode": "learned", "weights": dict(w_learn), "bias": b_learn, "n_marks": 0}]
    marks: list[dict] = []
    keep_pairs: list[pd.DataFrame] = []
    hpos = {int(h): i for i, h in enumerate(house_ids)}
    status_bounds = np.array([bd for bd, _ in config.STATUS_BOUNDS])
    flag_from = float(dict((n, bd) for bd, n in config.STATUS_BOUNDS)["наблюдение"])
    T = len(engine_topics)

    def probs(X: np.ndarray, w: dict, bias: float) -> np.ndarray:
        z = X @ np.array([w[f] for f in F]) + bias
        return 1.0 / (1.0 + np.exp(-z))

    def fill(mr: ModeResult, d: int, hi: np.ndarray, p: np.ndarray, cols: dict) -> np.ndarray:
        """Риск дома = 1 − ∏(1 − p) по темам. Возвращает индекс лучшей пары для каждого дома (или −1)."""
        risk = 100.0 * (1.0 - np.exp(np.bincount(hi, weights=np.log1p(-np.minimum(p, 0.999999)), minlength=H)))
        best = np.full(H, -1, dtype=np.int64)
        if len(p):
            order = np.lexsort((-p, hi))
            first = np.r_[True, hi[order][1:] != hi[order][:-1]]
            best[hi[order][first]] = order[first]
        has = best >= 0
        top_p = np.zeros(H)
        top_p[has] = p[best[has]]
        mr.risk[d] = np.round(risk, 2)
        mr.top_p[d] = top_p
        mr.flag[d] = top_p >= flag_from
        mr.top_topic[d][has] = cols["topic"][best[has]]
        mr.scope[d][has] = cols["scope"][best[has]]
        order = np.lexsort((house_ids, -mr.risk[d]))
        mr.rank[d][order] = np.arange(1, H + 1)
        return best

    for d, (day, cols) in enumerate(engine.run_arrays()):
        if day.day == 1 and d > 0 and len(marks) >= config.LEARN_MIN_MARKS:
            w_learn, b_learn = learn.fit(pd.DataFrame(marks), config.START_WEIGHTS, config.BIAS)
            weights_log.append({"month": day, "mode": "learned", "weights": dict(w_learn),
                                "bias": b_learn, "n_marks": len(marks)})
        hi = cols["_pair"] // T
        X = np.column_stack([cols[f] for f in F]) if len(hi) else np.zeros((0, len(F)))
        p_fixed, p_learned = probs(X, w_fixed, b_fixed), probs(X, w_learn, b_learn)
        fill(modes["fixed"], d, hi, p_fixed, cols)
        best = fill(modes["learned"], d, hi, p_learned, cols)
        keep = (p_fixed >= KEEP_P) | (p_learned >= KEEP_P)
        if keep.any():
            kd = {k: v[keep] for k, v in cols.items() if k != "_pair"}
            kd["p_fixed"], kd["p_learned"] = p_fixed[keep], p_learned[keep]
            kf = pd.DataFrame(kd)
            kf.insert(0, "date", day)
            keep_pairs.append(kf)
        if inspector is not None and day.dayofweek == 0 and d >= 60:
            mr = modes["learned"]
            cand = np.flatnonzero(mr.flag[d])
            cand = cand[np.argsort(mr.rank[d][cand])]
            for house_id, result in inspector(d, [int(house_ids[i]) for i in cand[:200]]):
                j = best[hpos[int(house_id)]]
                m = {f: float(cols[f][j]) for f in F}
                m.update({"house_id": int(house_id), "date": day, "result": result,
                          "y": learn.RESULT_Y[result], "topic": cols["topic"][j], "source": "virtual"})
                marks.append(m)
    lap("признаки и риск по дням")

    # новые темы — 1-го и 15-го числа и на последний день
    stop = {lemma(w) for s in inputs.houses["street"].unique() for w in norm_street(s).split()}
    for s in inputs.street_aliases.get("old_name", []):
        stop |= {lemma(w) for w in norm_street(s).split()}
    district = inputs.houses.set_index("house_id")["district"]
    nt_rows = []
    for day in days:
        if day.day not in (1, 15) and day != days[-1]:
            continue
        for c in novelty.discover(appeals, day + pd.Timedelta(hours=23, minutes=59), stop):
            hs = appeals.loc[appeals["appeal_id"].isin(c.appeal_ids), "house_id"].dropna()
            ds = district.reindex(hs.astype(int)).value_counts().head(3).index.tolist()
            nt_rows.append({"as_of": day, "cluster_id": c.cluster_id, "size": len(c.appeal_ids),
                            "growth30": c.growth30, "first_seen": c.first_seen, "terms": c.terms,
                            "examples": c.examples, "districts": ds, "appeal_ids": c.appeal_ids})
    new_topics = pd.DataFrame(nt_rows, columns=["as_of", "cluster_id", "size", "growth30", "first_seen",
                                                "terms", "examples", "districts", "appeal_ids"])
    lap("новые темы")

    rules = pd.concat(engine.rules_log, ignore_index=True) if engine.rules_log else pd.DataFrame()
    return Run(
        inputs=inputs, appeals=appeals, incidents=incidents, nets=nets, net_links=net_links, days=days,
        house_ids=house_ids, pairs=pd.concat(keep_pairs, ignore_index=True), modes=modes,
        weights_log=weights_log, marks=pd.DataFrame(marks), rules=rules,
        uk_daily=pd.DataFrame(engine.uk_rows), new_topics=new_topics, base_count=base_count,
        base_rank=base_rank, timings=timings,
    )
