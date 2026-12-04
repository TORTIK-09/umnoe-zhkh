"""Закрепление территорий за ролями ниже админа и выключатель приёма жалоб от жителей."""
from __future__ import annotations

from tests.test_portal import ADMIN, CITIZEN, demo, login  # noqa: F401  (demo — фикстура)

INSPECTOR = ("admin@anisim-site.ru", "admin123")       # роль «администратор» — ниже главного админа


def _users(c, h) -> list[dict]:
    data = c.get("/api/admin/users", headers=h).json()
    return data["items"]


def _assign(c, territories: list[str]) -> dict:
    h = login(c, ADMIN)
    uid = next(u["user_id"] for u in _users(c, h) if u["email"] == INSPECTOR[0])
    r = c.post(f"/api/admin/users/{uid}/territories", json={"territories": territories}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _districts(c) -> list[str]:
    return c.get("/api/meta", headers=login(c, ADMIN)).json()["all_districts"]


def test_inspector_without_territories_sees_everything(demo):
    all_d = _districts(demo)
    m = demo.get("/api/meta", headers=login(demo, INSPECTOR)).json()
    assert m["districts"] == all_d and m["territories"] == []


def test_inspector_sees_only_assigned_territory(demo):
    all_d = _districts(demo)
    assert len(all_d) >= 2
    mine, other = all_d[0], all_d[1]
    assert _assign(demo, [mine])["territories"] == [mine]
    h = login(demo, INSPECTOR)
    m = demo.get("/api/meta", headers=h).json()
    assert m["districts"] == [mine] and m["territories"] == [mine]

    items = demo.get("/api/ranking", params={"limit": 500}, headers=h).json()["items"]
    assert items and {i["district"] for i in items} == {mine}
    # фильтр на чужой район ничего не открывает
    assert demo.get("/api/ranking", params={"district": other}, headers=h).json()["total"] == 0
    for g in demo.get("/api/plan", headers=h).json()["groups"]:
        assert g["district"] == mine

    everything = demo.get("/api/ranking", params={"limit": 500}, headers=login(demo, ADMIN)).json()["items"]
    foreign = next(i["house_id"] for i in everything if i["district"] == other)
    own = next(i["house_id"] for i in everything if i["district"] == mine)
    h = login(demo, INSPECTOR)
    assert demo.get(f"/api/houses/{own}", headers=h).status_code == 200
    assert demo.get(f"/api/houses/{foreign}", headers=h).status_code == 403
    assert demo.get(f"/api/houses/{foreign}/appeals", headers=h).status_code == 403
    r = demo.post(f"/api/houses/{foreign}/inspection", headers=h,
                  json={"date": m["date_max"], "result": "confirmed", "note": ""})
    assert r.status_code == 403

    feed = demo.get("/api/appeals", params={"limit": 200}, headers=h).json()["items"]
    own_houses = {i["house_id"] for i in everything if i["district"] == mine}
    assert feed and all(a["house_id"] in own_houses for a in feed)


def test_admin_is_never_restricted(demo):
    all_d = _districts(demo)
    _assign(demo, [all_d[0]])
    m = demo.get("/api/meta", headers=login(demo, ADMIN)).json()
    assert m["districts"] == all_d


def test_inspector_cannot_change_own_territory(demo):
    all_d = _districts(demo)
    _assign(demo, [all_d[0]])
    h = login(demo, INSPECTOR)
    me = demo.get("/api/profile", headers=h).json()
    me = me.get("user", me)
    r = demo.post("/api/profile", headers=h, json={
        "full_name": me["full_name"], "email": me["email"], "district": all_d[1], "current_password": INSPECTOR[1]})
    assert r.status_code == 200, r.text
    assert demo.get("/api/meta", headers=login(demo, INSPECTOR)).json()["territories"] == [all_d[0]]


def test_unknown_territory_is_rejected_and_only_admin_assigns(demo):
    h = login(demo, ADMIN)
    uid = next(u["user_id"] for u in _users(demo, h) if u["email"] == INSPECTOR[0])
    assert demo.post(f"/api/admin/users/{uid}/territories", json={"territories": ["Нет такого"]}, headers=h).status_code == 422
    h2 = login(demo, INSPECTOR)
    assert demo.post(f"/api/admin/users/{uid}/territories", json={"territories": []}, headers=h2).status_code == 403


def test_citizen_intake_is_off_unless_enabled(demo, monkeypatch):
    monkeypatch.delenv("DOMOVOY_CITIZEN_INTAKE", raising=False)
    assert demo.get("/api/auth/options").json()["citizen_intake"] is False
    h = login(demo, CITIZEN)
    r = demo.post("/api/portal/complaints", headers=h, json={"text": "Течёт крыша над пятым этажом уже неделю"})
    assert r.status_code == 403 and "отключён" in r.json()["detail"]
    r = demo.post("/api/auth/register", json={"email": "new@example.org", "password": "long-enough-1",
                                             "full_name": "Новый Житель"})
    assert r.status_code == 403
    monkeypatch.setenv("DOMOVOY_CITIZEN_INTAKE", "1")
    assert demo.get("/api/auth/options").json()["citizen_intake"] is True
