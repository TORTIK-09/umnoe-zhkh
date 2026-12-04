"""Отчёт о качестве по одному зерну и объединение отчётов по нескольким зёрнам."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

from .. import config
from . import metrics, traps


def _text_quality(run, data_dir: Path) -> dict:
    truth = pd.read_csv(Path(data_dir) / "truth" / "appeals.csv")
    m = run.appeals.merge(truth, on="source_key", suffixes=("", "_t"))
    known = m[m["topic_t"].isin(run.appeals["topic"].unique()) | m["topic_t"].isin(config.TOPIC_SEVERITY)]
    held = known[known["heldout"].astype(bool)]
    res = m[m["house_id_t"].notna()]
    resolved = res[res["house_id"].notna()]
    dup = m[m["kind"] == "duplicate"]
    orig = m.drop_duplicates("raw_id").set_index("raw_id")["voice_id"]
    same = dup["voice_id"].to_numpy() == orig.reindex(dup["duplicate_of_t"]).to_numpy()
    linked = m[m["incident_id"].notna() & m["event_id"].notna()]
    purity = linked.groupby("incident_id")["event_id"].agg(lambda s: s.value_counts(normalize=True).iloc[0])
    w = linked.groupby("incident_id").size()
    # качество на новых формулировках по месяцам после их появления
    curve = []
    if len(held):
        first = held["registered_at"].min().normalize()
        for i in range(0, 6):
            part = held[(held["registered_at"] >= first + pd.Timedelta(days=30 * i))
                        & (held["registered_at"] < first + pd.Timedelta(days=30 * (i + 1)))]
            if len(part) >= 30:
                curve.append({"month": i + 1, "accuracy": round(float((part["topic"] == part["topic_t"]).mean()), 4)})
    return {
        "f1_all": round(float(f1_score(known["topic_t"], known["topic"], average="macro")), 4),
        "f1_heldout": round(float(f1_score(held["topic_t"], held["topic"], average="macro")), 4) if len(held) else None,
        "accuracy_all": round(float((known["topic"] == known["topic_t"]).mean()), 4),
        "accuracy_heldout": round(float((held["topic"] == held["topic_t"]).mean()), 4) if len(held) else None,
        "address_match": round(float((resolved["house_id"].astype(float) == resolved["house_id_t"]).mean()), 4),
        "address_resolved": round(float(res["house_id"].notna().mean()), 4),
        "dedup_precision": round(float(same.mean()), 4) if len(dup) else None,
        "incident_purity": round(float((purity * w).sum() / w.sum()), 4) if len(w) else None,
        "heldout_curve": curve,
    }


def single(run, data_dir: str | Path, seed: int) -> dict:
    data_dir = Path(data_dir)
    defects = metrics.load_defects(data_dir)
    days, hids = run.days, run.house_ids
    lm, fm = run.modes["learned"], run.modes["fixed"]
    ev = metrics.evaluate(lm.rank, lm.flag, run.base_count, run.base_rank, defects, days, hids)
    ev_fixed = metrics.evaluate(fm.rank, fm.flag, run.base_count, run.base_rank, defects, days, hids)
    problem = metrics.problem_matrix(defects[defects["level"].isin(["house", "entrance"])], days, hids)
    mf = metrics.monthly_precision(fm.rank, fm.flag, problem, days)
    ml = metrics.monthly_precision(lm.rank, lm.flag, problem, days)
    queue = metrics.queue_compare(run, defects) if hasattr(metrics, "queue_compare") else None
    return {
        "seed": seed, "k": config.TOP_K, "metrics": ev["metrics"], "metrics_fixed": ev_fixed["metrics"]["domovoy"],
        "lead": ev["lead"], "timeline": ev["timeline"], "queue": queue,
        "alarm": metrics.alarm_compare(run, defects),
        "traps": traps.check(run, data_dir), "text": _text_quality(run, data_dir),
        "learning_curve": [{"month": m, "fixed_p20": mf[m], "learned_p20": ml[m]} for m in mf][2:],
        "n_defects": int(len(defects)), "n_houses": int(len(hids)), "n_appeals": int(len(run.appeals)),
    }


def _avg(dicts: list[dict]) -> dict:
    out = {}
    for key in dicts[0]:
        vals = [d[key] for d in dicts if d.get(key) is not None]
        if not vals:
            out[key] = None
        elif isinstance(vals[0], dict):
            out[key] = _avg(vals)
        elif isinstance(vals[0], (int, float)) and not isinstance(vals[0], bool):
            out[key] = round(float(np.mean(vals)), 4)
        else:
            out[key] = vals[0]
    return out


def merge(parts: list[dict]) -> dict:
    """Числа усредняются по зёрнам; ловушки суммируются по случаям; графики — с первого (демо) зерна."""
    first = parts[0]
    if len(parts) > 1:           # первое зерно — демо, его открывали при разработке
        parts = parts[1:]
    trap_rows: dict[str, dict] = {}
    for p in parts:
        for t in p["traps"]:
            r = trap_rows.setdefault(t["id"], dict(t, n=0, n_ok=0))
            r["n"] += t["n"]
            r["n_ok"] += t["n_ok"]
    traps_out = []
    for r in trap_rows.values():
        r["passed"] = bool(r["n_ok"] / max(1, r["n"]) >= 0.7)
        if len(parts) > 1 or r["n"] > 1:
            r["detail"] = f"пройдено {r['n_ok']} из {r['n']} случаев"
        traps_out.append(r)
    hist: dict[str, int] = {}
    for p in parts:
        for h in p["lead"]["histogram"]:
            hist[h["bucket"]] = hist.get(h["bucket"], 0) + h["count"]
    lead = _avg([{k: v for k, v in p["lead"].items() if k != "histogram"} for p in parts])
    # как и в остальных блоках — среднее на один город
    lead["histogram"] = [{"bucket": b, "count": round(c / len(parts), 1)} for b, c in hist.items()]
    text = _avg([{k: v for k, v in p["text"].items() if k != "heldout_curve"} for p in parts])
    text["heldout_curve"] = first["text"]["heldout_curve"]
    return {
        "seeds": [p["seed"] for p in parts], "k": first["k"],
        "metrics": _avg([p["metrics"] for p in parts]),
        "metrics_fixed": _avg([p["metrics_fixed"] for p in parts]),
        "lead": lead, "queue": _avg([p["queue"] for p in parts]) if first.get("queue") else None,
        "alarm": _avg([p["alarm"] for p in parts]),
        "traps": sorted(traps_out, key=lambda t: (t["step"], t["id"])), "text": text,
        "learning_curve": first["learning_curve"], "timeline": first["timeline"],
        "totals": {"defects": int(sum(p["n_defects"] for p in parts)), "cities": len(parts),
                   "defects_per_city": round(sum(p["n_defects"] for p in parts) / len(parts), 1),
                   "houses": first["n_houses"],
                   "appeals": int(sum(p["n_appeals"] for p in parts))},
        "demo_seed": first["seed"],
    }
