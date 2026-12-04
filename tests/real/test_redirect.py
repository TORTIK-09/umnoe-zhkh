"""Contract checks for the shared out-of-scope queue."""

from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
import sqlite3
from threading import Barrier

import pytest
from sqlalchemy import create_engine, text

from domovoy.real import redirect, tasks
from tests.test_portal import ADMIN, CITIZEN, WORKER, login, make

ROOT = "/api/real/tasks"


@pytest.mark.parametrize(("description", "outside"), [
    ("На муниципальной дороге большая яма.", True),
    ("У автобусной остановки не горят фонари.", True),
    ("Живу рядом с автобусной остановкой. Не начислили перерасчёт отопления за январь.", False),
    ("Прошу проверить светофор у перехода.", True),
    ("Во дворе не горит уличное освещение придомовой территории.", False),
    ("Во дворе не горит уличное освещение.", False),
    ("Светофор сломан. Также течёт кровля.", False),
    ("Светофор не работает, а в нашем дворе течёт крыша.", False),
    ("В подъезде на первом этаже нет света.", False),
    (None, False),
])
def test_keywords_use_location_and_keep_mixed_requests(description, outside):
    assert redirect.matches_keywords(description) == outside


def test_new_requests_get_scope_before_the_municipality_hook():
    today = date(2026, 11, 17)
    notified = []
    with create_engine("sqlite://").begin() as connection:
        tasks.ensure_schema(connection)
        connection.execute(text("CREATE TABLE houses (house_id INTEGER, district TEXT, address TEXT)"))
        connection.execute(text(
            "CREATE TABLE appeals (appeal_id INTEGER, day TEXT, house_id INTEGER, topic TEXT, "
            "channel TEXT, text TEXT, raw_address TEXT, group_code TEXT)"
        ))
        connection.execute(text(
            "INSERT INTO appeals (appeal_id, day, group_code, text) VALUES (:id, :day, :group, :description)"
        ), [
            {"id": 1, "day": today.isoformat(), "group": "electric", "description": "Светофор сломан."},
            {"id": 2, "day": today.isoformat(), "group": "electric", "description": "Светофор сломан, в подъезде нет света."},
            {"id": 3, "day": today.isoformat(), "group": "public", "description": "Нужна уборка."},
        ])
        assert tasks.sync(connection, today, lambda _, task: notified.append(task["appeal_id"])) == 3
        assert notified == [2]
        assert connection.execute(text(
            "SELECT appeal_id, status, out_of_scope, redirect_until FROM t_tasks ORDER BY appeal_id"
        )).fetchall() == [
            (1, "review", 1, "2026-11-24"),
            (2, "review", 0, None),
            (3, "review", 1, "2026-11-24"),
        ]


@pytest.fixture
def case(tmp_path, monkeypatch):
    client, folder = make(tmp_path, monkeypatch, True)
    staff = login(client, ("admin@anisim-site.ru", "admin123"))     # второй администратор; инспектору вкладка закрыта
    admin = login(client, ADMIN)
    today = date.fromisoformat(client.get(f"{ROOT}/summary", headers=admin).json()["today"])
    with sqlite3.connect(folder / "domovoy.db") as db:
        task_id, appeal_id = db.execute("SELECT task_id, appeal_id FROM t_tasks LIMIT 1").fetchone()
        db.execute(
            "UPDATE t_tasks SET status='review', out_of_scope=1, applicant_email=NULL, "
            "municipality='Условный округ', assignee_id=NULL, closed_at=NULL, self_answer=0, "
            "created_at=?, answer_until=?, redirect_until=? WHERE task_id=?",
            [(today - timedelta(days=7)).isoformat(), (today + timedelta(days=3)).isoformat(),
             today.isoformat(), task_id],
        )
        db.execute("UPDATE appeals SET text=? WHERE appeal_id=?", ("На светофоре не работает сигнал.", appeal_id))
    return client, folder / "domovoy.db", staff, admin, task_id, appeal_id


