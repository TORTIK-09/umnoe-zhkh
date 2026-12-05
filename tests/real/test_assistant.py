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
            assert all(any(x["to"] == o or (o != "/" and x["to"].startswith(o + "/")) for o in own) for x in a["links"]), (role, question, a["links"])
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
    assert "ведёт главный админ" in ask(c, ADMINISTRATOR, "где создать пользователя")["text"][0]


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
    assert "Сообщите администратору" in ask(c, INSP, "как отметить больничный")["text"][0]   # инспектору — его путь
    assert ask(c, ADMIN, "где нагрузка инспекторов")["links"][0]["to"] == "/tasks/load"
    assert ask(c, USER, "у меня течёт крыша")["links"][0]["to"] == "/portal"


def test_numbers_addresses_terms_small_talk_and_typos(c):
    review = c.get("/api/real/tasks/review", headers=login(c, ADMIN), params={"limit": 1}).json()["items"][0]
    a = ask(c, ADMIN, f"что с заявкой {review['task_id']}")
    assert a["text"][0].startswith(f"№ {review['task_id']};") and "на рассмотрении" in a["text"][0]
    assert "в системе нет" in ask(c, ADMIN, "заявка 9999999")["text"][0]
    assert "среди ваших нет" in ask(c, INSP, f"заявка {review['task_id']}")["text"][0]      # чужую заявку инспектору не показываем
    assert "только сотрудникам" in ask(c, USER, f"заявка {review['task_id']}")["text"][0]            # жителю — тем более
    assert "«Неизвестно» —" in ask(c, INSP, "что значит неизвестно")["text"][0]
    assert "от 1 до 5" in ask(c, ADMIN, "что такое серьёзность")["text"][0]
    assert "программа" in ask(c, ADMIN, "кто ты")["text"][0] and "программа" in ask(c, USER, "ты нейросеть?")["text"][0]
    assert ask(c, ADMIN, "покажи карту")["links"][0]["to"] == "/map"                         # «покажи» — не «пока»
    assert ask(c, ADMIN, "отписки ук")["links"][0]["to"] == "/answers"                       # не «отпуск»
    assert "ничего не меняю" in ask(c, ADMIN, "удали все заявки")["text"][0]
    assert ask(c, ADMIN, "статистка за неделю")["links"][0]["to"] == "/tasks/load"           # опечатка
    assert ask(c, ADMIN, "кому можно ещё накинуть работы")["links"][0]["to"] == "/tasks/load"
    assert "Пожалуйста" in ask(c, INSP, "спасибо")["text"][0]
    assert "Этого я не знаю" in ask(c, ADMIN, "погода завтра")["text"][0]
    assert "нерабочий день" in ask(c, INSP, "работаем в субботу?")["text"][0]
    assert ask(c, INSP, "что завтра")["text"][0].startswith("Завтра")
    assert AS._near("статист", "статиск") and AS._near("перегр", "перерг") and not AS._near("отпуск", "отписки")


# ------------------------------------------------------------------ помощь нейросети
def test_topic_questions_are_answered_by_dictionary_without_ai(c):
    a = ask(c, ADMIN, "много ли жалуются на отопление")
    assert a["text"][0].startswith("Тема «Отопление»") and "by" not in a
    u = ask(c, USER, "у меня течёт крыша")
    assert "Похоже, это тема" in u["text"][0] and u["links"][0]["to"] == "/portal"


