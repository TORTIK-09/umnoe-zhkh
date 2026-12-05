"""API заявок инспектора: роли, список инспектора, «На рассмотрении», действия."""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pytest

from tests.test_portal import ADMIN, CITIZEN, login, make

ADMINISTRATOR = ("admin@anisim-site.ru", "admin123")
INSP1 = ("inspektor1@anisim-site.ru", "worker123")
INSP2 = ("inspektor2@anisim-site.ru", "worker123")


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    try:
        c, path = make(tmp_path_factory.mktemp("tasks"), mp, True)
        yield c, path
    finally:
        mp.undo()


@pytest.fixture(scope="module")
def c(app):
    return app[0]


def _h(c, who):
    return login(c, who)


def _my(c, who) -> list[dict]:
    r = c.get("/api/real/tasks/my", headers=_h(c, who))
    assert r.status_code == 200, r.text
    g = r.json()["sections"]
    return g["visits_first"] + g["visits_repeat"] + g["new"] + g["scheduled"]


def test_roles(c):
    assert c.get("/api/real/tasks/my", headers={"x-enforce-auth": "1"}).status_code == 401
    assert c.get("/api/real/tasks/review", headers=_h(c, INSP1)).status_code == 403
    assert c.get("/api/real/tasks/my", headers=_h(c, CITIZEN)).status_code == 403
    assert c.get("/api/real/tasks/my", headers=_h(c, ADMINISTRATOR)).status_code == 403
    assert c.get("/api/real/tasks/review", headers=_h(c, ADMINISTRATOR)).status_code == 200
    assert c.get("/api/real/tasks/review", headers=_h(c, ADMIN)).status_code == 200


def test_inspector_list_is_planned_and_explained(c):
    r = c.get("/api/real/tasks/my", headers=_h(c, INSP1)).json()
    sec = r["sections"]
    rows = sec["visits_first"] + sec["visits_repeat"] + sec["new"] + sec["scheduled"]
    assert sec["visits_first"] and sec["visits_repeat"] and sec["new"] and sec["scheduled"], "у учебного инспектора есть все виды заявок"
    assert r["me"]["points"] == sum(x["points"] for x in rows)
    assert r["me"]["visits_today"] == len(sec["visits_first"]) + len(sec["visits_repeat"]) and r["me"]["new"] == len(sec["new"])
    for x in rows:
        assert x["status"] in ("assigned", "in_work") and x["why"] and 1 <= x["severity"] <= 5
        assert x["days_left"] is not None and x["address"] and x["group_name"]
        assert "applicant_email" not in x
    assert all(x["next_step"] == "take" and not x["visit_planned"] for x in sec["new"])
    assert all(x["status"] == "in_work" and x["visit_planned"] <= r["today"] for x in sec["visits_first"] + sec["visits_repeat"])
    assert all(x["repeat"] and x["last_note"] for x in sec["visits_repeat"]) and not any(x["repeat"] for x in sec["visits_first"])
    assert all(x["visit_planned"] > r["today"] for x in sec["scheduled"])
    cal = c.get("/api/real/tasks/my/calendar?days=7", headers=_h(c, INSP1)).json()
    assert cal["view"] == "grid"                                    # основной вид календаря — сетка
    assert c.post("/api/real/tasks/my/calendar/view", json={"view": "столбик"}, headers=_h(c, INSP1)).status_code == 422
    assert c.post("/api/real/tasks/my/calendar/view", json={"view": "list"}, headers=_h(c, INSP1)).json()["view"] == "list"
    assert c.get("/api/real/tasks/my/calendar?days=1", headers=_h(c, INSP1)).json()["view"] == "list"   # выбор запомнен
    assert c.post("/api/real/tasks/my/calendar/view", json={"view": "grid"}, headers=_h(c, INSP1)).json()["view"] == "grid"
    assert len(cal["days"]) == 7 and cal["new_without_date"] == len(sec["new"])
    assert {x["task_id"] for x in cal["days"][0]["repeat"]} == {x["task_id"] for x in sec["visits_repeat"]}
    assert sum(len(d["first"]) + len(d["repeat"]) for d in cal["days"]) == len(rows) - len(sec["new"])


