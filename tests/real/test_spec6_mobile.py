"""Спека 6: мобильное приложение — порт без своей логики. Проверяем, что серверу хватает одного заголовка
Authorization: Bearer (без ключа вкладки, без cookie, без браузерных заголовков) на весь сценарий инспектора,
и что есть история заявок дома (спека 5, пункт 8б)."""
from __future__ import annotations

import base64
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tests.test_portal import ADMIN, make

INSP = ("inspektor1@anisim-site.ru", "worker123")
APP_UA = {"user-agent": "DomovoyMobile/0.1 (Android 14)"}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    try:
        yield make(tmp_path_factory.mktemp("mobile"), mp, True)[0].app
    finally:
        mp.undo()


def phone(app, who) -> tuple[TestClient, dict]:
    """Клиент «как телефон»: свой User-Agent, никаких cookie и ключа вкладки — только Bearer."""
    c = TestClient(app, headers=APP_UA, cookies=None)
    r = c.post("/api/auth/login", json={"email": who[0], "password": who[1], "client": "mobile"})
    assert r.status_code == 200, r.text
    assert "set-cookie" not in r.headers                                   # приложению cookie не нужна и не ставится
    c.cookies.clear()
    return c, {"authorization": "Bearer " + r.json()["token"]}


def test_mobile_login_lasts_longer_and_needs_only_bearer(app):
    c = TestClient(app, headers=APP_UA)
    r = c.post("/api/auth/login", json={"email": INSP[0], "password": INSP[1], "client": "mobile"}).json()
    assert r["expires_in_days"] == 30 and r["token"]
    web = c.post("/api/auth/login", json={"email": INSP[0], "password": INSP[1]})
    assert "expires_in_days" not in web.json()                                   # вкладке браузера — как раньше, три дня
    c.cookies.clear()
    h = {"authorization": "Bearer " + r["token"]}
    assert c.get("/api/real/tasks/summary", headers=h).status_code == 200
    assert c.get("/api/real/tasks/summary").status_code == 401
    other = TestClient(app, headers={"user-agent": "OtherPhone/1.0"})          # украденный ключ на другом устройстве не работает
    assert other.get("/api/real/tasks/summary", headers=h).status_code == 401


def test_inspector_scenario_works_from_a_phone(app):
    """Сценарий приёмки из спеки 6: войти → взять в работу → «не решено» с фото → повторный выезд в календаре."""
    c, h = phone(app, INSP)
    my = c.get("/api/real/tasks/my", headers=h).json()
    today = date.fromisoformat(my["today"])
    new = [t for t in my["sections"]["new"] if t["next_step"] == "take"]
    assert new, "в учебных данных у инспектора есть новые заявки"
    t = new[0]
    card = c.get(f"/api/real/tasks/{t['task_id']}", headers=h).json()
    assert card["task_id"] == t["task_id"] and "history" in card and "can_reschedule" in card
    busy = c.get("/api/real/tasks/my/busy-days", headers=h).json()
    assert busy["limit"] == 3 and isinstance(busy["days"], dict)
    day = today
    for _ in range(40):                                                         # первый свободный рабочий день
        day += timedelta(days=1)
        r = c.post(f"/api/real/tasks/{t['task_id']}/start", headers=h, json={"visit_date": day.isoformat()})
        if r.status_code == 200:
            break
    assert r.status_code == 200, r.text
    assert r.json()["task"]["status"] == "in_work" and r.json()["task"]["next_step"] == "resolve"
    up = c.post("/api/real/files", headers=h, json={"task_id": t["task_id"], "name": "foto.png",
                                                    "content": base64.b64encode(PNG).decode()})
    assert up.status_code == 200, up.text
    again = day + timedelta(days=7)
    done = None
    for _ in range(40):
        done = c.post(f"/api/real/tasks/{t['task_id']}/resolve", headers=h, json={
            "solved": False, "note": "Течь не устранена, выдано предписание", "next_date": again.isoformat(),
            "file_ids": [up.json()["file_id"]]})
        if done.status_code == 200:
            break
        again += timedelta(days=1)
    assert done.status_code == 200, done.text
    month = c.get("/api/real/tasks/my/calendar", headers=h, params={"month": again.strftime("%Y-%m")}).json()
    cell = next(d for d in month["days"] if d["date"] == again.isoformat())
    assert any(x["task_id"] == t["task_id"] for x in cell["repeat"])            # повторный выезд виден в календаре
    assert c.get("/api/profile", headers=h).status_code == 200
    assert c.post("/api/auth/logout", headers=h).status_code == 200
    assert c.get("/api/real/tasks/my", headers=h).status_code == 401            # после выхода ключ не действует


def test_house_history(app):
    c, h = phone(app, INSP)
    my = c.get("/api/real/tasks/my", headers=h).json()
    t = next(x for items in my["sections"].values() for x in items if x.get("house_id") is not None)
    hist = c.get(f"/api/real/houses/{t['house_id']}/tasks", headers=h).json()
    assert hist["house_id"] == t["house_id"] and hist["address"] and hist["total"] == len(hist["items"]) >= 1
    mine = next(i for i in hist["items"] if i["task_id"] == t["task_id"])
    assert mine["open"] is True and mine["status_name"] and mine["group_name"] and "visits" in mine
    assert hist["open"] == sum(1 for i in hist["items"] if i["open"])
    assert not any("@" in str(v) for i in hist["items"] for v in i.values())    # почты заявителей в истории нет
    assert c.get("/api/real/houses/999999999/tasks", headers=h).status_code == 404
    assert TestClient(app, headers=APP_UA).get(f"/api/real/houses/{t['house_id']}/tasks").status_code == 401
    ca, ha = phone(app, ADMIN)
    assert ca.get(f"/api/real/houses/{t['house_id']}/tasks", headers=ha).json()["total"] == hist["total"]


def test_period_summary(app):
    """Сводка за период (ветка anisim/work): администратору — вся область и нагрузка, инспектору — без чужой нагрузки."""
    ca, ha = phone(app, ADMIN)
    s = ca.get("/api/real/summary", headers=ha, params={"period": "month"}).json()
    assert s["is_admin"] and s["date_from"] <= s["date_to"] and s["appeals_total"] >= 0
    assert len(s["daily_series"]) >= 28 and all(set(d) == {"date", "count"} for d in s["daily_series"])
    assert all(t["group_name"] for t in s["top_topics"]) and all(x["status_name"] for x in s["by_status"])
    custom = ca.get("/api/real/summary", headers=ha, params={"period": "custom", "date_from": "2026-01-01", "date_to": "2026-01-10"}).json()
    assert (custom["date_from"], custom["date_to"], len(custom["daily_series"])) == ("2026-01-01", "2026-01-10", 10)
    assert ca.get("/api/real/summary", headers=ha, params={"period": "custom", "date_from": "вчера", "date_to": "x"}).status_code == 422
    assert ca.get("/api/real/summary", headers=ha, params={"period": "век"}).status_code == 422
    ci, hi = phone(app, INSP)
    mine = ci.get("/api/real/summary", headers=hi, params={"period": "week"}).json()
    assert mine["is_admin"] is False and mine["inspector_load"] == []
    uid = ci.get("/api/profile", headers=hi).json()["user"]["user_id"]
    assert ci.get(f"/api/real/summary/inspector/{uid}", headers=hi).status_code == 403
    one = ca.get(f"/api/real/summary/inspector/{uid}", headers=ha, params={"period": "year"}).json()
    assert one["user_id"] == uid and one["total"] >= 0
    assert TestClient(app, headers=APP_UA).get("/api/real/summary").status_code == 401
