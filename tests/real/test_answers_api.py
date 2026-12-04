"""API контроля ответов (спека 2): роли, территории, фильтры, счётчики, тексты без обращений."""
from __future__ import annotations

import sqlite3
from contextlib import closing

import pandas as pd
import pytest
from sqlalchemy import create_engine

from domovoy.real import answers as ans_mod
from tests.test_portal import ADMIN, CITIZEN, WORKER, login, make
from tests.test_territories import INSPECTOR, _assign

ROUTES = ("summary", "cases", "filters", "appeals", "proof")
BASE = 9_000_000          # номера учебных обращений — выше всех настоящих в маленькой базе
EXTRA = ("answer", "group_code", "agency", "municipality", "subject", "subsubject")


def _fill(path) -> dict:
    """Добавить в скопированную базу колонки настоящего города, семь обращений и таблицы a_*."""
    db_path = path / "domovoy.db"
    with closing(sqlite3.connect(db_path)) as db, db:
        have = {r[1] for r in db.execute("PRAGMA table_info(appeals)")}
        for col in EXTRA:
            if col not in have:
                db.execute(f"ALTER TABLE appeals ADD COLUMN {col} TEXT")
        d1, d2 = [r[0] for r in db.execute("SELECT DISTINCT district FROM houses ORDER BY district LIMIT 2")]
        h1 = db.execute("SELECT house_id FROM houses WHERE district = ? ORDER BY house_id LIMIT 1", (d1,)).fetchone()[0]
        h2 = db.execute("SELECT house_id FROM houses WHERE district = ? ORDER BY house_id LIMIT 1", (d2,)).fetchone()[0]
        rows = [
            # дом своей территории: обещание со сроком → жалоба после срока → жалоба после «устранено»
            (1, "2026-01-05", h1, "roof", "Ведомство А", d1, "Течёт крыша над пятым этажом.",
             "Уважаемый(ая)Иванова Мария Петровна! Ремонт кровли будет выполнен до 01.02.2026."),
            (2, "2026-03-10", h1, "roof", "Ведомство А", d1, "Крышу так и не починили.",
             "Добрый день! Уважаемый Сергей Иванович, по состоянию на 12.03.2026 кровля отремонтирована."),
            (3, "2026-03-20", h1, "roof", "Ведомство А", d1, "Снова течёт.", None),
            # дом чужой территории: две переадресации
            (4, "2026-01-05", h2, "yard", "Ведомство Б", d2, "Яма во дворе.",
             "Ваше обращение перенаправлено в управляющую компанию."),
            (5, "2026-02-05", h2, "yard", "Ведомство Б", d2, "Яма во дворе всё ещё есть.",
             "Ваше обращение перенаправлено в управляющую компанию."),
            # без дома: территория известна только из источника
            (6, "2026-01-10", None, "public", "Ведомство Б", d2, "Не горит фонарь.", "Нарушений не выявлено."),
            (7, "2026-01-10", None, "public", "Ведомство А", d1, "Не убран снег.", "Обращение рассмотрено. Ответ направлен."),
        ]
        db.executemany(
            "INSERT INTO appeals (appeal_id, day, house_id, group_code, agency, municipality, text, answer, channel) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'portal')",
            [(BASE + r[0], *r[1:]) for r in rows])
    a = pd.DataFrame([{"appeal_id": BASE + r[0], "date": r[1], "house_id": r[2], "group_code": r[3],
                       "person_id": r[0], "voice_id": r[0], "answer": r[7]} for r in rows])
    m = a.merge(ans_mod.parse_answers(a), on="appeal_id")
    m["serial"] = (m["appeal_id"] == BASE + 3).astype(int)          # третью жалобу подал серийный заявитель
    eng = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        ans_mod.build_answers(m, eng)
    finally:
        eng.dispose()
    return {"d1": d1, "d2": d2, "h1": h1, "h2": h2}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    try:
        c, path = make(tmp_path_factory.mktemp("answers"), mp, True)
        yield c, _fill(path)
    finally:
        mp.undo()


@pytest.fixture(scope="module")
def c(app):
    return app[0]


@pytest.fixture(scope="module")
def city(app):
    return app[1]


@pytest.fixture(scope="module")
def admin(c):
    return login(c, ADMIN)