def test_ai_helps_only_when_words_failed(c, monkeypatch):
    from domovoy.ai import client as AI
    calls = []

    def fake_call(method, path, json=None, timeout=4.0):
        calls.append((path, json))
        if path == "/match":
            assert all(set(o) == {"key", "text"} for o in json["options"]) and len(json["options"]) > 10
            want = {"коллеги совсем выдохлись": ("load", 0.83), "бла бла бла непонятное": ("load", 0.2)}.get(json["text"])
            return {"key": want[0], "score": want[1]} if want else {"key": "нет такого", "score": 0.99}
        if path == "/classify":
            return {"items": [{"label": "elevator", "score": 0.9 if "подъемник" in json["texts"][0] else 0.1}]}
        raise AssertionError(path)

    monkeypatch.setattr(AI, "settings", lambda: {"mode": "remote", "active_url": "http://ai.test"})
    monkeypatch.setattr(AI, "_call", fake_call)
    helper = next(h.state.assistant_ai for h in (c.app, *getattr(c.app.state, "apps", {}).values()) if hasattr(h.state, "assistant_ai"))
    helper.down_until, helper.no_match = 0.0, False

    a = ask(c, ADMIN, "кто перегружен")                                    # слова сработали — нейросеть не трогаем
    assert "by" not in a and calls == []
    a = ask(c, ADMIN, "коллеги совсем выдохлись")                                  # слова не помогли — выбрала нейросеть, ответил алгоритм
    assert a["by"] == "ai" and a["links"][0]["to"] == "/tasks/load" and a["text"][0].startswith("Инспекторов — ")
    a = ask(c, ADMIN, "бла бла бла непонятное")                            # нейросеть не уверена — честное «не знаю»
    assert "by" not in a and "Этого я не знаю" in a["text"][0]
    a = ask(c, ADMIN, "что там с подъемником")                             # намерения нет, но тему нейросеть назвала
    assert a["by"] == "ai" and a["text"][0].startswith("Тема «Лифт")
    assert "Этого я не знаю" in ask(c, ADMIN, "совсем другое дело")["text"][0]   # выдуманный ключ не принимается

    def broken(method, path, json=None, timeout=4.0):
        calls.append((path, None))
        raise AI.AIError("Служба нейросети не ответила вовремя")

    monkeypatch.setattr(AI, "_call", broken)
    calls.clear()
    assert "Этого я не знаю" in ask(c, ADMIN, "коллеги совсем выдохлись")["text"][0]      # сбой — работаем без неё
    n = len(calls)
    ask(c, ADMIN, "коллеги совсем выдохлись")
    assert len(calls) == n and helper.down_until > 0                              # и минуту к службе не ходим

    def old_service(method, path, json=None, timeout=4.0):
        if path == "/match":
            raise AI.AIError("Служба нейросети ответила ошибкой 404")
        return {"items": [{"label": "roof", "score": 0.95}]}

    monkeypatch.setattr(AI, "_call", old_service)
    helper.down_until = 0.0
    a = ask(c, ADMIN, "сверху капает")                                            # старая служба: только тема
    assert a["by"] == "ai" and helper.no_match and a["text"][0].startswith("Тема «Кров")


# ------------------------------------------------------------------ большой прогон: вопрос → что должно быть в ответе
CASES = {
    "worker": (INSP, [
        ("как открыть заявку", "нажмите на заявку в списке"), ("как взять заявку в работу", "«Взять в работу»"),
        ("можно ли перенести на завтра", "«Перенести дату»"), ("как отменить выезд", "сам инспектор не может"),
        ("никого не было дома", "«Выезда не было»"), ("не доехал до адреса", "«Выезда не было»"),
        ("как закрыть заявку", "«Проблема решена»"), ("куда загрузить предписание", "«Не решена»"),
        ("как назначить повторный выезд", "дату следующего выезда"), ("у меня завал", "«Не успеваю»"),
        ("ухожу на больничный", "Сообщите администратору"), ("хочу в отпуск", "Отпуска система не ведёт"),
        ("это не моя заявка", "сам не может"), ("почему мне дали эту заявку", "по закреплённому району"),
        ("как отфильтровать по серьёзности", "«Фильтры»"), ("сколько выездов можно в день", "не больше трёх"),
        ("чем повторный выезд отличается от повторного обращения", "«Повторное обращение» —"),
        ("как считается срок", "в рабочих днях"), ("какое сегодня число", "В системе сегодня"),
        ("как выйти", "«Выйти»"), ("как включить тёмную тему", "«Оформление»"), ("с чего начать", "Начните с этих"),
        ("сколько я закрыл за неделю", "За семь дней вы закрыли"), ("кто перегружен", "только администраторам"),
        ("сколько заявок на рассмотрении", "только администраторам"), ("где настройки", "только главному админу"),
        ("что ты умеешь", "Меня можно спросить"), ("ничего не понимаю", "Коротко о работе"), ("ок", "Хорошо"),
        ("how to open task", "на русском"), ("asdasd", "Не понял"), ("всё плохо", "Этого я не знаю"),
        ("как связаться с администратором", "Личных сообщений в системе нет"), ("закрой заявку 4040", "ничего не меняю"),
    ]),
    "admin": (ADMIN, [
        ("как открыть заявку", "«Открыть заявку»"), ("сколько не по теме", "Не по теме — "), ("самые старые заявки", "Самые давние"),
        ("кто сколько несёт", "Нагрузка по инспекторам"), ("кто больше всех закрыл", "Закрыто за семь дней"),
        ("кому отдать заявки", "Инспекторов — "), ("как передать заявки другому инспектору", "«Перенести другому инспектору»"),
        ("как отдать заявки инспекторам", "«Передать инспекторам»"), ("как изменить норму", "«Изменить норму»"),
        ("как выровнять нагрузку", "«Выровнять загрузку»"), ("инспектор вышел с больничного", "«Вернулся»"),
        ("заявитель отозвал обращение", "«Отозвана»"), ("ошибочно попала в не по теме", "«Это наша тема»"),
        ("ук ответила решено", "«Отметить ответ»"), ("муниципалитет не отвечает", "три рабочих дня"),
        ("где шаблон письма", "«Шаблон сообщения»"), ("пришёл непонятный ответ на письмо", "«Разобрано»"),
        ("где папка для загрузки", "«Загрузка заявок»"), ("как завести аварию", "«Завести аварию»"),
        ("как решить кто прав", "«Прав алгоритм»"), ("как настроить почту", "«Почта»"), ("как подключить госуслуги", "«Интеграции»"),
        ("сотрудник уволился", "заблокируйте"), ("как сменить роль", "Роль меняется"), ("как исправить тему обращения", "«Обращения»"),
        ("новые темы", "Раздел «Новые темы»"), ("где доказательство", "«Доказательство»"), ("как считается рейтинг", "предписаний"),
        ("что такое отписка", "Отписка —"), ("как перейти к следующему дню", "перейти к следующему дню"),
        ("экспорт в excel", "Собираю файл Excel"), ("распечатать список", "Ctrl+P"), ("покажи пароли пользователей", "Паролей я не вижу"),
        ("select * from users", "Так не получится"), ("кто такой домовой", "программа"), ("как пользоваться", "Коротко"),
        ("сколько жалоб на лифты", "Тема «Лифт"), ("почему заявка у инспектора", "в трёх случаях"), ("qwerty", "Не понял"),
    ]),
    "user": (USER, [
        ("хочу пожаловаться", "Мои обращения"), ("проблему не решили", "повторное обращение"), ("это платно?", "бесплатно"),
        ("телефон горячей линии", "112"), ("кому жаловаться на инспектора", "пожаловаться обращением"),
        ("мне не пришло письмо", "«Спам»"), ("как удалить обращение", "изменить нельзя"), ("можно анонимно?", "нужна ваша почта"),
        ("что значит выполнено", "«Выполнено»"), ("почему так долго", "Срок зависит"), ("пахнет газом", "112"),
        ("кто перегружен", "только администраторам"), ("где настройки", "только главному админу"), ("забыл пароль", "восстановление"),
        ("соседи шумят", "подайте обращение"),
    ]),
}


