"""Письма: адрес муниципалитета, текст письма, разбор ответов, вход для агента, очередь отправки."""
from datetime import date

import pytest
from sqlalchemy import create_engine, text

from domovoy.real import letters as L
from domovoy.real import tasks as T

D = date(2026, 11, 9)


@pytest.fixture
def con(monkeypatch):
    monkeypatch.setenv("DOMOVOY_LETTERS_TO", "box@example.org")
    # Reload letters module to pick up new env var
    import importlib
    import domovoy.real.letters as L
    importlib.reload(L)
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE portal_users (user_id INTEGER PRIMARY KEY, full_name TEXT, role TEXT, active INTEGER, district TEXT)"))
        c.execute(text("CREATE TABLE houses (house_id INTEGER PRIMARY KEY, district TEXT, address TEXT)"))
        c.execute(text("CREATE TABLE appeals (appeal_id INTEGER PRIMARY KEY, day TEXT, house_id INTEGER, topic TEXT, "
                       "channel TEXT, text TEXT, raw_address TEXT, group_code TEXT, municipality TEXT)"))
        c.execute(text("INSERT INTO portal_users VALUES (1, 'Инспектор', 'worker', 1, NULL)"))
        c.execute(text("INSERT INTO houses VALUES (1, 'Балтийский округ', 'ул. Тестовая, д. 1')"))
        T.ensure_schema(c)
        yield c


def _task(c, i: int, group: str = "heating", mun: str = "Балтийский округ") -> dict:
    c.execute(text("INSERT INTO appeals VALUES (:i, :d, 1, 'other', 'portal', 'Холодные батареи третий день', NULL, :g, :m)"),
              {"i": i, "d": T.iso(D), "g": group, "m": mun})
    T.sync(c, D, lambda con, task: L.on_task_created(con, task))
    return dict(c.execute(text("SELECT * FROM t_tasks WHERE appeal_id = :i"), {"i": i}).mappings().first())


def test_letter_goes_to_the_municipality_of_the_address(con):
    t = _task(con, 1)
    row = con.execute(text("SELECT * FROM t_letters WHERE task_id = :t"), {"t": t["task_id"]}).mappings().first()
    assert row["to_kind"] == "municipality" and row["to_email"] == "box@example.org" and row["sent_at"] is None
    assert f"[Домовой #{t['task_id']} mun]" in row["subject"] and "Холодные батареи" in row["body"]
    assert row["answer_until"] == t["answer_until"]
    assert con.execute(text("SELECT COUNT(*) FROM t_letters WHERE to_kind = 'uk'")).scalar() == 0     # УК не пишем


def test_no_letter_for_out_of_scope_or_unknown_municipality(con):
    a = _task(con, 2, group="public")
    b = _task(con, 3, mun="Не указан")
    assert con.execute(text("SELECT COUNT(*) FROM t_letters")).scalar() == 0
    # "Не указан" municipality -> municipality skipped; no UK contact for house -> UK also skipped
    assert con.execute(text("SELECT COUNT(*) FROM t_events WHERE kind = 'letter_skipped' AND task_id = :t"), {"t": b["task_id"]}).scalar() == 2
    assert a["out_of_scope"] == 1


def test_all_municipalities_of_the_data_are_in_the_directory():
    assert len(L.municipalities()) == 22 and "Калининград" in L.municipalities() and "Не указан" not in L.municipalities()


@pytest.mark.parametrize("body, reply", [
    ("Решено. Отопление восстановлено.", "solved"),
    ("Не решено, вопрос не в нашем ведении.", "not_solved"),
    ("Вопрос не относится к полномочиям администрации.", "not_solved"),
    ("Принято, взяли в работу.", "accepted"),
    ("Нарушение устранено 10.11.2026.", "solved"),
    ("Проблема не устранена.", "not_solved"),
])
def test_parse_reply(body, reply):
    assert L.parse_reply("Re: [Домовой #17 mun] Обращение жителя", body) == {"task_id": 17, "to_kind": "municipality", "reply": reply}


def test_parse_reply_ignores_the_quoted_request_and_needs_a_label():
    quoted = "Принято.\n\n> В первой строке ответа напишите одно из трёх:\n> «решено» — проблема устранена;\n> «не решено» — устранить не удалось"
    assert L.parse_reply("Re: [Домовой #5 uk] Обращение", quoted) == {"task_id": 5, "to_kind": "uk", "reply": "accepted"}
    assert L.parse_reply("Re: Обращение жителя", "Решено") is None                 # без метки — в неразобранные
    assert L.parse_reply("Re: [Домовой #5 mun] Обращение", "Спасибо, посмотрим.") is None


def test_incoming_changes_state_and_keeps_unparsed(con):
    a, b = _task(con, 4), _task(con, 5)
    r = L.incoming(con, f"Re: [Домовой #{a['task_id']} mun] Обращение", "Решено.", D)
    assert r["parsed"] and r["status"] == "resolved_reply"
    r = L.incoming(con, f"Re: [Домовой #{b['task_id']} mun] Обращение", "Не решено.", D)
    assert r["status"] == "assigned"
    assert L.incoming(con, "Вопрос", "Когда ответите?", D) == {"parsed": False}
    assert L.incoming(con, "Re: [Домовой #99999 mun] x", "Решено", D) == {"parsed": False}      # такой заявки нет
    assert con.execute(text("SELECT COUNT(*) FROM t_unparsed")).scalar() == 2


def test_pending_and_mark_sent(con):
    t = _task(con, 6)
    todo = L.pending(con)
    assert [x["task_id"] for x in todo] == [t["task_id"]]
    L.mark_sent(con, [todo[0]["letter_id"]], D)
    assert L.pending(con) == []
    assert con.execute(text("SELECT COUNT(*) FROM t_events WHERE kind = 'letter_sent'")).scalar() == 1