def test_inspector_sees_only_own_tasks(c):
    mine = {x["task_id"] for x in _my(c, INSP1)}
    other = {x["task_id"] for x in _my(c, INSP2)}
    assert mine and other and not (mine & other)
    foreign = next(iter(other))
    h = _h(c, INSP1)
    assert c.get(f"/api/real/tasks/{foreign}", headers=h).status_code == 404
    assert c.post(f"/api/real/tasks/{foreign}/start", headers=h).status_code == 404
    assert c.post(f"/api/real/tasks/{foreign}/resolve", json={"solved": True}, headers=h).status_code == 404
    assert c.get(f"/api/real/tasks/{next(iter(mine))}", headers=h).status_code == 200


def test_review_is_hidden_from_inspector_until_promoted(c):
    ha = _h(c, ADMINISTRATOR)
    rev = c.get("/api/real/tasks/review?limit=500", headers=ha).json()
    assert rev["items"] and all(i["status"] == "review" and not i["out_of_scope"] for i in rev["items"])
    assert "reply_mun_name" in rev["items"][0] and rev["items"][0]["workdays_left"] is not None
    ids = [i["task_id"] for i in rev["items"][:6]]
    seen = set()
    for who in (INSP1, INSP2):
        seen |= {x["task_id"] for x in _my(c, who)}
    assert not (set(ids) & seen)
    assert c.get(f"/api/real/tasks/{ids[0]}", headers=_h(c, INSP1)).status_code == 404

    dry = c.post("/api/real/tasks/promote", json={"ids": ids, "dry_run": True}, headers=ha).json()
    assert dry["promoted"] == 6 and sum(g["tasks"] for g in dry["by_inspector"]) == 6
    assert c.get("/api/real/tasks/review?limit=500", headers=ha).json()["counts"]["review"] == rev["counts"]["review"]

    done = c.post("/api/real/tasks/promote", json={"ids": ids}, headers=ha).json()
    assert done["promoted"] == 6
    assert c.get("/api/real/tasks/review?limit=500", headers=ha).json()["counts"]["review"] == rev["counts"]["review"] - 6
    card = c.get(f"/api/real/tasks/{ids[0]}", headers=ha).json()
    assert card["status"] == "assigned" and card["assignee"] and 0 <= card["days_left"] <= 30      # срок идёт с поступления
    kinds = [e["kind"] for e in card["history"]]
    assert "promoted" in kinds and "assigned" in kinds
    assert any(e["kind"] == "promoted" and e["who"] not in ("система", None) for e in card["history"])


def test_reject_needs_reason_and_withdraw_does_not(c):
    ha = _h(c, ADMINISTRATOR)
    ids = [i["task_id"] for i in c.get("/api/real/tasks/review?limit=500", headers=ha).json()["items"][:2]]
    r = c.post("/api/real/tasks/reject", json={"ids": [ids[0]], "reason": " "}, headers=ha)
    assert r.status_code == 422 and "причин" in r.json()["detail"].lower()
    assert c.post("/api/real/tasks/reject", json={"ids": [ids[0]], "reason": "Дубль обращения"}, headers=ha).status_code == 200
    assert c.post("/api/real/tasks/withdraw", json={"ids": [ids[1]], "by": "applicant"}, headers=ha).status_code == 200
    a, b = (c.get(f"/api/real/tasks/{i}", headers=ha).json() for i in ids)
    assert a["status"] == "rejected" and a["close_reason"] == "Дубль обращения" and b["status"] == "withdrawn"
    assert c.post("/api/real/tasks/promote", json={"ids": []}, headers=ha).status_code == 422


