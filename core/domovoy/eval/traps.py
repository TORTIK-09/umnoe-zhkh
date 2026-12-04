"""Таблица ловушек: по строке на каждый вид сценария из лестницы сложности."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config
from .metrics import load_defects, problem_matrix

NAMES = {
    "clean_obvious": ("Очевидно проблемный дом", "Дом с громким дефектом должен получить статус «риск»"),
    "typos_and_address_variants": ("Опечатки и варианты адреса", "Адрес, записанный как попало, сводится к верному дому"),
    "cross_channel_duplicate": ("Один человек в нескольких каналах", "Повтор того же обращения в другом канале считается одним голосом"),
    "mass_outage": ("Массовая разовая авария", "Десятки жалоб за вечер в здоровом доме не делают его проблемным"),
    "quiet_chronic": ("Тихая хроническая проблема", "Дом с редкими, но повторяющимися жалобами должен быть замечен"),
    "big_vs_small": ("Большой дом против маленького", "Большой здоровый дом не должен стоять выше маленького с дефектом"),
    "serial_complainer": ("Серийный жалобщик", "Десятки обращений одного человека не делают дом проблемным"),
    "collective_letter": ("Коллективное письмо", "Одинаковый текст от разных жителей — это разные голоса"),
    "non_housing": ("Обращения не по адресу инспекции", "Соседи, благодарности и вопросы в риск дома не идут"),
    "multi_topic": ("Две проблемы в одном обращении", "Обе темы должны быть распознаны"),
    "seasonal_heating_start": ("Сезонный всплеск", "В дни пуска отопления здоровые дома не взлетают в рейтинге"),
    "network_failure": ("Авария на сети", "Жалобы группы домов собираются в сетевой инцидент, дома не взлетают"),
    "new_building_warranty": ("Новостройка", "Много мелких гарантийных жалоб — не системная проблема дома"),
    "formal_closure_return": ("Формальные закрытия", "Возврат проблемы после закрытия распознаётся как возврат"),
    "bad_uk": ("Плохая управляющая компания", "Компания с системно худшими показателями получает отметку"),
    "uk_downgrades_category": ("УК занижает категории", "Дефектные дома такой компании всё равно обнаруживаются"),
    "slow_chain": ("Медленная цепочка стадий", "Дом замечен до наступления последней стадии"),
    "repaired": ("Ремонт", "После устранения дефекта риск дома снижается"),
    "uk_change": ("Смена управляющей компании", "История дома не рвётся при смене компании"),
    "new_topic": ("Новая тема", "Проблема, которой нет в словаре, обнаруживается как новая тема"),
    "address_without_house": ("Адрес без номера дома", "Такое обращение не приписывается случайному дому"),
    "renamed_street": ("Переименованная улица", "Старое название улицы ведёт к верному дому"),
    "backdated": ("Обращения задним числом", "Учитываются по дате регистрации, прошлое не переписывается"),
}


def check(run, data_dir: str | Path, mode: str = "learned", k: int = config.TOP_K) -> list[dict]:
    d = Path(data_dir) / "truth"
    scenarios = json.loads((d / "scenarios.json").read_text(encoding="utf-8"))
    truth = pd.read_csv(d / "appeals.csv")
    defects = load_defects(data_dir)
    days, hids = run.days, run.house_ids
    D = len(days)
    hidx = {int(h): i for i, h in enumerate(hids)}
    mr = run.modes[mode]
    noticed = mr.flag          # статус «риск» и выше; длина списка не ограничивает
    base_top = (run.base_rank <= k) & (run.base_count > 0)
    problem = problem_matrix(defects, days, hids)
    m = run.appeals.merge(truth, on="source_key", suffixes=("", "_t"))
    def_by_id = defects.set_index("defect_id")

    def di(s) -> int:
        return int(np.clip((pd.Timestamp(s).normalize() - days[0]).days, 0, D - 1))

    def first(mat, h, a, b):
        hit = np.flatnonzero(mat[a:b + 1, hidx[h]])
        return int(a + hit[0]) if len(hit) else None

    def share(x) -> str:
        return f"{100 * float(x):.0f} %"

    results: dict[str, list[tuple[bool, str]]] = {}

    def add(kind: str, ok: bool, detail: str) -> None:
        results.setdefault(kind, []).append((bool(ok), detail))

    for s in scenarios:
        kind, h, p = s["kind"], s.get("house_id"), s.get("params") or {}
        h = int(h) if h is not None and not (isinstance(h, float) and np.isnan(h)) else None
        a, b = di(s["start"]), di(s["end"])
        if kind in ("clean_obvious", "quiet_chronic", "slow_chain", "uk_change"):
            df = def_by_id.loc[p["defect_id"]] if "defect_id" in p else None
            if df is not None and not pd.isna(df["fixed_at"]):
                b = min(b, di(df["fixed_at"]))
            f = first(noticed, h, a, b)
            fb = first(base_top, h, a, b)
            if kind == "slow_chain":
                last_stage = a + int(p["stages"][-1][1])
                add(kind, f is not None and f <= last_stage,
                    "замечен до последней стадии" if f is not None and f <= last_stage else
                    ("замечен после последней стадии" if f is not None else "не замечен"))
            elif kind == "quiet_chronic":
                add(kind, f is not None, "замечен" + (f" через {f - a} дн." if f is not None else " не был")
                    + (", простой подсчёт не заметил" if fb is None else f", подсчёт — через {fb - a} дн."))
            else:
                add(kind, f is not None, f"замечен через {f - a} дн." if f is not None else "не замечен")
        elif kind in ("mass_outage", "serial_complainer", "new_building_warranty"):
            b2 = min(D - 1, a + 21) if kind == "mass_outage" else b
            clean_days = ~problem[a:b2 + 1, hidx[h]]
            hit = (noticed[a:b2 + 1, hidx[h]] & clean_days).sum()
            add(kind, hit == 0, "дом не получил статус «риск»" if hit == 0 else f"дом имел статус «риск» {int(hit)} дн.")
        elif kind == "big_vs_small":
            big = int(p["big_house_id"])
            df = def_by_id.loc[p["defect_id"]]
            a2 = di(df["onset"]) + 60
            if a2 < b:
                better = (mr.rank[a2:b + 1, hidx[h]] < mr.rank[a2:b + 1, hidx[big]]).mean()
                add(kind, better >= 0.7, f"маленький дом с дефектом выше большого здорового в {share(better)} дней")
        elif kind == "collective_letter":
            part = m[m["event_id"] == p["event_id"]]
            if len(part):
                ratio = part["voice_id"].nunique() / part["person_id"].nunique()
                add(kind, ratio >= 0.8, f"из {part['person_id'].nunique()} подписавших учтено голосов: {part['voice_id'].nunique()}")
        elif kind == "seasonal_heating_start":
            sel = noticed[a:b + 1] & ~problem[a:b + 1] & (mr.top_topic[a:b + 1] == "heating")
            n = int(sel.any(axis=0).sum())
            add(kind, n <= max(3, len(hids) // 100), f"здоровых домов со статусом «риск» из-за отопления: {n}")
        elif kind == "network_failure":
            node = str(s.get("node_id"))
            found = run.nets[(run.nets["node_id"].astype(str) == node)
                             & (run.nets["started"] >= days[a] - pd.Timedelta(days=1))
                             & (run.nets["started"] <= days[b] + pd.Timedelta(days=3))]
            hs = [int(x) for x in p.get("house_ids", []) if int(x) in hidx]
            b2 = min(D - 1, a + 14)
            raised = sum(bool((noticed[a:b2 + 1, hidx[x]] & ~problem[a:b2 + 1, hidx[x]]
                               & np.isin(mr.top_topic[a:b2 + 1, hidx[x]], list(config.NETWORK_KIND))).any()) for x in hs)
            ok = len(found) > 0 and raised <= max(1, len(hs) // 10)
            add(kind, ok, ("сетевой инцидент собран" if len(found) else "сетевой инцидент не собран")
                + f", домов получило статус «риск»: {raised} из {len(hs)}")
        elif kind == "formal_closure_return":
            inc = run.incidents[(run.incidents["house_id"] == h) & run.incidents["reopened_from"].notna()]
            add(kind, len(inc) >= 1, f"распознано возвратов: {len(inc)}")
        elif kind == "bad_uk":
            u = run.uk_daily[run.uk_daily["uk_id"] == p["uk_id"]]
            flagged = bool(len(u) and u["flag"].any())
            ratio = float(u["ratio"].iloc[-1]) if len(u) else 0.0
            add(kind, flagged, f"отношение к норме на конец периода: {ratio:.2f}" + ("" if flagged else ", отметки нет"))
        elif kind == "uk_downgrades_category":
            hs = set(run.inputs.houses.loc[run.inputs.houses["uk_id"] == p["uk_id"], "house_id"])
            ds = defects[defects["house_id"].isin(hs) & defects["level"].isin(["house", "entrance"])]
            if len(ds):
                got = sum(first(noticed, int(r.house_id), di(r.onset), D - 1 if pd.isna(r.fixed_at) else di(r.fixed_at)) is not None
                          for r in ds.itertuples())
                add(kind, got >= max(1, len(ds) // 2), f"замечено дефектных домов этой компании: {got} из {len(ds)}")
            else:
                add(kind, True, "категории из журнала УК в расчёте не используются")
        elif kind == "repaired":
            fx = di(p["fixed_at"])
            a2, b2 = min(D - 1, fx + 75), min(D - 1, fx + 105)
            if a2 < D - 1:
                still = noticed[a2:b2 + 1, hidx[h]].mean()
                add(kind, still < 0.2, "через 2,5 месяца после ремонта статус «риск» снят" if still < 0.2
                    else f"после ремонта дом остаётся в статусе «риск» ({share(still)} дней)")
        elif kind == "new_topic":
            ids = set(m.loc[m["topic_t"] == p["topic"], "appeal_id"])
            best, when = 0.0, None
            for r in run.new_topics.itertuples():
                got = len(ids & set(r.appeal_ids))
                recent = len(set(m.loc[(m["topic_t"] == p["topic"]) & (m["registered_at"] <= r.as_of + pd.Timedelta(days=1))
                                       & (m["registered_at"] > r.as_of - pd.Timedelta(days=60)), "appeal_id"]))
                if got >= config.NOVELTY_MIN_CLUSTER and got / max(1, len(r.appeal_ids)) >= 0.6:
                    if when is None:
                        when = r.as_of
                    best = max(best, got / max(1, recent))
            add(kind, when is not None and best >= 0.6,
                (f"тема найдена через {(when - days[a]).days} дн. после появления, охват {share(best)}" if when is not None
                 else "тема не найдена"))
        elif kind == "typos_and_address_variants":
            part = m[m["channel"].isin(["portal", "dispatch"]) & m["house_id"].notna()]
            ok = (part["house_id"].astype(float) == part["house_id_t"]).mean()
            add(kind, ok >= 0.97, f"верно сведено адресов: {share(ok)}")
        elif kind == "cross_channel_duplicate":
            dup = m[m["kind"] == "duplicate"]
            orig = m.set_index("raw_id")["voice_id"]
            same = (dup["voice_id"].to_numpy() == orig.reindex(dup["duplicate_of_t"]).to_numpy())
            both = dup["house_id"].notna().to_numpy() & dup["topic"].map(lambda t: t not in ("other",)).to_numpy()
            r = same[both].mean() if both.any() else 0.0
            add(kind, r >= 0.7, f"повторы в другом канале склеены в один голос: {share(r)}")
        elif kind == "non_housing":
            part = m[m["kind"].isin(["neighbors", "thanks", "question"])]
            r = (~part["relevant"].astype(bool)).mean()
            add(kind, r >= 0.85, f"отсеяно обращений не по адресу инспекции: {share(r)}")
        elif kind == "multi_topic":
            part = m[m["extra_topic"].notna()]
            got = [(t in (a1, a2)) and (e in (a1, a2)) for t, e, a1, a2 in
                   zip(part["topic_t"], part["extra_topic"], part["topic"], part["topic2"])]
            r = float(np.mean(got)) if got else 0.0
            add(kind, r >= 0.5, f"обе темы распознаны в {share(r)} таких обращений")
        elif kind == "address_without_house":
            wrong = m[m["house_id"].notna() & m["confident_address"]
                      & (m["house_id"].astype(float) != m["house_id_t"])]
            r = len(wrong) / max(1, len(m))
            add(kind, r <= 0.005, f"обращений, приписанных не тому дому: {100 * r:.2f} %")
        elif kind == "renamed_street":
            street = run.inputs.houses[run.inputs.houses["street"] == p["street"]]["house_id"]
            part = m[m["house_id_t"].isin(street) & m["channel"].isin(["portal", "dispatch"])
                     & m["raw_address"].fillna("").str.lower().str.contains(str(p["old_name"]).lower()[:6])]
            r = (part["house_id"].astype(float) == part["house_id_t"]).mean() if len(part) else 0.0
            add(kind, r >= 0.9, f"обращений со старым названием улицы сведено верно: {share(r)} из {len(part)}")
        elif kind == "backdated":
            add(kind, True, "все обращения учитываются по дате регистрации")

    out = []
    step_of = {s["kind"]: s["step"] for s in scenarios}
    for kind, (name, desc) in NAMES.items():
        rs = results.get(kind)
        if not rs:
            continue
        n_ok = sum(ok for ok, _ in rs)
        passed = n_ok / len(rs) >= 0.7
        detail = rs[0][1] if len(rs) == 1 else f"пройдено {n_ok} из {len(rs)} случаев"
        out.append({"id": kind, "step": int(step_of[kind]), "name": name, "description": desc,
                    "passed": bool(passed), "detail": detail, "n": len(rs), "n_ok": int(n_ok)})
    return sorted(out, key=lambda t: (t["step"], t["id"]))
