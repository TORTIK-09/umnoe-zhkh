"""Сборка настоящего города: наборы данных → входные файлы конвейера → расчёт → база.

    python -m domovoy.real.build --out data/real

Чего в наборах нет и что подставлено условно: число квартир и подъездов, год постройки, погода,
общие сети. Поэтому норма жалоб считается «на дом», а не «на квартиру».
"""
from __future__ import annotations

import argparse
import sqlite3
from contextlib import closing
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text

from .. import pipeline, store
from . import base
from . import answers as answers_mod
from . import base, org_rating, orgs

CITY = "Калининградская область"
APARTMENTS = 40          # условное число квартир: настоящего в данных нет
RISK_FROM = "2025-01-01"  # риск считается с этой даты: раньше обращений мало; более ранние — история


def write_inputs(real: base.Real, out: Path) -> None:
    d = out / "input"
    d.mkdir(parents=True, exist_ok=True)
    h = real.houses
    uk_codes, uk_names = pd.factorize(h["uk_name"])
    pd.DataFrame({"uk_id": np.arange(1, len(uk_names) + 1), "name": uk_names}).to_csv(d / "uks.csv", index=False)
    pd.DataFrame({
        "house_id": h["house_id"], "district": h["district"], "street": h["street"], "number": h["number"],
        "korpus": h["korpus"], "address": h["address"], "x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0,
        "year": 1980, "series": "нет данных", "floors": 0, "entrances": 1, "apartments": APARTMENTS,
        "roof": "", "elevator": 0, "gas": 0, "uk_id": uk_codes + 1,
        "heat_node": "", "water_section": "", "appeals_total": h["appeals_total"],
    }).to_csv(d / "houses.csv", index=False)
    # у каждого дома своя «сеть»: общих тепловых и водных узлов в данных нет, сетевые аварии не ищем
    pd.DataFrame({"house_id": h["house_id"], "heat_node": "Д" + h["house_id"].astype(str),
                  "water_section": "Д" + h["house_id"].astype(str)}).to_csv(d / "networks.csv", index=False)
    a = real.appeals
    days = pd.date_range(a["date"].min(), a["date"].max(), freq="D")
    pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "temp": 5.0, "precip": 0.0}).to_csv(d / "weather.csv", index=False)
    pd.DataFrame(columns=["street", "old_name"]).to_csv(d / "street_aliases.csv", index=False)
    pd.DataFrame({
        "id": a["appeal_id"], "channel": "portal", "created_at": a["date"].dt.strftime("%Y-%m-%dT00:00:00"),
        "text": a["description"], "address": a["address_raw"], "house_id": a["house_id"],
        "person": a["person_id"], "category": a["topic_hint"].map(base.category_name),
        "answer": a["answer"], "subject": a["subject"], "subsubject": a["subsubject"], "agency": a["agency"],
        "municipality": a["municipality"], "group_code": a["group_code"], "voice30": a["voice_id"],
        "person_id": a["person_id"], "src_row": a["src_row"],
    }).to_csv(d / "resolved.csv", index=False)


def write_shared(real: base.Real, out: Path) -> None:
    """Общие таблицы настоящих данных — основа для очереди проверок, контроля ответов и рейтинга компаний."""
    eng = create_engine(store.db_url(out))
    real.persons.to_sql("r_persons", eng, index=False, if_exists="replace")
    real.protocols.to_sql("r_protocols", eng, index=False, if_exists="replace")
    real.protocol_houses.to_sql("r_protocol_houses", eng, index=False, if_exists="replace")
    pd.DataFrame(real.groups).to_sql("r_groups", eng, index=False, if_exists="replace")
    with eng.begin() as con:
        for stmt in (
            "DROP VIEW IF EXISTS r_appeals",
            "CREATE VIEW r_appeals AS SELECT appeal_id, CAST(src_row AS INTEGER) AS src_row, day AS date, "
            "municipality, agency, subject, subsubject, group_code, house_id, raw_address AS address_raw, "
            "CAST(person_id AS INTEGER) AS person_id, CAST(voice30 AS INTEGER) AS voice_id, "
            "text AS description, answer FROM appeals",
            "DROP VIEW IF EXISTS r_houses",
            "CREATE VIEW r_houses AS SELECT house_id, district AS municipality, street, number, korpus, address, "
            "appeals_total, uk_id, uk_name FROM houses",
            "CREATE INDEX IF NOT EXISTS ix_rph_house ON r_protocol_houses(house_id)",
            "CREATE INDEX IF NOT EXISTS ix_rph_protocol ON r_protocol_houses(protocol_id)",
        ):
            con.execute(text(stmt))
    eng.dispose()


def build(out: str | Path = "data/real", datasets: str | Path = base.DATASETS, log=print) -> None:
    out = Path(out)
    t0 = time.time()
    real = base.load(Path(datasets))
    write_inputs(real, out)
    log(f"[{out.name}] наборы прочитаны за {time.time() - t0:.0f} с: обращений {len(real.appeals)}, "
        f"домов {len(real.houses)}, протоколов {len(real.protocols)}")
    run = pipeline.compute(out, log=log, start=RISK_FROM)
    t1 = time.time()
    store.save(run, out, sparse=True, meta_extra={
        "city": CITY, "kind": "real", "has_map": False,
        "protocols": int(len(real.protocols)),
        "notes": ["Число квартир в домах неизвестно: норма считается на дом.",
                  "Дат ответов и закрытия обращений в данных нет."],
    })
    write_shared(real, out)
    # Дополнительные части считаются после основной базы; ошибка в них не должна губить час расчёта
    try:
        write_answers(real, out, log)
    except Exception as e:                                   # noqa: BLE001
        log(f"  контроль ответов НЕ посчитан: {e!r}")
    try:
        with closing(sqlite3.connect(out / "domovoy.db")) as db, db:
            db.execute("BEGIN")
            directory = orgs.build_directory(db)
            org_rating.build_rating(db, directory, datasets)
        log(f"  справочник: организаций {directory['organizations']}, домов с привязкой {directory['houses']}")
    except Exception as e:                                   # noqa: BLE001
        log(f"  справочник и рейтинг компаний НЕ посчитаны: {e!r}")
    log(f"  запись базы: {time.time() - t1:.0f} с. Всего {time.time() - t0:.0f} с")


def write_answers(real: base.Real, out: Path, log=print) -> None:
    """Разбор ответов ведомств и запись таблиц a_outcomes, a_cases, a_proof в базу."""
    from sqlalchemy import create_engine

    eng = create_engine(store.db_url(out))

    a = real.appeals[["appeal_id", "date", "house_id", "group_code", "person_id",
                      "voice_id", "answer", "agency"]].copy()

    outcomes = answers_mod.parse_answers(a)

    # склеить исходы с данными обращения для поиска случаев
    m = a.merge(outcomes, on="appeal_id", how="left")
    m["serial"] = m["person_id"].map(
        real.persons.set_index("person_id")["serial"]).fillna(0).astype(int)
    m["outcome"] = m["outcome"].fillna("explain")
    m["due_date"] = m["due_date"].where(m["due_date"].notna(), None)

    proof = answers_mod.build_answers(m, eng)
    eng.dispose()

    log(f"  ответов разобрано: {proof['outcomes_parsed']}, случаев найдено: {proof['cases_found']}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/real")
    ap.add_argument("--datasets", default=str(base.DATASETS))
    a = ap.parse_args()
    build(a.out, a.datasets)


if __name__ == "__main__":
    main()