def test_inspector_actions(c):
    h = _h(c, INSP1)
    me = c.get("/api/real/tasks/my", headers=h).json()
    today, new = me["today"], me["sections"]["new"]
    a, b = new[0]["task_id"], new[1]["task_id"]
    before = me["me"]["points"]

    r = c.post(f"/api/real/tasks/{a}/start", json={}, headers=h)
    assert r.status_code == 422 and "дату выезда" in r.json()["detail"]                    # без даты взять нельзя
    t = c.post(f"/api/real/tasks/{a}/start", json={"visit_date": today}, headers=h).json()["task"]
    assert t["status"] == "in_work" and t["visit_planned"] == today and t["next_step"] == "resolve"
    assert not t["can_reschedule"]                                                          # в день выезда дату уже не поменять
    assert c.post(f"/api/real/tasks/{a}/reschedule", json={"visit_date": today}, headers=h).status_code == 409
    r = c.post(f"/api/real/tasks/{a}/cant", json={"comment": ""}, headers=h)
    assert r.status_code == 422 and "почему" in r.json()["detail"]
    r = c.post(f"/api/real/tasks/{a}/cant", json={"comment": "Подрядчик выйдет только через две недели"}, headers=h)
    assert r.status_code == 200 and r.json()["task"]["cant_comment"] and r.json()["task"]["status"] == "in_work"
    r = c.post(f"/api/real/tasks/{a}/resolve", json={"solved": False, "note": "Выдано предписание"}, headers=h)
    assert r.status_code == 422 and "повторного выезда" in r.json()["detail"]
    later = c.get("/api/real/tasks/my/calendar?days=4", headers=h).json()["days"][3]["date"]
    t = c.post(f"/api/real/tasks/{a}/resolve", json={"solved": False, "note": "Выдано предписание", "next_date": later}, headers=h).json()["task"]
    assert t["status"] == "in_work" and t["repeat"] and t["visit_planned"] == later and t["next_step"] == "resolve" and t["repeat_visit"]
    assert a in {x["task_id"] for x in c.get("/api/real/tasks/my", headers=h).json()["sections"]["scheduled"]}
    card = c.get(f"/api/real/tasks/{a}", headers=h).json()
    assert [(v["no"], v["outcome"]) for v in card["visits"]] == [(1, "not_solved"), (2, None)]

    c.post(f"/api/real/tasks/{b}/start", json={"visit_date": later}, headers=h)
    earlier = c.get("/api/real/tasks/my/calendar?days=2", headers=h).json()["days"][1]["date"]
    assert c.post(f"/api/real/tasks/{b}/reschedule", json={"visit_date": earlier}, headers=h).json()["task"]["visit_planned"] == earlier
    busy = c.get("/api/real/tasks/my/busy-days", headers=h).json()
    assert busy["limit"] == 3 and busy["days"][earlier] >= 1 and max(busy["days"].values()) <= 3
    assert c.post(f"/api/real/tasks/{b}/resolve", json={"solved": True, "note": "Устранено", "effort_mark": "easier"},
                  headers=h).json()["task"]["status"] == "done"
    after = c.get("/api/real/tasks/my", headers=h).json()["me"]
    assert after["points"] == before - new[1]["points"]                     # загрузка упала сразу
    assert b not in {x["task_id"] for x in _my(c, INSP1)}


def test_filters_keep_plan_groups(c):
    h = _h(c, INSP1)
    full = c.get("/api/real/tasks/my", headers=h).json()
    urgent = c.get("/api/real/tasks/my?severity=4", headers=h).json()
    assert urgent["shown"] <= full["shown"] and urgent["total"] == full["total"]
    for g in urgent["sections"].values():
        assert all(x["severity"] >= 4 for x in g)


def test_summary_and_next_day(c):
    worker = _h(c, INSP1)
    s = c.get("/api/real/tasks/summary", headers=worker).json()
    day = c.get("/api/real/tasks/my/calendar?days=1", headers=worker).json()["days"][0]
    assert s["mine"] > 0 and "review" not in s
    assert s["visits_today"] == len(day["first"]) + len(day["repeat"])
    s = c.get("/api/real/tasks/summary", headers=_h(c, ADMINISTRATOR)).json()
    assert s["review"] > 0 and s["out_of_scope"] >= 0
    assert c.post("/api/real/tasks/demo/next-day", headers=_h(c, ADMINISTRATOR)).status_code == 403
    r = c.post("/api/real/tasks/demo/next-day", headers=_h(c, ADMIN))
    assert r.status_code == 200 and r.json()["today"] > s["today"]


def test_no_applicant_email_in_events(app):
    con = sqlite3.connect(app[1] / "domovoy.db")
    try:
        assert con.execute("SELECT COUNT(*) FROM t_events WHERE reason LIKE '%@%'").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM t_tasks").fetchone()[0] > 0
    finally:
        con.close()


def test_letters_routes(c):
    ha, hi = _h(c, ADMINISTRATOR), _h(c, INSP1)
    tid = c.get("/api/real/tasks/review?limit=500", headers=ha).json()["items"][-1]["task_id"]
    body = {"task_id": tid, "to_kind": "municipality", "reply": "accepted"}
    assert c.post("/api/real/tasks/letters/reply", json=body, headers=hi).status_code == 403      # инспектор ответ не отмечает
    r = c.post("/api/real/tasks/letters/reply", json=body, headers=ha)
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    assert c.post("/api/real/tasks/letters/reply", json={**body, "reply": "maybe"}, headers=ha).status_code == 422
    assert c.get("/api/real/tasks/my/letters", headers=hi).status_code in (404, 422)     # письма — только у администратора
    assert c.get("/api/real/tasks/letters/unparsed", headers=hi).status_code == 403
    r = c.post("/api/real/tasks/letters/incoming", json={"subject": "Вопрос", "body": "Когда ответите?"}, headers=ha)
    assert r.status_code == 200 and r.json()["parsed"] is False
    assert len(c.get("/api/real/tasks/letters/unparsed", headers=ha).json()["items"]) == 1
    assert c.post("/api/real/tasks/letters/send", json={"limit": 5}, headers=ha).json()["ok"] is True


