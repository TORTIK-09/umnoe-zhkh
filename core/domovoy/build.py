"""Сборка демо-набора: генерация города → конвейер → база → отчёт о качестве.

Единственный модуль вне eval, которому разрешено запускать генератор: он лишь
вызывает его как внешнюю программу и передаёт каталог дальше.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from . import config, pipeline, store
from .eval import inspector as insp
from .eval import report


def ensure_dataset(out: Path, seed: int, houses: int | None, days: int | None) -> None:
    if (out / "input" / "portal.csv").exists():
        return
    from .sim import channels, city as city_mod, world as world_mod  # noqa: WPS433

    kw = {"seed": seed}
    if houses:
        kw["n_houses"] = houses
    if days:
        kw["days"] = days
    cfg = config.SimConfig(**kw)
    c = city_mod.build_city(cfg)
    w = world_mod.simulate(c, cfg)
    channels.write_dataset(c, w, cfg, out)


def run_one(out: Path, seed: int, houses: int | None = None, days: int | None = None, save: bool = True):
    t0 = time.time()
    ensure_dataset(out, seed, houses, days)
    print(f"[{out.name}] данные готовы за {time.time() - t0:.0f} с")
    inputs_days = None
    holder: dict = {}

    def inspector(day_idx, ranked):
        return holder["i"].marks(day_idx, ranked)

    # инспектору нужны дни и дома — они известны только после загрузки, поэтому ленивая инициализация
    class Lazy:
        def __call__(self, day_idx, ranked):
            return holder["i"].marks(day_idx, ranked)

    import pandas as pd
    from .ingest.load import load_inputs  # только чтобы узнать календарь и список домов

    probe = load_inputs(out / "input")
    days_idx = pd.date_range(probe.appeals["day"].min(), probe.appeals["day"].max(), freq="D")
    house_ids = probe.houses["house_id"].sort_values().to_numpy()
    holder["i"] = insp.make(out, days_idx, house_ids, seed=seed)
    del probe
    run = pipeline.compute(out, inspector=Lazy())
    if save:
        t1 = time.time()
        store.save(run, out)
        print(f"  запись базы: {time.time() - t1:.0f} с")
    return run


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=config.DEMO_SEED)
    ap.add_argument("--out", default="data/demo")
    ap.add_argument("--houses", type=int)
    ap.add_argument("--days", type=int)
    ap.add_argument("--proof-seeds", default="", help="доп. зёрна для отчёта, через запятую")
    a = ap.parse_args()
    out = Path(a.out)
    t0 = time.time()
    run = run_one(out, a.seed, a.houses, a.days)
    parts = [report.single(run, out, a.seed)]
    for s in [int(x) for x in a.proof_seeds.split(",") if x.strip()]:
        extra = out.parent / f"seed{s}"
        r = run_one(extra, s, a.houses, a.days, save=False)
        parts.append(report.single(r, extra, s))
    proof = report.merge(parts)
    (out / "proof.json").write_text(json.dumps(proof, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Готово за {time.time() - t0:.0f} с. Отчёт: {out / 'proof.json'}")


if __name__ == "__main__":
    main()