def test_queue_shared_and_draft_restricted(case):
    client, _, staff, admin, task_id, appeal_id = case
    citizen = login(client, CITIZEN)
    path = f"{ROOT}/out-of-scope?municipality=Условный округ"
    for headers in (staff, admin):
        response = client.get(path, headers=headers)
        assert response.status_code == 200
        [row] = response.json()["items"]
        assert row["task_id"] == task_id and row["days_left"] == 0
        assert {"applicant_email", "excerpt", "description", "evidence"}.isdisjoint(row)
    assert client.get(path, headers=citizen).status_code == 403
    assert client.get(path, headers={"x-enforce-auth": "1"}).status_code == 401
    inspector = login(client, WORKER)                    # «Не по теме» — только у администратора
    assert client.get(path, headers=inspector).status_code == 403
    assert client.get(f"{ROOT}/{task_id}/redirect-draft", headers=inspector).status_code == 403
    assert client.post(f"{ROOT}/{task_id}/redirected", headers=inspector, json={"without_notice": True}).status_code == 403
    assert client.post(f"{ROOT}/scope", headers=inspector, json={"ids": [task_id], "out_of_scope": False}).status_code == 403
    assert client.get(path + f"&q={appeal_id}", headers=staff).json()["total"] == 1
    assert client.get(path + "&q=нетсовпадений", headers=staff).json()["total"] == 0

    url = f"{ROOT}/{task_id}/redirect-draft"
    assert client.get(url, headers=citizen).status_code == 403
    response = client.get(url, headers=staff)
    draft = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert draft["applicant_email"] is None
    assert draft["draft_text"].startswith("Кому:\n")
    assert str(appeal_id) in draft["draft_text"] and "На светофоре" in draft["draft_text"]
    assert "компетентный орган" in draft["notice_text"] and "Условный округ" not in draft["notice_text"]
    assert client.get(f"{ROOT}/{task_id}", headers=inspector).status_code == 404
    assert task_id not in client.get(f"{ROOT}/review", headers=admin).json()["all_ids"]


def test_redirect_queues_edited_notice_and_prevents_duplicates(case):
    client, database, staff, admin, task_id, _ = case
    post = f"{ROOT}/{task_id}/redirected"
    email_path = f"{ROOT}/{task_id}/applicant-email"
    assert client.post(post, headers=staff, json={}).status_code == 422
    assert client.post(email_path, headers=staff, json={"applicant_email": "нет адреса"}).status_code == 422

    # A generated reserved test address, so no message can reach a real mailbox.
    address = f"synthetic-{task_id}" + chr(64) + "example.test"
    assert client.post(email_path, headers=staff, json={"applicant_email": address}).status_code == 200
    assert client.post(post, headers=staff, json={"expected_email": ""}).status_code == 409
    draft = client.get(f"{ROOT}/{task_id}/redirect-draft", headers=staff).json()
    assert draft["applicant_email"] == address
    body = {"notice_text": "Обращение направлено в компетентный орган.", "to_note": "Городская служба",
            "expected_email": address}
    response = client.post(post, headers=staff, json=body)
    assert response.json() == {"ok": True, "notice_queued": True}
    assert client.post(post, headers=admin, json=body).status_code == 404

    card = client.get(f"{ROOT}/{task_id}", headers=admin)
    assert card.json()["status"] == "redirected" and address not in card.text
    with sqlite3.connect(database) as db:
        notices = db.execute(
            "SELECT to_email, body, sent_at FROM t_letters WHERE task_id=? AND to_kind='applicant'", [task_id]
        ).fetchall()
        assert notices == [(address, body["notice_text"], None)]
        event = db.execute("SELECT source, actor_id, reason FROM t_events WHERE task_id=? AND kind='redirected'",
                           [task_id]).fetchall()
        assert len(event) == 1 and event[0][0] == "manual" and event[0][1] is not None
        assert event[0][2] == "Куда направили: Городская служба"


def test_only_explicit_permission_closes_without_notice(case):
    client, database, staff, _, task_id, _ = case
    url = f"{ROOT}/{task_id}/redirected"
    assert client.post(url, headers=staff, json={"without_notice": False}).status_code == 422
    response = client.post(url, headers=staff, json={"without_notice": True})
    assert response.json() == {"ok": True, "notice_queued": False}
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT status FROM t_tasks WHERE task_id=?", [task_id]).fetchone() == ("redirected",)
        assert not db.execute("SELECT 1 FROM t_letters WHERE task_id=? AND to_kind='applicant'", [task_id]).fetchall()
        assert db.execute("SELECT reason FROM t_events WHERE task_id=? AND kind='redirected' ORDER BY event_id DESC",
                          [task_id]).fetchone() == ("Сообщение заявителю не отправлено",)


@pytest.mark.parametrize(("local", "domain"), [
    ("resident", "example..test"),
    ("resident", "-example.test"),
    ("resi..dent", "example.test"),
])
def test_invalid_email_is_not_saved(case, local, domain):
    client, _, staff, _, task_id, _ = case
    address = local + chr(64) + domain
    response = client.post(f"{ROOT}/{task_id}/applicant-email", headers=staff, json={"applicant_email": address})
    assert response.status_code == 422
    assert client.get(f"{ROOT}/{task_id}/redirect-draft", headers=staff).json()["applicant_email"] is None