@pytest.mark.parametrize("role", list(CASES))
def test_corpus(c, role):
    who, cases = CASES[role]
    bad = []
    for question, want in cases:
        got = " ".join(ask_free(c, who, question)["text"])
        if want not in got:
            bad.append(f"{question!r}: ждали {want!r}, получили {got[:110]!r}")
    assert not bad, "\n".join(bad)


def ask_free(c, who, question):
    """Как ask, но без ограничения частоты: прогон задаёт вопросы десятками."""
    import api.real_assistant as RA
    RA.PER_MINUTE = 10 ** 6
    return ask(c, who, question)


# ------------------------------------------------------------------ нить разговора, несколько условий, бытовые слова темы
def talk(c, who, *questions):
    """Разговор: каждый следующий вопрос уходит с тем, что помощник запомнил из прошлого ответа."""
    import api.real_assistant as RA
    RA.PER_MINUTE = 10 ** 6
    h, ctx, out = login(c, who), None, []
    for q in questions:
        r = c.post("/api/real/assistant/ask", headers=h, json={"question": q, "path": "", "ctx": ctx})
        assert r.status_code == 200, r.text
        a = r.json()
        ctx = a.get("ctx")
        out.append(" ".join(a["text"]))
    return out


def test_everyday_topic_words():
    assert AS.topic_group("что с водой") == "water" and AS.topic_group("как там отопление") == "heating"
    assert AS.topic_group("что по лифтам") == "elevator" and AS.topic_group("погода завтра") == "other"


def test_several_conditions_in_one_question(c):
    con_name = talk(c, ADMIN, "кто сколько несёт")[0].split(":")[1].split("—")[0].strip()      # фамилия первого инспектора в списке
    surname = next(w for w in con_name.split() if len(w) >= 5 and w.lower() not in ("инспектор",))
    a = talk(c, ADMIN, f"просроченные заявки {surname} по отоплению")[0]
    assert surname[:5] in a and "росроченные" in a and "тема «Отопление»" in a
    b = talk(c, ADMIN, "серьёзные заявки по воде")[0]
    assert b.startswith("Серьёзные") and "тема «Вода и канализация»" in b
    w = talk(c, INSP, "новые по лифтам")[0]
    assert w.startswith("Новые, выезд не назначен; тема «Лифт»")
    assert "нажмите «Открыть заявку»" in talk(c, ADMIN, "как открыть заявку")[0]                # «как…» в отбор не уходит


