"""python -m domovoy.sim.cli --seed 11 --out data/demo [--houses N --days D]"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from domovoy.config import SimConfig
from domovoy.sim.channels import write_dataset
from domovoy.sim.city import build_city
from domovoy.sim.world import simulate


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Генератор города «Калининград» и обращений жителей")
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", required=True, help="каталог набора, например data/demo")
    ap.add_argument("--houses", type=int, default=1500)
    ap.add_argument("--days", type=int, default=540)
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    cfg = SimConfig(seed=args.seed, n_houses=args.houses, days=args.days)
    t0 = time.perf_counter()
    city = build_city(cfg)
    world = simulate(city, cfg)
    t1 = time.perf_counter()
    write_dataset(city, world, cfg, args.out)
    t2 = time.perf_counter()
    meta = json.loads((Path(args.out) / "truth" / "meta.json").read_text(encoding="utf-8"))
    print(f"домов: {cfg.n_houses}, дней: {cfg.days}, зерно: {cfg.seed}")
    print(f"обращений: {meta['appeals']}  по каналам: {meta['channels']}")
    print(f"событий: {len(world.events)}, дефектов: {len(world.defects)}, сценариев: {len(world.scenarios)}")
    print(f"мир: {t1 - t0:.1f} с, тексты и запись: {t2 - t1:.1f} с, всего: {t2 - t0:.1f} с -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
