"""Сборка только спеки 3 из исходных наборов, без расчёта очереди проверок."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import pandas as pd

from . import base, org_rating, orgs


def _from_source(output, source, datasets):
    output = Path(output)
    output.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(output, uri=True)) as db, db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name GLOB 'r_*' OR name='appeals'").fetchone():
            raise ValueError("Для отдельного рейтинга укажите файл, отличный от базы города")
        db.execute("ATTACH DATABASE ? AS inputs", [source])
        db.execute("BEGIN")
        directory = orgs.build_directory(db)
        return org_rating.build_rating(db, directory, datasets)


def build(output, datasets=base.DATASETS, city=None):
    """Обновление всех производных таблиц одной транзакцией; исходные тексты не копируются в результат."""
    if city is not None:
        source = Path(city).resolve().as_uri() + "?mode=ro"
        return _from_source(output, source, datasets)
    real = base.load(datasets)
    source = f"file:org-input-{uuid4().hex}?mode=memory&cache=shared"
    with closing(sqlite3.connect(source, uri=True)) as raw:
        appeals = real.appeals.assign(date=real.appeals.date.dt.strftime("%Y-%m-%d"))
        for table, records in (("r_appeals", appeals), ("r_houses", real.houses),
                               ("r_groups", pd.DataFrame(real.groups)), ("r_protocols", real.protocols),
                               ("r_protocol_houses", real.protocol_houses)):
            records.to_sql(table, raw, index=False)
        return _from_source(output, source, datasets)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="data/spec03/uk-rating.sqlite3", type=Path)
    parser.add_argument("--datasets", default=base.DATASETS, type=Path)
    parser.add_argument("--city", type=Path, help="Существующая база города с рассчитанным риском")
    args = parser.parse_args()
    build(args.out, args.datasets, args.city)
