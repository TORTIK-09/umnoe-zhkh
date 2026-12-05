"""Помощник: понимает вопрос по словам, отвечает цифрами из системы, ведёт в раздел своей роли."""
from __future__ import annotations

import pytest

from domovoy.real import assistant as AS
from tests.test_portal import ADMIN, login, make

INSP = ("inspektor1@anisim-site.ru", "worker123")
ADMINISTRATOR = ("admin@anisim-site.ru", "admin123")
USER = ("user@anisim-site.ru", "user123")


def test_words_are_compared_without_endings():
    q = AS.stems("Кто из инспекторов перегружён?")
    assert AS.has(q, "перегр") and AS.has(q, "инспектор") and not AS.has(q, "нагруз") and not AS.has(q, "не")
    assert AS.plural(1, "заявка", "заявки", "заявок") == "1 заявка" and AS.tasks_word(12) == "12 заявок" and AS.tasks_word(23) == "23 заявки"


def test_sections_are_found_only_within_role():
    assert [s[0] for s in AS.find_sections(AS.stems("где настройки почты"), "admin")][0] == "/settings"
    assert AS.find_sections(AS.stems("где настройки почты"), "administrator") == []
    assert AS.find_sections(AS.stems("настройки"), "worker") == []
    assert AS.section_of("/tasks/load", "admin")[1] == "Нагрузка" and AS.section_of("/tasks/load", "worker") is None


@pytest.fixture(scope="module")
def c(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    try:
        yield make(tmp_path_factory.mktemp("assistant"), mp, True)[0]
    finally:
        mp.undo()


def ask(c, who, question, path=""):
    r = c.post("/api/real/assistant/ask", headers=login(c, who), json={"question": question, "path": path})
    assert r.status_code == 200, r.text
    return r.json()


def test_everyone_gets_an_answer_within_their_sections(c):
    assert c.post("/api/real/assistant/ask", json={"question": "привет"}).status_code == 401
    for who, role in ((INSP, "worker"), (ADMINISTRATOR, "administrator"), (ADMIN, "admin"), (USER, "user")):
        own = {s[0] for s in AS.allowed(role)}
        for question in ("привет", "что у меня сегодня", "кто перегружен", "где настройки почты", "как подать обращение",
                         "когда выходные", "абракадабра", ""):
            a = ask(c, who, question)
            assert a["text"] and all(isinstance(t, str) and t for t in a["text"]), (role, question)
            assert all(x["to"] in own for x in a["links"]), (role, question, a["links"])
            assert a["chips"] and question not in a["chips"]


def test_inspector_answers_come_from_his_tasks(c):
    a = ask(c, INSP, "Что у меня сегодня?")
    assert "Открытых заявок у вас" in a["text"][0] and a["links"][0]["to"] == "/tasks/my"
    assert ask(c, INSP, "когда ближайший выезд")["links"][0]["to"] == "/tasks/calendar"
    assert ask(c, INSP, "какие сроки горят")["links"][0]["to"] == "/tasks/my"
    assert "Сроки заявок считаются в рабочих днях" in ask(c, INSP, "когда выходные")["text"][-1]
    assert "Не понял" in ask(c, INSP, "кто перегружен")["text"][0] or ask(c, INSP, "кто перегружен")["links"] == []


def test_admin_answers_and_page_hint(c):
    a = ask(c, ADMIN, "сколько заявок на рассмотрении")
    assert a["text"][0].startswith("На рассмотрении — ") and a["links"][0]["to"] == "/tasks/review"
    assert ask(c, ADMIN, "кто перегружен?")["links"][0]["to"] == "/tasks/load"
    assert ask(c, ADMIN, "есть ли аварии")["links"][0]["to"] == "/tasks/accidents"
    assert "За семь дней" in " ".join(ask(c, ADMIN, "покажи статистику")["text"])
    assert ask(c, ADMIN, "что требует внимания")["text"]
    assert "«Нагрузка»" in " ".join(ask(c, ADMIN, "помощь", "/tasks/load")["text"])
    assert ask(c, ADMIN, "где создать пользователя")["links"][0]["to"] == "/admin"
    assert ask(c, ADMINISTRATOR, "где создать пользователя")["links"] == []


def test_citizen_and_limits(c):
    assert ask(c, USER, "как подать обращение")["links"][0]["to"] == "/portal"
    assert ask(c, USER, "что с моими обращениями")["links"][0]["to"] == "/portal"
    assert c.post("/api/real/assistant/ask", headers=login(c, USER), json={"question": "я" * 501}).status_code == 422


def test_how_to_questions_get_instructions_not_numbers(c):
    a = ask(c, ADMIN, "где загрузить заявки из excel")
    assert "Загрузить заявки из файла" in a["text"][0] and a["links"][0]["to"] == "/tasks/review"
    assert "Отметить отсутствие" in ask(c, ADMIN, "как отметить больничный инспектору")["text"][0]
    assert "за два дня" in ask(c, INSP, "как перенести выезд")["text"][0]
    assert "Не успеваю" in ask(c, INSP, "я не успеваю")["text"][0]
    assert ask(c, INSP, "как отметить больничный")["links"] == []                  # инспектору чужое не подсказываем
    assert ask(c, ADMIN, "где нагрузка инспекторов")["links"][0]["to"] == "/tasks/load"
    assert ask(c, USER, "у меня течёт крыша")["links"][0]["to"] == "/portal"
