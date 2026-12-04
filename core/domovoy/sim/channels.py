"""Запись набора данных: 5 каналов обращений, справочники и скрытая правда."""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from domovoy.config import CITY_NAME, SimConfig
from domovoy.sim.city import City, Rand
from domovoy.sim.text import RenderedText, TextEnv, email_subject, render
from domovoy.sim.world import NEW_TOPIC, World
from domovoy.topics import TOPIC_NAMES

EPOCH = datetime(1970, 1, 1)

# что житель по ошибке выбирает на портале вместо верной категории
CONFUSION = {
    "heating": ("hot_water", "other", "facade"), "hot_water": ("cold_water", "heating", "other"),
    "cold_water": ("hot_water", "sewer", "other"), "sewer": ("cold_water", "other", "pests"),
    "roof": ("facade", "other", "entrance"), "elevator": ("entrance", "other", "electric"),
    "electric": ("entrance", "other", "elevator"), "gas": ("other", "heating", "entrance"),
    "entrance": ("yard", "other", "facade"), "yard": ("entrance", "other", "pests"),
    "facade": ("roof", "entrance", "other"), "pests": ("yard", "entrance", "other"),
    "neighbors": ("other", "entrance", "yard"), "billing": ("other", "heating", "hot_water"),
    "other": ("billing", "entrance", "yard"),
}

# собственные категории журналов УК — три разных «системы»
UK_SCHEMES = (
    {"heating": "Отопление", "hot_water": "ГВС", "cold_water": "ХВС", "sewer": "Канализация", "roof": "Кровля",
     "elevator": "Лифты", "electric": "Электрика", "gas": "ВДГО", "entrance": "Содержание МОП",
     "yard": "Придомовая территория", "facade": "Конструктив", "pests": "Дератизация/дезинсекция",
     "neighbors": "Жалобы на жильцов", "billing": "Начисления", "other": "Прочее", NEW_TOPIC: "Содержание МОП"},
    {"heating": "Теплоснабжение", "hot_water": "Сантехника", "cold_water": "Сантехника", "sewer": "Сантехника",
     "roof": "Кровельные работы", "elevator": "Лифтовое хозяйство", "electric": "Электромонтажные работы",
     "gas": "Газ", "entrance": "Уборка и содержание", "yard": "Благоустройство",
     "facade": "Общестроительные работы", "pests": "Санобработка", "neighbors": "Обращения граждан",
     "billing": "Бухгалтерия", "other": "Иное", NEW_TOPIC: "Иное"},
    {"heating": "ЦО", "hot_water": "ВС", "cold_water": "ВС", "sewer": "КНС", "roof": "КРОВЛЯ", "elevator": "ЛИФТ",
     "electric": "ЭЛ", "gas": "ГАЗ", "entrance": "МОП", "yard": "ДВОР", "facade": "ФАСАД", "pests": "САНЭПИД",
     "neighbors": "ЖИЛЬЦЫ", "billing": "РАСЧЁТЫ", "other": "РАЗНОЕ", NEW_TOPIC: "РАЗНОЕ"},
)
UK_MILD = ("Консультация", "Прочее", "Текущее содержание", "Плановый осмотр", "Информирование")
UK_SERIOUS = frozenset(["roof", "facade", "electric", "sewer", "gas", "heating", "elevator"])
RESULT_DONE = ("Выполнено", "Работы выполнены", "Устранено", "Заявка выполнена, замечаний нет",
               "Неисправность устранена", "Выполнено, акт подписан", "Передано подрядчику, выполнено")
RESULT_FORMAL = ("Выполнено", "Нарушений не выявлено", "Жителю дан ответ", "Включено в план работ",
                 "Заявка закрыта", "Даны разъяснения", "Обследование проведено, замечаний нет",
                 "Работы запланированы на следующий квартал")
RESULT_OPEN = ("", "В работе", "Передано мастеру", "Ожидает материалов", "Назначен исполнитель")
RESULT_INFO = ("Дан ответ", "Даны разъяснения", "Принято к сведению", "Жителю дан ответ")


