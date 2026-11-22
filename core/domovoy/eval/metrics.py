"""Метрики по определениям раздела 5.9 спецификации (зафиксированы до настройки)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config

WARMUP_DAYS = 60


def load_defects(data_dir: str | Path) -> pd.DataFrame:
    p = Path(data_dir) / "truth" / "defects.json"
    df = pd.DataFrame(json.loads(p.read_text(encoding="utf-8")))
    df["onset"] = pd.to_datetime(df["onset"])
    df["fixed_at"] = pd.to_datetime(df["fixed_at"]) if "fixed_at" in df else pd.NaT
    return df


def problem_matrix(defects: pd.DataFrame, days: pd.DatetimeIndex, house_ids: np.ndarray) -> np.ndarray:
    """problem[d, h] — в доме на день d активен дефект уровня дома или подъезда."""
    D, H = len(days), len(house_ids)
    hidx = {int(h): i for i, h in enumerate(house_ids)}
    m = np.zeros((D, H), dtype=bool)
    for r in defects.itertuples(index=False):
        if r.level not in ("house", "entrance") or int(r.house_id) not in hidx:
            continue
        a = max(0, (r.onset.normalize() - days[0]).days)
        b = D if pd.isna(r.fixed_at) else min(D, (r.fixed_at.normalize() - days[0]).days + 1)
        if b > a:
            m[a:b, hidx[int(r.house_id)]] = True
    return m


def _precision(selected: np.ndarray, problem: np.ndarray, warmup: int) -> float:
    vals = []
    for d in range(warmup, selected.shape[0]):
        n = selected[d].sum()
        if n:
            vals.append((selected[d] & problem[d]).sum() / n)
    return float(np.mean(vals)) if vals else 0.0


def _first_noticed(noticed: np.ndarray, defects: pd.DataFrame, days, house_ids) -> list[int | None]:
    """Для каждого дефекта — индекс первого дня «замечен» в период активности."""
    D = len(days)
    hidx = {int(h): i for i, h in enumerate(house_ids)}
    out: list[int | None] = []
    for r in defects.itertuples(index=False):
        h = hidx.get(int(r.house_id))
        a = max(0, (r.onset.normalize() - days[0]).days)
        b = D if pd.isna(r.fixed_at) else min(D, (r.fixed_at.normalize() - days[0]).days + 1)
        if h is None or b <= a:
            out.append(None)
            continue
        hit = np.flatnonzero(noticed[a:b, h])
        out.append(int(a + hit[0]) if len(hit) else None)
    return out


def evaluate(dom_rank: np.ndarray, dom_flag: np.ndarray, base_count: np.ndarray, base_rank: np.ndarray,
             defects: pd.DataFrame, days: pd.DatetimeIndex, house_ids: np.ndarray,
             k: int = config.TOP_K, warmup: int = WARMUP_DAYS) -> dict:
    defects = defects[defects["level"].isin(["house", "entrance"])].reset_index(drop=True)
    problem = problem_matrix(defects, days, house_ids)
    onset = [(r.onset.normalize() - days[0]).days for r in defects.itertuples(index=False)]

    def approach(selected_at) -> dict:
        res = {f"p{kk}": round(_precision(selected_at(kk), problem, warmup), 4) for kk in (10, 20, 50)}
        first = _first_noticed(selected_at(k), defects, days, house_ids)
        delays = [f - o for f, o in zip(first, onset) if f is not None]
        res["recall"] = round(len(delays) / max(1, len(first)), 4)
        res["median_delay_days"] = float(np.median(delays)) if delays else None
        res["_first"] = first
        return res

    dom = approach(lambda kk: (dom_rank <= kk) & dom_flag)
    btop = approach(lambda kk: (base_rank <= kk) & (base_count > 0))
    bthr = approach(lambda kk: base_count >= config.BASELINE_THRESHOLD)

    leads, never_base, never_dom = [], 0, 0
    for fd, fb in zip(dom["_first"], btop["_first"]):
        if fd is not None and fb is not None:
            leads.append(fb - fd)
        elif fd is not None:
            never_base += 1
        elif fb is not None:
            never_dom += 1
    buckets = [("подсчёт раньше", -10**6, -1), ("0–6 дн.", 0, 6), ("1–2 нед.", 7, 14), ("2–4 нед.", 15, 28),
               ("1–2 мес.", 29, 60), ("больше 2 мес.", 61, 10**6)]
    hist = [{"bucket": name, "count": int(sum(lo <= v <= hi for v in leads))} for name, lo, hi in buckets]

    timeline = []
    sel_d = (dom_rank <= k) & dom_flag
    sel_b = (base_rank <= k) & (base_count > 0)
    for d in range(warmup, len(days), 7):
        w = slice(d, min(len(days), d + 7))
        timeline.append({
            "date": days[d].date().isoformat(),
            "domovoy_p20": round(_precision(sel_d[w], problem[w], 0), 4),
            "baseline_p20": round(_precision(sel_b[w], problem[w], 0), 4),
        })
    first = {"domovoy": dom.pop("_first"), "baseline_top": btop.pop("_first"),
             "baseline_threshold": bthr.pop("_first")}
    return {
        "metrics": {"domovoy": dom, "baseline_top": btop, "baseline_threshold": bthr},
        "lead": {"median_days": float(np.median(leads)) if leads else None, "histogram": hist,
                 "baseline_never": never_base, "domovoy_never": never_dom, "compared": len(leads)},
        "timeline": timeline,
        "first": first,
        "defects": defects,
    }


def monthly_precision(dom_rank, dom_flag, problem, days, k: int = config.TOP_K) -> dict[str, float]:
    sel = (dom_rank <= k) & dom_flag
    months = days.strftime("%Y-%m")
    out = {}
    for m in pd.unique(months):
        idx = np.flatnonzero(months == m)
        out[m] = round(_precision(sel[idx], problem[idx], 0), 4)
    return out


def queue_compare(run, defects: pd.DataFrame, visits: int = config.TOP_K, revisit_days: int = 60,
                  warmup: int = WARMUP_DAYS) -> dict:
    """Рабочая очередь инспекции: раз в неделю проверяются первые N домов, ещё не проверенных
    за последние 60 дней. Так список используется на практике; посчитано одинаково для обоих подходов.

    Добавлено после первого прогона: в исходной метрике «первые 20 на каждый день» одни и те же
    уже известные дома держат верх списка, и до остальных очередь не доходит ни у одного подхода.
    """
    defects = defects[defects["level"].isin(["house", "entrance"])].reset_index(drop=True)
    days, hids = run.days, run.house_ids
    D, H = len(days), len(hids)
    problem = problem_matrix(defects, days, hids)
    hidx = {int(h): i for i, h in enumerate(hids)}
    lm = run.modes["learned"]

    def simulate(order_of_day) -> tuple[np.ndarray, int, int]:
        first = np.full(H, -1, dtype=np.int64)     # день последнего визита
        visited_at: list[tuple[int, int]] = []
        last = np.full(H, -10**6, dtype=np.int64)
        n, hits = 0, 0
        for d in range(warmup, D):
            if days[d].dayofweek != 0:
                continue
            taken = 0
            for h in order_of_day(d):
                if taken >= visits:
                    break
                if d - last[h] < revisit_days:
                    continue
                last[h] = d
                taken += 1
                n += 1
                hits += int(problem[d, h])
                visited_at.append((d, int(h)))
        return visited_at, n, hits

    def dom_order(d):
        cand = np.flatnonzero(lm.risk[d] > 0)          # тот же бюджет выездов, что и у подсчёта
        return cand[np.argsort(lm.rank[d][cand])]

    def base_order(d):
        cand = np.flatnonzero(run.base_count[d] > 0)
        return cand[np.argsort(run.base_rank[d][cand])]

    def per_defect(visited_at) -> list[int | None]:
        by_house: dict[int, list[int]] = {}
        for d, h in visited_at:
            by_house.setdefault(h, []).append(d)
        out = []
        for r in defects.itertuples(index=False):
            h = hidx.get(int(r.house_id))
            a = max(0, (r.onset.normalize() - days[0]).days)
            b = D if pd.isna(r.fixed_at) else min(D, (r.fixed_at.normalize() - days[0]).days + 1)
            got = [d for d in by_house.get(h, []) if a <= d < b]
            out.append(min(got) if got else None)
        return out

    onset = [max(0, (r.onset.normalize() - days[0]).days) for r in defects.itertuples(index=False)]
    res = {}
    firsts = {}
    for name, order in (("domovoy", dom_order), ("baseline", base_order)):
        va, n, hits = simulate(order)
        f = per_defect(va)
        firsts[name] = f
        delays = [x - max(o, warmup) for x, o in zip(f, onset) if x is not None]
        res[name] = {"visits": n, "precision": round(hits / max(1, n), 4),
                     "recall": round(len(delays) / max(1, len(f)), 4),
                     "median_delay_days": float(np.median(delays)) if delays else None}
    leads, nb, nd = [], 0, 0
    for fd, fb in zip(firsts["domovoy"], firsts["baseline"]):
        if fd is not None and fb is not None:
            leads.append(fb - fd)
        elif fd is not None:
            nb += 1
        elif fb is not None:
            nd += 1
    res.update({"visits_per_week": visits, "lead_median_days": float(np.median(leads)) if leads else None,
                "lead_mean_days": round(float(np.mean(leads)), 1) if leads else None,
                "earlier_share": round(float(np.mean([v > 0 for v in leads])), 4) if leads else None,
                "compared": len(leads), "baseline_never": nb, "domovoy_never": nd})
    return res


def alarm_compare(run, defects: pd.DataFrame, mode: str = "learned", warmup: int = WARMUP_DAYS) -> dict:
    """Сравнение «сигналов тревоги» без ограничения на длину списка.

    Домовой: дом получил статус «риск» и выше. Подсчёт: за 30 дней набралось N жалоб.
    N подбирается так, чтобы подсчёт поднимал в среднем столько же домов в день, сколько Домовой, —
    иначе сравнивать скорость нечестно (кто чаще тревожится, тот всегда раньше).
    Дополнительно приводится привычный порог N = 10.
    """
    defects = defects[defects["level"].isin(["house", "entrance"])].reset_index(drop=True)
    days, hids = run.days, run.house_ids
    problem = problem_matrix(defects, days, hids)
    dom = run.modes[mode].flag
    onset = [max(0, (r.onset.normalize() - days[0]).days) for r in defects.itertuples(index=False)]

    def stats(alarm: np.ndarray) -> dict:
        a = alarm[warmup:]
        first = _first_noticed(alarm, defects, days, hids)
        delays = [f - o for f, o in zip(first, onset) if f is not None]
        return {"houses_per_day": round(float(a.sum(axis=1).mean()), 1),
                "precision": round(float((a & problem[warmup:]).sum() / max(1, a.sum())), 4),
                "recall": round(len(delays) / max(1, len(first)), 4),
                "median_delay_days": float(np.median(delays)) if delays else None, "_first": first}

    d = stats(dom)
    target = d["houses_per_day"]
    best_n, best_gap = 1, 1e9
    for n in range(1, 40):
        gap = abs((run.base_count[warmup:] >= n).sum(axis=1).mean() - target)
        if gap < best_gap:
            best_n, best_gap = n, gap
    same = stats(run.base_count >= best_n)
    ten = stats(run.base_count >= config.BASELINE_THRESHOLD)

    def lead(a, b) -> dict:
        leads = [fb - fd for fd, fb in zip(a["_first"], b["_first"]) if fd is not None and fb is not None]
        return {"median_days": float(np.median(leads)) if leads else None,
                "earlier_share": round(float(np.mean([v > 0 for v in leads])), 4) if leads else None,
                "compared": len(leads),
                "baseline_never": sum(fd is not None and fb is None for fd, fb in zip(a["_first"], b["_first"])),
                "domovoy_never": sum(fd is None and fb is not None for fd, fb in zip(a["_first"], b["_first"]))}

    out = {"domovoy": d, "baseline_same_volume": dict(same, threshold=best_n),
           "baseline_threshold": dict(ten, threshold=config.BASELINE_THRESHOLD),
           "lead_same_volume": lead(d, same), "lead_threshold": lead(d, ten)}
    for k in ("domovoy", "baseline_same_volume", "baseline_threshold"):
        out[k].pop("_first")
    return out
