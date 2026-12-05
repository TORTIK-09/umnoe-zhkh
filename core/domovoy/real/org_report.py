"""Локальная страница рейтинга: python -m domovoy.real.org_report БАЗА ОТЧЁТ.html."""
import argparse
import json
import math
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd

from .base import ROOT
from .org_details import read_details
from .org_rating import GROUPS, MEASURES, apply_order_metrics, inspector_orders, metric_places, rank_companies

DATA_TAG = '<script id="uk-report" type="application/json">null</script>'


def display_name(name):
    if re.fullmatch(r"(?:ООО|АО|ТСЖ|ТСН|ЖСК|ИП)\s+[А-ЯЁ-]+\s+[А-ЯЁ-]+\s+[А-ЯЁ-]+(?:ович|евич|овна|евна|ична)\b", name, re.I):
        return "Организация с неподтверждённым названием"
    return name


def report_data(db):
    proof = json.loads(db.execute("SELECT report FROM o_proof").fetchone()[0])
    rows = pd.read_sql_query("SELECT r.*,o.name FROM o_rating r JOIN o_orgs o USING(org_id) "
                             "ORDER BY date, rank, o.name, org_id", db)
    orders = inspector_orders(db)
    refresh_ranks = orders is not None or "orders_per_house" not in rows
    snapshots = []
    monthly_ranks = {}
    metrics = [m for _, group in GROUPS for m in group]
    for day, meta in sorted(proof["snapshots"].items()):
        frame = rows[rows.date == day].set_index("org_id")
        weights = meta["weights"]
        if refresh_ranks:
            apply_order_metrics(frame, pd.Timestamp(day), orders)
            weights = rank_companies(frame)
            frame = frame.sort_values(["rank", "name"])
        legacy = not refresh_ranks and proof.get("ranking_version", 1) == 1
        places, priors = metric_places(frame, weights, legacy=legacy)
        companies = []
        reference = (pd.Timestamp(day) - pd.DateOffset(months=3)).strftime("%Y-%m-01")
        previous = monthly_ranks.get(reference, {})
        for oid, row in frame.iterrows():
            ranks = places.loc[oid].to_dict() if oid in places.index else {}
            if row.ranked and not math.isclose(sum(weights[m] * r for m, r in ranks.items()),
                                               row.score, abs_tol=1e-7):
                raise ValueError(f"Вклад показателей отличается от сохранённого балла: {day}, {oid}")
            values = {m: None if pd.isna(row[m]) else float(row[m]) for m in MEASURES if m in row}
            place = int(row["rank"]) if row.ranked else None
            companies.append(dict(id=str(oid), name=display_name(row["name"]), values=values, places=ranks,
                                  rank=place, rankChange=previous[oid] - place if oid in previous and place is not None else None,
                                  score=float(row.score) if row.ranked else None))
        monthly_ranks[day] = frame.loc[frame.ranked.eq(1), "rank"].astype(int).to_dict()
        snapshots.append(dict(date=day, referenceDate=reference if reference in monthly_ranks else None,
                              weights=weights, priors=priors, companies=companies, received=meta.get("received"),
                              sinceStart=meta.get("since_start"), assigned=meta.get("assigned")))
    return dict(version=1, details=read_details(db), window=proof["window_days"], priorHouses=proof["prior_houses"],
                metrics=metrics, snapshots=snapshots, quality=proof.get("quality"))


def export(db_path, output):
    template_path = ROOT / "web/dist/rating.html"
    if output.resolve() in (db_path.resolve(), template_path.resolve()):
        raise ValueError("Для отчёта укажите отдельный HTML-файл")
    template = template_path.read_text(encoding="utf-8")
    if template.count(DATA_TAG) != 1:
        raise ValueError("Пересоберите страницу командой npm run build:rating в папке web")
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        data = json.dumps(report_data(db), ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    # Данные остаются текстом даже при наличии HTML в названии организации.
    page = template.replace(DATA_TAG, DATA_TAG.replace(">null<", ">" + data.replace("<", "\\u003c") + "<"))
    with NamedTemporaryFile(dir=output.parent, suffix=".html", mode="w", encoding="utf-8", delete=False) as tmp:
        try:
            tmp.write(page)
            tmp.close()
            os.replace(tmp.name, output)
        finally:
            Path(tmp.name).unlink(missing_ok=True)



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    export(args.database, args.output)