def _fmt_phone(phone: str, R: Rand) -> str:
    d = phone[1:]
    x = R.u()
    if x < 0.3:
        return f"+7 {d[:3]} {d[3:6]}-{d[6:8]}-{d[8:]}"
    if x < 0.55:
        return f"8{d}"
    if x < 0.75:
        return f"+7({d[:3]}){d[3:]}"
    if x < 0.9:
        return f"8-{d[:3]}-{d[3:6]}-{d[6:8]}-{d[8:]}"
    return f"+7{d}"


def _fmt_fio(fio: str, R: Rand) -> str:
    s, n, p = fio.split()
    x = R.u()
    if x < 0.5:
        return fio
    if x < 0.7:
        return f"{s} {n[0]}.{p[0]}."
    if x < 0.85:
        return f"{s} {n}"
    if x < 0.93:
        return fio.upper()
    return f"{n} {s}"


def _write_csv(path: Path, header: list[str], rows: list) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _df_csv(df: pd.DataFrame, path: Path) -> None:
    df.to_csv(path, index=False, encoding="utf-8", lineterminator="\n")


def _iso(ts) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%S")


def write_dataset(city: City, world: World, cfg: SimConfig, out_dir) -> None:
    out = Path(out_dir)
    inp, truth = out / "input", out / "truth"
    inp.mkdir(parents=True, exist_ok=True)
    truth.mkdir(parents=True, exist_ok=True)
    R = Rand([cfg.seed, 303])

    env = TextEnv(
        heldout_from=world.meta["heldout_from"],
        street_type=dict(zip(city.streets["street"], city.streets["type"])),
        old_names=dict(zip(city.street_aliases["street"], city.street_aliases["old_name"])),
    )
    houses = {h.house_id: h for h in city.houses.itertuples(index=False)}
    people = {p.person_id: p for p in world.people.itertuples(index=False)}
    end_ts = datetime(cfg.start.year, cfg.start.month, cfg.start.day) + pd.Timedelta(days=cfg.days)
    q_of = dict(zip(city.uks["uk_id"], city.uks["quality"]))
    final_uk = dict(zip(city.houses["house_id"], city.houses["uk_id"]))
    changes: dict[int, list] = {}
    for row in world.uk_history.itertuples(index=False):
        changes.setdefault(row.house_id, []).append((row.from_date, row.uk_id))
    changes = {h: v for h, v in changes.items() if len(v) > 1}
    formal_events = set(world.events.loc[~world.events["fixed_properly"], "event_id"].tolist())

    def uk_at(house_id: int, day) -> int:
        hist = changes.get(house_id)
        if hist is None:
            return final_uk[house_id]
        current = hist[0][1]
        for from_date, uk_id in hist:
            if from_date <= day:
                current = uk_id
        return current

    portal, dispatch, email, social, journal, truth_rows = [], [], [], [], [], []
    rendered: dict[int, RenderedText] = {}
    rendered_ch: dict[int, str] = {}
    groups: dict[int, RenderedText] = {}
    uk_seq: dict[int, int] = {}
    n_typos = 0

    raw = world.raw_appeals
    cols = {c: raw[c].tolist() for c in ("event_id", "duplicate_of", "extra_topic")}
    closed_list = [None if pd.isna(x) else x.to_pydatetime() for x in raw["closed_at"]]
    reg_list = raw["registered_at"].dt.to_pydatetime().tolist()

    for i, row in enumerate(raw.itertuples(index=False)):
        person = people[row.person_id]
        house = houses[row.house_id]
        reg = reg_list[i]
        closed = closed_list[i]
        dup_of = cols["duplicate_of"][i]
        dup_of = None if pd.isna(dup_of) else int(dup_of)
        event_id = cols["event_id"][i]
        event_id = None if pd.isna(event_id) else int(event_id)
        extra_topic = cols["extra_topic"][i]
        channel = row.channel

        if row.kind == "collective":
            base = groups.get(row.text_group)
            if base is None:
                base = groups[row.text_group] = render(row, person, house, R, env)
            body = base.text
            if channel == "email":
                body = f"{body}\n{person.fio}, кв. {row.apartment}"
                rt = RenderedText(body, base.address_text, base.heldout, False, base.core, True, False)
            else:
                addr = house.address if R.chance(0.6) else render(row, person, house, R, env).address_text
                rt = RenderedText(body, addr, base.heldout, False, base.core, True, False)
        else:
            base = rendered.get(dup_of) if dup_of is not None else None
            base_ch = rendered_ch.get(dup_of)
            if (base is not None and channel not in ("dispatch", "uk_journal")
                    and base_ch in ("portal", "email", "social") and R.chance(0.45)):
                # копипаст того же текста в другой канал
                rt = render(row, person, house, R, env, base)
                if channel == "portal":
                    rt = RenderedText(base.text, rt.address_text, base.heldout, base.typos, base.core,
                                      rt.has_number, rt.old_street)
                elif base_ch == "portal":
                    line = f"\n{rt.address_text}" if rt.address_text else ""
                    rt = RenderedText(base.text + line, rt.address_text, base.heldout, base.typos, base.core,
                                      rt.has_number, rt.old_street)
                else:
                    rt = RenderedText(base.text, base.address_text, base.heldout, base.typos, base.core,
                                      base.has_number, base.old_street)
            else:
                rt = render(row, person, house, R, env, base)
        rendered[row.raw_id] = rt
        rendered_ch[row.raw_id] = channel
        n_typos += rt.typos

        if channel == "portal":
            key_id = str(500000 + len(portal) + 1)
            topic = extra_topic if (isinstance(extra_topic, str) and R.chance(0.3)) else row.topic
            if topic == NEW_TOPIC:
                cat = R.weighted(["other", "entrance", "electric", "billing"], [0.70, 0.15, 0.08, 0.07])
            elif R.chance(0.25) and not row.clean:
                cat = R.choice(CONFUSION[topic])
            else:
                cat = topic
            status = "Закрыто" if closed is not None else ("Новое" if (end_ts - reg).days < 2 else "В работе")
            if closed is not None and R.chance(0.15):
                status = "Решено"
            portal.append((
                key_id, _iso(reg), TOPIC_NAMES[cat], rt.address_text,
                row.apartment if R.chance(0.93) else "",
                _fmt_fio(person.fio, R) if R.chance(0.9) else "",
                _fmt_phone(person.phone, R) if R.chance(0.7) else "",
                person.email if R.chance(0.45) else "",
                rt.text, status, _iso(closed) if closed is not None else "",
            ))
        elif channel == "dispatch":
            key_id = f"T-{len(dispatch) + 1:06d}"
            state = R.choice(["выполнена", "закрыта", "выполнена"]) if closed is not None else R.choice(["в работе", "принята"])
            dispatch.append((
                key_id, reg.strftime("%d.%m.%Y %H:%M"), rt.address_text,
                row.apartment if R.chance(0.9) else "",
                _fmt_phone(person.phone, R) if R.chance(0.85) else "",
                rt.text, state, closed.strftime("%d.%m.%Y %H:%M") if closed is not None else "",
            ))
        elif channel == "email":
            key_id = f"<{len(email) + 1:06d}.{row.person_id:05d}@mx.novorech.example>"
            s, n, _p = person.fio.split()
            email.append({
                "message_id": key_id, "date": _iso(reg),
                "from_name": R.choice([f"{n} {s}", person.fio, f"{s} {n}", n]),
                "from_email": person.email, "subject": email_subject(row, rt, R), "body": rt.text,
            })
        elif channel == "social":
            key_id = str(7000000 + (len(social) + 1) * 7)
            social.append({"post_id": int(key_id), "ts": int((reg - EPOCH).total_seconds()),
                           "handle": person.handle, "text": rt.text})
        else:
            day = reg.date()
            uk_id = uk_at(row.house_id, day)
            uk_seq[uk_id] = uk_seq.get(uk_id, 0) + 1
            key_id = f"{uk_id:02d}-{uk_seq[uk_id]:05d}"
            scheme = UK_SCHEMES[uk_id % 3]
            cat = scheme[row.topic]
            bad = q_of[uk_id] < 0.4
            if bad and row.topic in UK_SERIOUS and R.chance(0.6):
                cat = R.choice(UK_MILD)
            elif R.chance(0.06):
                cat = scheme["other"]
            if row.kind in ("thanks", "question", "neighbors"):
                result = R.choice(RESULT_INFO) if closed is not None else ""
            elif closed is None:
                result = R.choice(RESULT_OPEN)
            elif event_id in formal_events:
                result = R.choice(RESULT_FORMAL)
            else:
                result = R.choice(RESULT_DONE)
            journal.append((
                uk_id, key_id, day.isoformat(), row.house_id, row.apartment if R.chance(0.95) else "",
                cat, rt.text, row.event_date.isoformat() if row.backdated else day.isoformat(),
                closed.date().isoformat() if closed is not None else "", result,
            ))

        truth_rows.append((
            f"{channel}:{key_id}", row.raw_id, row.house_id, row.person_id,
            "" if event_id is None else event_id, row.topic, row.subtopic,
            extra_topic if isinstance(extra_topic, str) else "", row.kind, rt.heldout,
            "" if dup_of is None else dup_of,
        ))

    # ---- входные данные ---------------------------------------------------
    _write_csv(inp / "portal.csv", ["id", "created_at", "category", "address", "apartment", "fio", "phone",
                                    "email", "text", "status", "closed_at"], portal)
    _write_csv(inp / "dispatch.csv", ["ticket", "datetime", "addr", "kv", "phone", "note", "state", "closed"],
               dispatch)
    _write_jsonl(inp / "email.jsonl", email)
    _write_jsonl(inp / "social.jsonl", social)
    _write_csv(inp / "uk_journal.csv", ["uk_id", "num", "date", "house_id", "flat", "uk_category", "description",
                                        "opened", "closed", "result"], journal)
    _df_csv(city.houses, inp / "houses.csv")
    _df_csv(city.uks[["uk_id", "name"]], inp / "uks.csv")
    _df_csv(city.houses[["house_id", "heat_node", "water_section"]], inp / "networks.csv")
    _df_csv(city.weather, inp / "weather.csv")
    _df_csv(city.street_aliases, inp / "street_aliases.csv")
    _df_csv(world.uk_history, inp / "uk_history.csv")
    _df_csv(city.streets, inp / "streets.csv")
    _df_csv(city.districts, inp / "districts.csv")

    # ---- скрытая правда ---------------------------------------------------
    _write_csv(truth / "appeals.csv", ["source_key", "raw_id", "house_id", "person_id", "event_id", "topic",
                                       "subtopic", "extra_topic", "kind", "heldout", "duplicate_of"], truth_rows)
    events = world.events.copy()
    events["start"] = events["start"].dt.strftime("%Y-%m-%dT%H:%M:%S")
    events["closed_at"] = events["closed_at"].dt.strftime("%Y-%m-%dT%H:%M:%S")
    _df_csv(events, truth / "events.csv")

    defects = [{
        "defect_id": int(d.defect_id), "house_id": int(d.house_id), "kind": d.kind, "level": d.level,
        "onset": d.onset.isoformat(), "fixed_at": d.fixed_at.isoformat() if d.fixed_at is not None else None,
        "stages": [[t, int(day)] for t, day in d.stages], "loud": bool(d.loud),
        "entrances": [int(e) for e in d.entrances],
    } for d in world.defects.itertuples(index=False)]
    (truth / "defects.json").write_text(json.dumps(defects, ensure_ascii=False, indent=1), encoding="utf-8",
                                        newline="\n")
    scenarios = [{
        "scenario_id": s.scenario_id, "step": int(s.step), "kind": s.kind,
        "house_id": None if pd.isna(s.house_id) else int(s.house_id), "node_id": s.node_id,
        "start": s.start.isoformat(), "end": s.end.isoformat(), "params": s.params,
    } for s in world.scenarios.itertuples(index=False)]
    (truth / "scenarios.json").write_text(json.dumps(scenarios, ensure_ascii=False, indent=1), encoding="utf-8",
                                          newline="\n")
    meta = {
        "city": CITY_NAME, "seed": cfg.seed, "houses": cfg.n_houses, "days": cfg.days,
        "start": cfg.start.isoformat(), "appeals": len(truth_rows),
        "channels": {"portal": len(portal), "dispatch": len(dispatch), "email": len(email),
                     "social": len(social), "uk_journal": len(journal)},
        "heldout_from": _iso(world.meta["heldout_from"]),
        "new_topic_start": world.meta["new_topic_start"].isoformat(),
        "new_topic_districts": world.meta["new_topic_districts"],
        "clean_houses": world.meta["clean_houses"], "bad_uks": world.meta["bad_uks"],
        "uk_quality": {str(k): float(v) for k, v in q_of.items()},
        "typo_share": round(n_typos / max(1, len(truth_rows)), 4),
    }
    (truth / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8",
                                     newline="\n")