def test_district_directory_and_inspector_districts(c):
    ha, hi = _h(c, ADMINISTRATOR), _h(c, INSP1)
    assert c.get("/api/real/districts", headers=hi).status_code == 403
    d = c.get("/api/real/districts", headers=ha).json()
    assert len(d["districts"]) == 3 and d["all"] >= 3 and d["without_district"] == 0      # вымышленный город: кварталы у трёх больших
    mun = max(d["districts"], key=lambda m: len(d["districts"][m]))
    quarters = d["districts"][mun] + ["Южный квартал"]
    r = c.post("/api/real/districts", json={"municipality": mun, "street_name": "улица Выдуманная", "district": quarters[0]}, headers=ha)
    assert r.status_code == 200 and r.json()["street_key"] == "выдуманная"
    row = c.get("/api/real/districts?q=Выдуманная", headers=ha).json()["items"][0]
    assert row["district"] == quarters[0] and row["manual"]
    c.post("/api/real/districts", json={"municipality": mun, "street_name": "Выдуманная", "district": quarters[1]}, headers=ha)
    assert c.get("/api/real/districts?q=Выдуманная", headers=ha).json()["items"][0]["district"] == quarters[1]
    assert c.post("/api/real/districts/delete", json={"municipality": mun, "street_key": "выдуманная"}, headers=ha).status_code == 200
    assert c.get("/api/real/districts?q=Выдуманная", headers=ha).json()["total"] == 0
    assert c.post("/api/real/districts", json={"municipality": mun, "street_name": " ", "district": "x"}, headers=ha).status_code == 422

    people = c.get("/api/real/tasks/load", headers=ha).json()["inspectors"]
    big = next(i for i in people if "Орлова" in i["name"])            # закреплён за большим муниципалитетом, район уже указан
    assert big["territories"] and big["districts"] and set(big["districts"]) <= set(d["districts"][big["territories"][0]])
    assert c.get("/api/real/tasks/my", headers=hi).json()["my_districts"] == big["districts"]
    meta = c.get("/api/meta", headers=hi).json()
    assert meta["work_districts"] == big["districts"]
    assert meta["territories"] == sorted(big["territories"])
    assert c.get("/api/meta", headers=ha).json()["work_districts"] == []
    own = d["districts"][big["territories"][0]]
    r = c.post(f"/api/real/inspectors/{big['user_id']}", json={"districts": own[:2]}, headers=ha)
    assert r.status_code == 200 and r.json()["districts"] == sorted(own[:2])
    assert c.get("/api/meta", headers=hi).json()["work_districts"] == sorted(own[:2])
    assert c.post(f"/api/real/inspectors/{big['user_id']}", json={"districts": ["Чужой район"]}, headers=ha).status_code == 422
    plain = next(i for i in people if not any(t in d["districts"] for t in i["territories"]))      # у его муниципалитета районов нет
    r = c.post(f"/api/real/inspectors/{plain['user_id']}", json={"districts": own[:1]}, headers=ha)
    assert r.status_code == 422 and "закреплён муниципалитет" in r.json()["detail"]
    assert c.post(f"/api/real/inspectors/{plain['user_id']}", json={"districts": []}, headers=ha).status_code == 200


def test_kaliningrad_street_directory_seed():
    from domovoy.real.districts import Resolver, norm_street, seed_data
    data = seed_data()
    assert data["municipality"] == "Калининград" and len(data["streets"]) > 900
    assert data["districts"] == ["Ленинградский район", "Московский район", "Центральный район"]
    r = Resolver([("Калининград", s["key"], s["district"]) for s in data["streets"] if s["district"]])
    assert r.get("Калининград", "А.Невского") == r.get("Калининград", "улица Александра Невского") == "Ленинградский район"
    assert r.get("Калининград", "УлКрасная") == "Центральный район" and r.get("Гурьевский округ", "Красная") is None
    assert norm_street("Пр-кт. Ленинский") == norm_street("Ленинский проспект") == "ленинский"