def get(c, route, headers, **params):
    r = c.get(f"/api/real/answers/{route}", params=params, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def pairs(items) -> set[tuple]:
    return {(i["kind"], i["first_appeal_id"] - BASE, i["next_appeal_id"] - BASE) for i in items}


# ------------------------------------------------------------------ таблиц ещё нет
def test_missing_tables_give_empty_answer_with_flag(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, True)             # маленькая база без таблиц a_*
    h = login(c, ADMIN)
    for route in ROUTES:
        r = get(c, route, h)
        assert r["ready"] is False, route
    assert get(c, "cases", h)["items"] == [] and get(c, "cases", h)["total"] == 0
    assert get(c, "appeals", h)["items"] == [] and "ещё не выполнен" in get(c, "appeals", h)["note"]
    s = get(c, "summary", h)
    assert s["total"] == 0 and s["agency_by"] == [] and s["cases_total"] == 0
    assert get(c, "proof", h)["accuracy_measured"] is False


# ------------------------------------------------------------------ роли
def test_roles(c, admin):
    for route in ROUTES:
        url = f"/api/real/answers/{route}"
        assert c.get(url, headers={"x-enforce-auth": "1"}).status_code == 401
        assert c.get(url, headers=login(c, CITIZEN)).status_code == 403
        assert c.get(url, headers=login(c, WORKER)).status_code == 403
        assert c.get(url, headers=admin).status_code == 200
        assert c.get(url, headers=login(c, INSPECTOR)).status_code == 200


# ------------------------------------------------------------------ случаи
def test_cases_list_and_real_total(c, admin):
    r = get(c, "cases", admin)
    assert r["ready"] is True and r["total"] == 3
    assert pairs(r["items"]) == {("broken_promise", 1, 2), ("returned", 2, 3), ("ping_pong", 4, 5)}
    page = get(c, "cases", admin, limit=1)
    assert page["total"] == 3 and len(page["items"]) == 1          # total — всего, а не размер страницы
    rest = get(c, "cases", admin, limit=2, offset=1)
    assert rest["total"] == 3 and len(rest["items"]) == 2
    assert page["items"][0]["case_id"] not in {i["case_id"] for i in rest["items"]}
    assert get(c, "cases", admin, offset=10)["items"] == []


def test_cases_filters(c, admin, city):
    assert pairs(get(c, "cases", admin, kind="broken_promise")["items"]) == {("broken_promise", 1, 2)}
    assert get(c, "cases", admin, kind="broken_promise")["total"] == 1
    assert c.get("/api/real/answers/cases", params={"kind": "nope"}, headers=admin).status_code == 422
    assert pairs(get(c, "cases", admin, municipality=city["d2"])["items"]) == {("ping_pong", 4, 5)}
    assert get(c, "cases", admin, municipality="Нет такого округа")["total"] == 0
    assert get(c, "cases", admin, agency="Ведомство А")["total"] == 2
    assert pairs(get(c, "cases", admin, group="yard")["items"]) == {("ping_pong", 4, 5)}
    no_serial = get(c, "cases", admin, no_serial=True)
    assert no_serial["total"] == 2 and all(not i["serial"] for i in no_serial["items"])
    serial = [i for i in get(c, "cases", admin)["items"] if i["serial"]]
    assert pairs(serial) == {("returned", 2, 3)}


def test_cases_org_filter_does_not_clash_with_offset(c, admin):
    # привязки домов к компаниям (спека 3) в этой базе нет: фильтр не применяется, но и не ломает запрос
    r = get(c, "cases", admin, org_id="1", offset=1, limit=5)
    assert r["org_filter"] is False and r["total"] == 3 and len(r["items"]) == 2


def test_case_card_has_both_texts_without_greetings(c, admin, city):
    item = get(c, "cases", admin, kind="broken_promise")["items"][0]
    assert item["house_id"] == city["h1"] and item["district"] == city["d1"] and item["address"]
    assert item["first_date"] == "2026-01-05" and item["next_date"] == "2026-03-10"
    assert item["first_text"] == "Течёт крыша над пятым этажом." and item["next_text"] == "Крышу так и не починили."
    assert item["first_answer"] == "Ремонт кровли будет выполнен до 01.02.2026."
    assert item["next_answer"] == "по состоянию на 12.03.2026 кровля отремонтирована."
    for key in ("first_answer", "next_answer", "first_evidence", "next_evidence"):
        for word in ("Иванова", "Мария", "Петровна", "Сергей", "Иванович", "Уважаем", "Добрый"):
            assert word not in (item[key] or ""), key
    assert item["first_evidence"] in item["first_answer"] and "будет выполнен" in item["first_evidence"]
    assert item["due_date"] == "2026-02-01" and item["days_after"] == 37
    assert item["first_outcome"] == "promise" and item["next_outcome"] == "done"
    assert item["agency"] == "Ведомство А" and item["group_code"] == "roof"
    returned = get(c, "cases", admin, kind="returned")["items"][0]
    assert returned["answer_date"] == "2026-03-12" and returned["answer_date_source"] == "text"
    assert returned["days_after"] == 8 and returned["next_answer"] == ""


def test_filters_route(c, admin, city):
    f = get(c, "filters", admin)
    assert f["ready"] is True and set(f["agencies"]) == {"Ведомство А", "Ведомство Б"}
    assert set(f["municipalities"]) == {city["d1"], city["d2"]}
    assert {g["code"] for g in f["groups"]} == {"roof", "yard"} and all(g["name"] for g in f["groups"])


# ------------------------------------------------------------------ сводка, лента, отчёт
def test_summary_counts_in_sql(c, admin):
    s = get(c, "summary", admin)
    assert s["ready"] is True and s["total"] == 7
    assert s["by_outcome"] == {"empty": 1, "formal": 1, "done": 1, "promise": 1, "redirect": 2, "refusal": 1,
                               "explain": 0}
    assert s["share_redirect"] == round(2 / 7, 3) and s["promises"] == 1 and s["promises_with_due"] == 1
    assert s["cases_total"] == 3
    assert s["cases_by_kind"] == {"broken_promise": 1, "open_promise": 0, "returned": 1, "ping_pong": 1, "ignored": 0}
    a = {r["agency"]: r for r in s["agency_by"]}
    assert a["Ведомство А"]["total"] == 4 and a["Ведомство Б"]["total"] == 3
    assert a["Ведомство А"]["share_done"] == 0.25 and a["Ведомство А"]["share_formal"] == 0.25
    assert a["Ведомство А"]["broken"] == 1 and a["Ведомство А"]["share_broken"] == 1.0
    assert a["Ведомство Б"]["share_redirect"] == round(2 / 3, 3) and a["Ведомство Б"]["share_broken"] == 0
    assert {g["group_code"]: g["total"] for g in s["group_by"]} == {"roof": 3, "yard": 2, "public": 2}
    assert s["quarters"] == ["2026-1"]


def test_summary_filters(c, admin):
    assert get(c, "summary", admin, date_from="2026-03-01", date_to="2026-03-31")["total"] == 2
    s = get(c, "summary", admin, date_from="2026-01-01", date_to="2026-01-31")
    assert s["total"] == 4 and s["cases_by_kind"]["broken_promise"] == 1 and s["cases_by_kind"]["returned"] == 0
    assert get(c, "summary", admin, agency="Ведомство Б")["total"] == 3
    assert get(c, "summary", admin, group="roof")["cases_total"] == 2
    assert get(c, "summary", admin, channel="portal")["total"] == 7
    assert get(c, "summary", admin, channel="email")["total"] == 0
    assert c.get("/api/real/answers/summary", params={"date_from": "вчера"}, headers=admin).status_code == 422


def test_appeals_feed(c, admin):
    r = get(c, "appeals", admin)
    assert r["total"] == 7 and len(r["items"]) == 7
    assert [i["date"] for i in r["items"]] == sorted((i["date"] for i in r["items"]), reverse=True)
    first = next(i for i in r["items"] if i["appeal_id"] == BASE + 1)
    assert first["outcome"] == "promise" and first["outcomes_all"] == ["promise"] and first["due_date"] == "2026-02-01"
    assert "Иванова" not in first["evidence"] and first["house_address"]
    page = get(c, "appeals", admin, limit=2, offset=6)
    assert page["total"] == 7 and len(page["items"]) == 1
    assert [i["appeal_id"] - BASE for i in get(c, "appeals", admin, outcome="refusal")["items"]] == [6]
    assert get(c, "appeals", admin, q="фонарь")["total"] == 1
    assert get(c, "appeals", admin, agency="Ведомство А", group="public")["total"] == 1
    assert c.get("/api/real/answers/appeals", params={"outcome": "nope"}, headers=admin).status_code == 422


def test_proof_is_honest(c, admin):
    p = get(c, "proof", admin)
    assert p["ready"] is True and p["outcomes_parsed"] == 7 and p["cases_found"] == 3
    assert p["accuracy_measured"] is False
    assert "не измерена" in p["note"] and "проверена на размеченной" not in p["note"]
    assert p["by_outcome"]["redirect"] == 2 and p["promises_with_due"] == 1
    assert p["cases_by_kind"]["ping_pong"] == 1 and p["cases_serial_by_kind"]["returned"] == 1


# ------------------------------------------------------------------ территории
def test_territory_is_enforced_on_server(c, admin, city):
    assert _assign(c, [city["d1"]])["territories"] == [city["d1"]]
    try:
        h = login(c, INSPECTOR)
        cases = get(c, "cases", h)
        assert cases["total"] == 2 and {i["district"] for i in cases["items"]} == {city["d1"]}
        assert get(c, "cases", h, municipality=city["d2"])["total"] == 0      # чужой округ не открыть и фильтром
        assert get(c, "cases", h, kind="ping_pong")["total"] == 0
        f = get(c, "filters", h)
        assert f["municipalities"] == [city["d1"]] and f["agencies"] == ["Ведомство А"]
        s = get(c, "summary", h)
        assert s["total"] == 4 and s["cases_total"] == 2 and s["cases_by_kind"]["ping_pong"] == 0
        assert [r["agency"] for r in s["agency_by"]] == ["Ведомство А"]
        assert get(c, "summary", h, agency="Ведомство Б")["total"] == 0
        feed = get(c, "appeals", h)
        # свои дома и обращения без дома из своего муниципалитета; чужих нет
        assert {i["appeal_id"] - BASE for i in feed["items"]} == {1, 2, 3, 7} and feed["total"] == 4
        assert get(c, "appeals", h, q="фонарь")["total"] == 0
        assert get(c, "proof", h)["outcomes_parsed"] == 7                     # отчёт о проверке — по всей области
        assert get(c, "cases", admin)["total"] == 3                           # админ по-прежнему видит всё
    finally:
        _assign(c, [])
    assert get(c, "cases", login(c, INSPECTOR))["total"] == 3                 # пустой список — вся область