def test_conversation_keeps_the_thread(c):
    surname = next(w for w in talk(c, ADMIN, "кто сколько несёт")[0].split(":")[1].split("—")[0].split() if len(w) >= 5 and w != "Инспектор")
    a = talk(c, ADMIN, f"что у {surname}", "а у неё что просрочено?", "а серьёзные?", "а по отоплению")
    assert "открытых заявок —" in a[0] and surname[:5] in a[1] and "росроченные" in a[1]
    assert "ерьёзные" in a[2] and surname[:5] in a[2] and "тема «Отопление»" in a[3] and surname[:5] in a[3]
    b = talk(c, ADMIN, "что с водой", "а серьёзные", "а на лифты")
    assert b[0].startswith("Тема «Вода") and "тема «Вода и канализация»" in b[1] and "тема «Лифт»" in b[2]
    assert "Про кого вы?" in talk(c, ADMIN, "кто перегружен", "а у неё?")[1]
    h = talk(c, ADMIN, "как открыть заявку", "а закрыть", "а отклонить?")
    assert "«Открыть заявку»" in h[0] and "закрывает ответ исполнителя" in h[1] and "«Отклонить»" in h[2]
    i = talk(c, INSP, "как перенести выезд", "а отменить")
    assert "«Перенести дату»" in i[0] and "сам инспектор не может" in i[1]
    n = talk(c, INSP, "что завтра", "а в пятницу")
    assert n[0].startswith("Завтра") and "пятница" in n[1]
    assert "ничего не меняю" in talk(c, ADMIN, "отклони заявку 5")[0]


def test_periods_are_read_from_words():
    from datetime import date as D
    today = D(2026, 11, 17)                                                        # вторник
    P = lambda q: AS.period(q, today)                                              # noqa: E731
    assert P("что пришло вчера") == (D(2026, 11, 16), D(2026, 11, 16))
    assert P("заявки за 10 дней") == (D(2026, 11, 7), today) and P("за последние 2 недели") == (D(2026, 11, 3), today)
    assert P("за прошлый месяц") == (D(2026, 10, 1), D(2026, 10, 31)) and P("в этом месяце") == (D(2026, 11, 1), today)
    assert P("на прошлой неделе") == (D(2026, 11, 9), D(2026, 11, 15)) and P("на этой неделе") == (D(2026, 11, 16), today)
    assert P("заявки в октябре") == (D(2026, 10, 1), D(2026, 10, 31)) and P("в декабре") == (D(2025, 12, 1), D(2025, 12, 31))
    assert P("с 1 по 10 ноября") == (D(2026, 11, 1), D(2026, 11, 10)) and P("в мае") == (D(2026, 5, 1), D(2026, 5, 31))
    assert P("кто перегружен") is None and P("как открыть заявку") is None and P("заявка в работе") is None


def test_place_address_period_and_subject_change(c):
    rows = c.get("/api/real/tasks/review", headers=login(c, ADMIN), params={"limit": 200}).json()["items"]
    mun = next(i["municipality"] for i in rows if i["municipality"] and len(i["municipality"].split()[0]) >= 6)
    word = mun.split()[0]
    a = talk(c, ADMIN, f"заявки по {word[:-2]}ому округу", "а серьёзные", "а за прошлый месяц")
    assert a[0].startswith(mun) and a[1].startswith("Серьёзные") and mun in a[1] and "по 3" in a[2] and mun in a[2]
    assert "Поступившие с 1 " in talk(c, ADMIN, "сколько заявок пришло за прошлый месяц")[0]
    assert "За семь дней" in " ".join(talk(c, ADMIN, "сколько закрыли за неделю"))             # итог недели — сводкой, не списком
    assert "За семь дней вы закрыли" in talk(c, INSP, "сколько я закрыл за неделю")[0]
    names = [w for w in talk(c, ADMIN, "кто сколько несёт")[0].replace("Нагрузка по инспекторам:", "").split() if len(w) >= 6 and w[0].isupper() and w != "Инспектор"]
    first, second = names[0], next(n for n in names if n[:5] != names[0][:5])
    b = talk(c, ADMIN, f"что у {first}", "а серьёзные?", f"а у {second}", "а его заявки по отоплению", "а всё по нему")
    assert "ерьёзные" in b[1] and first[:5] in b[1]
    assert "открытых заявок —" in b[2] and second[:5] in b[2] and "ерьёзные" not in b[2]      # другой человек — прежнее уточнение снято
    assert "тема «Отопление»" in b[3] and second[:5] in b[3]
    assert "открытых заявок —" in b[4] and second[:5] in b[4]                                    # «всё» — снова весь человек
    assert "Про кого вы?" in talk(c, ADMIN, "кто перегружен", "а его заявки?")[1]
    d = talk(c, ADMIN, f"закрытые {first} за 10 дней")[0]
    assert first[:5] in d and "закрытые; с " in d