def test_demo_inspectors_start_without_overdue_tasks(tmp_path, monkeypatch):
    """Учебные данные: у инспектора нет истёкших сроков, пропущенных выездов и больше трёх выездов в день."""
    c, _ = make(tmp_path, monkeypatch, True)
    for n in range(1, 7):
        r = c.get("/api/real/tasks/my", headers=_h(c, (f"inspektor{n}@anisim-site.ru", "worker123"))).json()
        rows = [x for g in r["sections"].values() for x in g]
        assert rows and not r["sections"]["unknown"], n
        for x in rows:
            assert x["days_left"] >= 0 and not x["visit_late"] and not x["visit_overdue_days"], (n, x["task_id"])
        per_day: dict = {}
        for x in rows:
            if x["status"] == "in_work":
                per_day[x["visit_planned"]] = per_day.get(x["visit_planned"], 0) + 1
        assert max(per_day.values()) <= 3, (n, per_day)


def test_absence_with_term_api(c):
    admin = _h(c, ADMINISTRATOR)
    load = c.get("/api/real/tasks/load", headers=admin).json()
    who = next(i for i in load["inspectors"] if i["tasks"] > 0 and not i["absent"])
    until = (date.fromisoformat(load["today"]) + timedelta(days=5)).isoformat()
    url = f"/api/real/inspectors/{who['user_id']}/absence"
    assert c.post(url, json={"kind": "sick", "date_until": until, "reason": "Больничный лист"}, headers=_h(c, INSP1)).status_code == 403
    assert c.post(url, json={"kind": "sick", "date_until": until, "reason": ""}, headers=admin).status_code == 422
    look = c.post(url, json={"kind": "sick", "date_until": until, "dry_run": True}, headers=admin).json()
    assert look["dry_run"] and look["left"] == who["tasks"]
    res = c.post(url, json={"kind": "sick", "date_until": until, "reason": "Больничный лист"}, headers=admin).json()
    assert res["ok"] and res["active"] and len(res["cancelled"]) == len(look["cancelled"])
    row = next(i for i in c.get("/api/real/tasks/load", headers=admin).json()["inspectors"] if i["user_id"] == who["user_id"])
    assert row["absent"] and row["away"]["kind_name"] == "Больничный" and row["tasks"] == who["tasks"]
    assert c.post(f"/api/real/inspectors/{who['user_id']}", json={"absent": False}, headers=admin).status_code == 200
    row = next(i for i in c.get("/api/real/tasks/load", headers=admin).json()["inspectors"] if i["user_id"] == who["user_id"])
    assert not row["absent"] and row["away"] is None