def test_explicit_no_notice_does_not_send_to_newly_saved_address(case):
    client, database, staff, admin, task_id, _ = case
    address = f"synthetic-{task_id}" + chr(64) + "example.test"
    assert client.post(f"{ROOT}/{task_id}/applicant-email", headers=admin, json={"applicant_email": address}).status_code == 200
    response = client.post(f"{ROOT}/{task_id}/redirected", headers=staff, json={"without_notice": True})
    assert response.status_code == 409
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT status FROM t_tasks WHERE task_id=?", [task_id]).fetchone() == ("review",)
        assert db.execute("SELECT COUNT(*) FROM t_letters WHERE task_id=? AND to_kind='applicant'",
                          [task_id]).fetchone() == (0,)


def test_two_staff_can_only_queue_one_notice(case):
    client, database, staff, admin, task_id, _ = case
    address = f"parallel-{task_id}" + chr(64) + "example.test"
    assert client.post(f"{ROOT}/{task_id}/applicant-email", headers=staff, json={"applicant_email": address}).status_code == 200
    ready = Barrier(2)

    def close(headers):
        ready.wait(timeout=5)
        return client.post(f"{ROOT}/{task_id}/redirected", headers=headers, json={"expected_email": address}).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(close, (staff, admin))) == [200, 404]
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT COUNT(*) FROM t_letters WHERE task_id=? AND to_kind='applicant'",
                          [task_id]).fetchone() == (1,)


def test_scope_can_be_corrected_in_both_directions(case):
    client, database, staff, admin, task_id, _ = case
    move = {"ids": [task_id], "out_of_scope": False}
    assert client.post(f"{ROOT}/scope", headers=login(client, CITIZEN), json=move).status_code == 403
    assert client.post(f"{ROOT}/scope", headers=staff, json=move).json()["changed"] == 1
    assert client.get(f"{ROOT}/{task_id}/redirect-draft", headers=admin).status_code == 404
    assert task_id in client.get(f"{ROOT}/review", headers=admin).json()["all_ids"]
    assert client.post(f"{ROOT}/scope", headers=admin, json={**move, "out_of_scope": True}).json()["changed"] == 1
    assert task_id not in client.get(f"{ROOT}/review", headers=admin).json()["all_ids"]
    with sqlite3.connect(database) as db:
        scope_events = db.execute("SELECT reason FROM t_events WHERE task_id=? AND kind='scope' ORDER BY event_id",
                                  [task_id]).fetchall()
        assert scope_events == [("Это наша тема",), ("Не наша тема",)]


def test_expired_request_leaves_queue_with_self_answer(case):
    client, database, staff, admin, task_id, _ = case
    assert client.get(f"{ROOT}/{task_id}/redirect-draft", headers=staff).json()["days_left"] == 0
    assert client.post(f"{ROOT}/demo/next-day", headers=admin).status_code == 200
    assert client.post(f"{ROOT}/{task_id}/redirected", headers=staff, json={"without_notice": True}).status_code == 404
    card = client.get(f"{ROOT}/{task_id}", headers=admin).json()
    assert card["status"] == "assigned" and card["self_answer"]
    with sqlite3.connect(database) as db:
        event = db.execute("SELECT reason FROM t_events WHERE task_id=? AND kind='promoted' ORDER BY event_id DESC",
                           [task_id]).fetchone()
        assert "отвечаем сами" in event[0]


def test_closing_and_queuing_notice_are_one_transaction(case, monkeypatch):
    client, database, staff, _, task_id, _ = case
    address = f"transaction-{task_id}" + chr(64) + "example.test"
    assert client.post(f"{ROOT}/{task_id}/applicant-email", json={"applicant_email": address},
                       headers=staff).status_code == 200

    def cannot_queue(*_args, **_kwargs):
        raise tasks.TaskError("Очередь недоступна")

    monkeypatch.setattr(tasks, "queue_letter", cannot_queue)
    response = client.post(f"{ROOT}/{task_id}/redirected", headers=staff, json={})
    assert response.status_code == 409
    with sqlite3.connect(database) as db:
        state = db.execute("SELECT status, closed_at FROM t_tasks WHERE task_id=?", [task_id]).fetchone()
        assert state == ("review", None)
        assert not db.execute("SELECT 1 FROM t_events WHERE task_id=? AND kind='redirected' AND actor_id IS NOT NULL",
                              [task_id]).fetchall()