# ------------------------------------------------------------------ выгрузка в Excel
def _ask_raw(c, who, question, ctx=None):
    import api.real_assistant as RA
    RA.PER_MINUTE = RA.EXPORTS_PER_MINUTE = 10 ** 6
    r = c.post("/api/real/assistant/ask", headers=login(c, who), json={"question": question, "path": "", "ctx": ctx})
    assert r.status_code == 200, r.text
    return r.json()


def _book(c, who, spec):
    import io

    import openpyxl
    r = c.post("/api/real/assistant/export", headers=login(c, who), json={"export": spec})
    assert r.status_code == 200, r.text
    assert "spreadsheetml" in r.headers["content-type"] and ".xlsx" in r.headers["content-disposition"]
    return openpyxl.load_workbook(io.BytesIO(r.content))


def test_export_follows_the_answer(c):
    a = _ask_raw(c, ADMIN, "серьёзные заявки по воде")
    assert a["export"] == {"what": "tasks", "f": {"group": "water", "kind": "urgent"}}
    ws = _book(c, ADMIN, a["export"])["Заявки"]
    rows = list(ws.iter_rows(min_row=4, values_only=True))
    n = int(a["text"][0].split("—")[-1].split()[0])
    assert len(rows) == n and "тема «Вода и канализация»" in ws["A1"].value
    assert [c_.value for c_ in ws[3]][:5] == ["№", "Адрес", "Округ", "Район", "Тема"]
    assert all(r[4] == "Вода и канализация" and r[5] >= 4 for r in rows)
    assert not any("@" in str(v) for r in rows for v in r)                                   # почты заявителей в файле нет

    b = _ask_raw(c, ADMIN, "выгрузи в excel заявки за прошлый месяц по отоплению")
    assert "Собираю файл Excel" in b["text"][0] and b["export"]["auto"] is True and b["export"]["f"]["group"] == "heating" and "from" in b["export"]["f"]
    follow = _ask_raw(c, ADMIN, "выгрузи это в excel", a["ctx"])                             # «это» — то, о чём только что говорили
    assert follow["export"]["f"] == a["export"]["f"] and "auto" not in a["export"]
    assert _ask_raw(c, ADMIN, "скачать статистику")["export"] == {"what": "stats", "auto": True}
    assert _ask_raw(c, ADMIN, "выгрузи нагрузку инспекторов")["export"] == {"what": "load", "auto": True}
    assert "build" in _ask_raw(c, ADMIN, "привет")
    assert _ask_raw(c, ADMIN, "кто сколько несёт")["export"] == {"what": "load"}
    assert "export" not in _ask_raw(c, ADMIN, "как открыть заявку") and "export" not in _ask_raw(c, ADMIN, "просроченные заявки по лифтам за вчера")

    load = _book(c, ADMIN, {"what": "load"})["Нагрузка"]
    assert load["A3"].value == "Инспектор" and load.max_row >= 4
    stats = _book(c, ADMIN, {"what": "stats"})
    assert stats.sheetnames == ["Состояния", "Темы", "По дням"] and stats["По дням"].max_row == 33


def test_export_respects_roles(c):
    mine = _ask_raw(c, INSP, "выгрузи мои заявки в excel")
    assert mine["export"]["what"] == "tasks"
    ws = _book(c, INSP, {"what": "tasks", "f": {"insp": 999999}})["Заявки"]                  # чужого инспектора подставить нельзя
    names = {r[12] for r in ws.iter_rows(min_row=4, values_only=True)}
    assert len(names) == 1 and ws.max_row >= 4
    h = login(c, INSP)
    assert c.post("/api/real/assistant/export", headers=h, json={"export": {"what": "load"}}).status_code == 403
    assert c.post("/api/real/assistant/export", headers=h, json={"export": {"what": "нет такого"}}).status_code == 422
    assert c.post("/api/real/assistant/export", headers=login(c, USER), json={"export": {"what": "tasks", "f": {}}}).status_code == 403
    assert c.post("/api/real/assistant/export", json={"export": {"what": "tasks"}}).status_code == 401
    assert "export" not in _ask_raw(c, USER, "выгрузи заявки в excel")
