"""API заявок инспектора: роли, список инспектора, «На рассмотрении», действия."""
from __future__ import annotations

import sqlite3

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
    g = r.json()["groups"]
    return g["today"] + g["tomorrow"] + g["later"]


def test_roles(c):
    assert c.get("/api/real/tasks/my", headers={"x-enforce-auth": "1"}).status_code == 401
    assert c.get("/api/real/tasks/review", headers=_h(c, INSP1)).status_code == 403
    assert c.get("/api/real/tasks/my", headers=_h(c, CITIZEN)).status_code == 403
    assert c.get("/api/real/tasks/my", headers=_h(c, ADMINISTRATOR)).status_code == 403
    assert c.get("/api/real/tasks/review", headers=_h(c, ADMINISTRATOR)).status_code == 200
    assert c.get("/api/real/tasks/review", headers=_h(c, ADMIN)).status_code == 200


def test_inspector_list_is_planned_and_explained(c):
    r = c.get("/api/real/tasks/my", headers=_h(c, INSP1)).json()
    rows = r["groups"]["today"] + r["groups"]["tomorrow"] + r["groups"]["later"]
    assert rows and r["groups"]["today"], "у учебного инспектора должны быть заявки на сегодня"
    assert r["me"]["points"] == sum(x["points"] for x in rows)
    for x in rows:
        assert x["status"] in ("assigned", "in_work") and x["why"] and 1 <= x["severity"] <= 5
        assert x["days_left"] is not None and x["address"] and x["group_name"]
        assert "applicant_email" not in x
    assert len(r["groups"]["today"]) <= len(rows)


def test_inspector_sees_only_own_tasks(c):
    mine = {x["task_id"] for x in _my(c, INSP1)}
    other = {x["task_id"] for x in _my(c, INSP2)}
    assert mine and other and not (mine & other)
    foreign = next(iter(other))
    h = _h(c, INSP1)
    assert c.get(f"/api/real/tasks/{foreign}", headers=h).status_code == 404
    assert c.post(f"/api/real/tasks/{foreign}/start", headers=h).status_code == 404
    assert c.post(f"/api/real/tasks/{foreign}/done", json={"result": "solved"}, headers=h).status_code == 404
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
    assert card["status"] == "assigned" and card["assignee"] and card["days_left"] == 30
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
    rows = [x for x in _my(c, INSP1) if x["status"] == "assigned"]
    a, b = rows[0]["task_id"], rows[1]["task_id"]
    before = c.get("/api/real/tasks/my", headers=h).json()["me"]["points"]

    assert c.post(f"/api/real/tasks/{a}/start", headers=h).json()["task"]["status"] == "in_work"
    assert c.post(f"/api/real/tasks/{a}/visited", headers=h).json()["task"]["visited_at"]
    r = c.post(f"/api/real/tasks/{a}/cant", json={"comment": ""}, headers=h)
    assert r.status_code == 422 and "почему" in r.json()["detail"]
    r = c.post(f"/api/real/tasks/{a}/cant", json={"comment": "Подрядчик выйдет только через две недели"}, headers=h)
    assert r.status_code == 200 and r.json()["task"]["cant_comment"] and r.json()["task"]["status"] == "in_work"
    assert a in {x["task_id"] for x in _my(c, INSP1)}                        # заявка осталась у инспектора

    assert c.post(f"/api/real/tasks/{b}/done", json={"result": "not_solved", "result_text": ""}, headers=h).status_code == 422
    assert c.post(f"/api/real/tasks/{b}/done", json={"result": "solved", "result_text": "Устранено", "effort_mark": "easier"},
                  headers=h).json()["task"]["status"] == "done"
    after = c.get("/api/real/tasks/my", headers=h).json()["me"]
    assert after["points"] == before - rows[1]["points"]                     # загрузка упала сразу
    assert b not in {x["task_id"] for x in _my(c, INSP1)}


def test_filters_keep_plan_groups(c):
    h = _h(c, INSP1)
    full = c.get("/api/real/tasks/my", headers=h).json()
    urgent = c.get("/api/real/tasks/my?severity=4", headers=h).json()
    assert urgent["shown"] <= full["shown"] and urgent["total"] == full["total"]
    for g in urgent["groups"].values():
        assert all(x["severity"] >= 4 for x in g)


def test_summary_and_next_day(c):
    s = c.get("/api/real/tasks/summary", headers=_h(c, INSP1)).json()
    assert s["mine"] > 0 and "review" not in s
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
    mine = c.get("/api/real/tasks/my/letters", headers=hi)
    assert mine.status_code == 200
    own = {x["task_id"] for x in _my(c, INSP1)}
    assert all(x["task_id"] in own and x["to_name"] and x["reply_name"] for x in mine.json()["items"])
    assert c.get("/api/real/tasks/my/letters", headers=ha).status_code == 403
    assert c.get("/api/real/tasks/letters/unparsed", headers=hi).status_code == 403
    r = c.post("/api/real/tasks/letters/incoming", json={"subject": "Вопрос", "body": "Когда ответите?"}, headers=ha)
    assert r.status_code == 200 and r.json()["parsed"] is False
    assert len(c.get("/api/real/tasks/letters/unparsed", headers=ha).json()["items"]) == 1
    assert c.post("/api/real/tasks/letters/send", json={"limit": 5}, headers=ha).json()["ok"] is True