def test_house_tasks_8b(c):
    """Спека 5, пункт 8б: история заявок и решений внутри дома."""
    admin = _h(c, ADMINISTRATOR)
    # берём дом, у которого есть заявки
    rows = c.get("/api/real/tasks/review?limit=500", headers=admin).json()["items"]
    assert rows, "в демо-базе есть заявки на рассмотрении"
    house_id = rows[0]["house_id"]
    assert house_id is not None

    r = c.get(f"/api/real/houses/{house_id}/tasks", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()

    assert body["house"]["house_id"] == house_id
    assert isinstance(body["total"], int) and body["total"] >= 0
    assert set(body["counts"]) == {"resolved", "not_resolved", "unknown", "in_work"}
    assert sum(body["counts"].values()) == body["total"]
    assert body["avg_days"] is None or isinstance(body["avg_days"], (int, float))

    for it in body["items"]:
        assert set(it) >= {"task_id", "date", "theme", "severity", "severity_name", "repeat_appeal",
                           "repeat_visit", "solved_by", "days_spent", "outcome", "outcome_name",
                           "status", "result", "result_text", "close_reason", "visits", "files"}
        assert it["outcome"] in ("resolved", "not_resolved", "unknown", "in_work")
        assert it["outcome_name"] in ("решено", "не решено", "неизвестно", "в работе")
        assert 1 <= it["severity"] <= 5
        assert isinstance(it["repeat_appeal"], bool) and isinstance(it["repeat_visit"], bool)
        assert isinstance(it["visits"], list) and isinstance(it["files"], list)
        for v in it["visits"]:
            assert set(v) >= {"no", "planned_for", "arrived_at", "outcome", "note"}

    # fresher first
    dates = [it["date"] for it in body["items"] if it["date"]]
    assert dates == sorted(dates, reverse=True), "заявки отсортированы свежие сверху"


def test_house_tasks_8b_roles(c):
    """Только сотрудники видят историю дома."""
    ha, hi = _h(c, ADMINISTRATOR), _h(c, INSP1)
    rows = c.get("/api/real/tasks/review?limit=500", headers=ha).json()["items"]
    hid = rows[0]["house_id"]

    assert c.get(f"/api/real/houses/{hid}/tasks", headers=ha).status_code == 200
    assert c.get(f"/api/real/houses/{hid}/tasks", headers=hi).status_code == 200
    assert c.get(f"/api/real/houses/{hid}/tasks").status_code == 401
    assert c.get(f"/api/real/houses/{hid}/tasks", headers=_h(c, ("user@anisim-site.ru", "user123"))).status_code == 403

    assert c.get("/api/real/houses/999999/tasks", headers=ha).status_code == 404


def test_worker_reassign_admin(c):
    """Админ может переназначить жалобу другому сотруднику (Обработка жалоб)."""
    admin = _h(c, ADMINISTRATOR)
    # берём любую не закрытую жалобу
    res = c.get("/api/worker/complaints", headers=admin)
    assert res.status_code == 200, res.text
    items = res.json()["items"]
    assert items, "в демо-базе есть жалобы"
    open_complaint = next(i for i in items if i["status"] != "resolved")
    cid = open_complaint["complaint_id"]

    # админ переназначает на другого работника (берём любого активного работника, не текущего)
    workers = [u for u in items if u.get("worker_name")]
    # ищем другого работника из списка пользователей через админ-эндпоинт (только роль admin)
    admin_h = _h(c, ("anisim@anisim-site.ru", "admin123"))
    all_users = c.get("/api/admin/users", headers=admin_h).json()["items"]
    target_pool = [u for u in all_users if u["active"] and u["role"] != "user" and u["user_id"] != int(open_complaint.get("worker_id") or 0)]
    assert target_pool, "в демо-базе есть другой работник"
    target = target_pool[0]

    r = c.post(
        f"/api/worker/complaints/{cid}/reassign",
        json={"worker_id": target["user_id"], "reason": "Перегрузка, передаю коллеге"},
        headers=admin,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert int(body["worker_id"]) == target["user_id"]
    assert body["worker_name"] == target["full_name"]
    assert body.get("reassign_reason") == "Перегрузка, передаю коллеге"

    # проверка, что обновилось в списке
    updated = c.get("/api/worker/complaints", headers=admin).json()["items"]
    row = next(i for i in updated if i["complaint_id"] == cid)
    assert int(row["worker_id"]) == target["user_id"]
    assert row["worker_name"] == target["full_name"]


def test_worker_reassign_not_worker_forbidden(c):
    """Работник не может переназначать жалобы."""
    hi = _h(c, INSP1)
    res = c.get("/api/worker/complaints", headers=hi)
    assert res.status_code == 200
    items = res.json()["items"]
    cid = items[0]["complaint_id"]

    r = c.post(
        f"/api/worker/complaints/{cid}/reassign",
        json={"worker_id": items[0].get("worker_id") or 1, "reason": "тест"},
        headers=hi,
    )
    assert r.status_code == 403


def test_worker_reassign_already_assigned(c):
    """Нельзя переназначить на того же сотрудника."""
    admin = _h(c, ADMINISTRATOR)
    res = c.get("/api/worker/complaints", headers=admin)
    items = res.json()["items"]
    # берём жалобу, которая уже взята в работу
    assigned = next((i for i in items if i.get("worker_id") and i["status"] != "resolved"), None)
    if assigned is None:
        pytest.skip("нет взятой в работе жалобы для проверки")
    cid = assigned["complaint_id"]
    current = int(assigned.get("worker_id") or 0)

    r = c.post(
        f"/api/worker/complaints/{cid}/reassign",
        json={"worker_id": current, "reason": "тест"},
        headers=admin,
    )
    assert r.status_code == 422, r.text


def test_worker_reassign_resolved_forbidden(c):
    """Нельзя переназначить закрытую жалобу."""
    admin = _h(c, ADMINISTRATOR)
    res = c.get("/api/worker/complaints", headers=admin)
    items = res.json()["items"]
    closed = next((i for i in items if i["status"] == "resolved"), None)
    assert closed, "в демо-базе есть закрытая жалоба"

    r = c.post(
        f"/api/worker/complaints/{closed['complaint_id']}/reassign",
        json={"worker_id": 1, "reason": "тест"},
        headers=admin,
    )
    assert r.status_code == 409, r.text
