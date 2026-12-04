"""Тесты спеки 2: разбор ответов ведомств и поиск случаев."""
import json

import pandas as pd
import pytest

from domovoy.real import answers as ans_mod

DAY = "2026-01-01"


def outcome(text, day=DAY):
    return ans_mod.parse_answer(text, day)["outcome"]


# ------------------------------------------------------------------ исходы
def test_outcome_order_first_match():
    # «выполнены» и «запланирован» в одном ответе: основной исход — первый по таблице, done
    r = ans_mod.parse_answer("Работы выполнены, ремонт площадки запланирован на следующий год.", DAY)
    assert r["outcome"] == "done"
    assert json.loads(r["outcomes_all"]) == ["done", "promise"]

    assert outcome("Ремонт запланирован на II квартал.") == "promise"
    assert outcome("") == "empty" and outcome(None) == "empty" and outcome("   ") == "empty"
    assert outcome("Обращение рассмотрено. Ответ направлен.") == "formal"
    assert outcome("Ваше обращение направлено в другую организацию.") == "redirect"
    assert outcome("В ходе выезда нарушений не выявлено.") == "refusal"
    assert outcome("Согласно правилам благоустройства уборку дворовой территории "
                   "организует собственник земельного участка, на котором расположен дом.") == "explain"


@pytest.mark.parametrize("text,expected", [
    ("Специалистами подрядной организации работы по ремонту кровли выполнены в полном объёме.", "done"),
    ("Протечка устранена в тот же день.", "done"),
    ("Наружное освещение восстановлено.", "done"),
    ("Мусор с контейнерной площадки вывезен.", "done"),
    ("Подрядчиком проведены работы по покосу травы.", "done"),
    ("Работы по ремонту кровли будут выполнены во втором квартале.", "promise"),
    ("Ремонт подъезда включён в план работ на следующий год.", "promise"),
    ("Работы планируется провести при наличии финансирования.", "promise"),
    ("Ваше обращение перенаправлено в управляющую компанию для рассмотрения по компетенции.", "redirect"),
    ("По данному вопросу Вам необходимо обратиться в управляющую организацию.", "redirect"),
    ("Данный вопрос не относится к компетенции администрации округа.", "redirect"),
    ("Принять меры не представляется возможным, поскольку территория находится в частной собственности.", "refusal"),
    ("Оснований для проведения внеплановой проверки не имеется.", "refusal"),
    ("Ремонт дороги в этом году не запланирован.", "refusal"),
])
def test_outcome_dictionary(text, expected):
    assert outcome(text) == expected


@pytest.mark.parametrize("text", [
    "На момент проверки нарушение не устранено, управляющей организации направлено требование.",
    "Работы по ремонту кровли подрядчиком до настоящего времени не были выполнены.",
    "Освещение на указанном участке улицы до настоящего времени не восстановлено.",
])
def test_negation_is_not_done(text):
    r = ans_mod.parse_answer(text, DAY)
    assert r["outcome"] != "done" and "done" not in json.loads(r["outcomes_all"])


def test_future_is_promise_not_done():
    r = ans_mod.parse_answer("Работы по ремонту кровли будут выполнены до 15.06.2026.", DAY)
    assert r["outcome"] == "promise" and json.loads(r["outcomes_all"]) == ["promise"]


def test_short_answer_with_substance_is_not_formal():
    assert outcome("Ваше обращение рассмотрено. Работы выполнены.") == "done"
    assert outcome("Ответ во вложении") == "formal"


def test_no_function_shadows_builtin():
    assert not hasattr(ans_mod, "dict")
    assert dict(a=1) == {"a": 1}


# ------------------------------------------------------------------ дата ответа
def test_answer_date_from_text():
    r = ans_mod.parse_answer("По состоянию на 17.01.2026 контейнерная площадка убрана.", DAY)
    assert (r["answer_date"], r["answer_date_source"]) == ("2026-01-17", "text")
    assert r["due_date"] is None                      # «по состоянию на» — не срок обещания


def test_answer_date_default_estimate():
    r = ans_mod.parse_answer("Обращение рассмотрено.", DAY)
    assert r["due_date"] is None
    assert (r["answer_date"], r["answer_date_source"]) == ("2026-01-31", "estimate")


@pytest.mark.parametrize("text", [
    "Работы будут выполнены до 15.06.2026.",
    "Работы будут выполнены до конца мая 2026 года.",
    "Работы запланированы на II квартал 2026 года.",
    "Недостатки будут устранены в течение 10 рабочих дней.",
])
def test_deadline_is_not_answer_date(text):
    r = ans_mod.parse_answer(text, DAY)
    assert r["due_date"] is not None
    assert (r["answer_date"], r["answer_date_source"]) == ("2026-01-31", "estimate")


def test_answer_date_before_appeal_is_ignored():
    r = ans_mod.parse_answer("По состоянию на 01.03.2024 дом обслуживала другая организация.", DAY)
    assert r["answer_date_source"] == "estimate"


# ------------------------------------------------------------------ срок обещания
@pytest.mark.parametrize("text,due", [
    ("Работы будут выполнены до 15.06.2026.", "2026-06-15"),
    ("Выдано предостережение, нарушения необходимо устранить в срок до 01.03.2026.", "2026-03-01"),
    ("Работы будут выполнены до 15 июня.", "2026-06-15"),
    ("Работы будут выполнены до 15 июня 2027 года.", "2027-06-15"),
    ("До конца мая 2026 года покрытие будет восстановлено.", "2026-05-31"),
    ("Работы будут выполнены до конца мая.", "2026-05-31"),
    ("Работы будут выполнены до конца февраля.", "2026-02-28"),
    ("Ремонт запланирован до конца текущего года.", "2026-12-31"),
    ("Ремонт площадки запланирован на II квартал 2026 года.", "2026-06-30"),
    ("Работы будут выполнены во II квартале 2026.", "2026-06-30"),
    ("Работы запланированы на 2-й квартал.", "2026-06-30"),
    ("Работы запланированы на 3 квартал 2026 года.", "2026-09-30"),
    ("Работы будут выполнены в четвёртом квартале 2026 года.", "2026-12-31"),
])
def test_due_date_kinds(text, due):
    assert ans_mod.parse_answer(text, DAY)["due_date"] == due


def test_due_date_year_is_nearest_not_earlier_than_answer():
    # обращение в июне, «до конца мая» — это май следующего года
    assert ans_mod.parse_answer("Работы будут выполнены до конца мая.", "2026-06-20")["due_date"] == "2027-05-31"
    # дата ответа известна из текста и позже конца февраля — февраль следующего года
    r = ans_mod.parse_answer("По состоянию на 05.03.2026 работы не начаты, будут выполнены до конца февраля.",
                             "2026-02-20")
    assert r["answer_date"] == "2026-03-05" and r["due_date"] == "2027-02-28"


@pytest.mark.parametrize("text,days", [
    ("Недостатки будут устранены в течение 30 дней.", 30),
    ("Недостатки будут устранены в течение 30 дней", 30),
    ("Недостатки будут устранены в течении 30 дней.", 30),         # частая ошибка в слове
    ("Недостатки будут устранены в течение 10 рабочих дней.", 14),
    ("Недостатки будут устранены в течение 5 (пяти) рабочих дней, о чём сообщим.", 7),
    ("Недостатки будут устранены в течение месяца.", 30),
    ("Недостатки будут устранены в течение недели.", 7),
    ("Недостатки будут устранены в течение 2 недель.", 14),
])
def test_due_date_relative_counts_from_answer_date(text, days):
    r = ans_mod.parse_answer(text, DAY)
    answered = pd.Timestamp(r["answer_date"])
    assert r["due_date"] == (answered + pd.Timedelta(days=days)).date().isoformat()
    # дата ответа из текста — срок считается от неё
    r = ans_mod.parse_answer("По состоянию на 10.01.2026 работы не начаты. " + text, DAY)
    assert r["due_date"] == (pd.Timestamp("2026-01-10") + pd.Timedelta(days=days)).date().isoformat()


def test_no_due_date_without_deadline_or_promise():
    assert ans_mod.parse_answer("Работы будут выполнены при наличии финансирования.", DAY)["due_date"] is None
    # «в течение 30 дней со дня получения» — порядок обжалования, а не срок обещания
    r = ans_mod.parse_answer("Работы будут выполнены. Возражение можно подать в течение 30 дней со дня получения.", DAY)
    assert r["due_date"] is None
    # срок есть только у обещаний
    assert ans_mod.parse_answer("Мусор вывезен. Жалобу можно подать в течение 10 дней.", DAY)["due_date"] is None
    # дата раньше обращения — не срок
    assert ans_mod.parse_answer("Работы будут выполнены, прежний срок до 01.06.2025 отменён.", DAY)["due_date"] is None


# ------------------------------------------------------------------ цитата и личные данные
@pytest.mark.parametrize("text,trigger", [
    ("Уважаемая Вера Константиновна! " + "Комитет рассмотрел Ваше обращение о состоянии двора и сообщает следующее. " * 4
     + "Работы по ремонту покрытия будут выполнены до 15.06.2026. " + "Дополнительно сообщаем о порядке работ. " * 5,
     "будут выполнены"),
    ("Мусор вывезен. Фото прилагаем.", "вывезен"),
    ("Комитет сообщает. " * 20 + "В ходе выезда нарушений не выявлено.", "не выявлено"),
])
def test_evidence_is_fragment_with_trigger(text, trigger):
    r = ans_mod.parse_answer(text, DAY)
    assert r["evidence"] and len(r["evidence"]) <= 200
    assert r["evidence"] in text                       # цитата действительно из этого ответа
    assert trigger in r["evidence"]


def test_evidence_for_secondary_promise():
    text = "Мусор вывезен. Ремонт контейнерной площадки будет выполнен до 15.06.2026."
    r = ans_mod.parse_answer(text, DAY)
    assert r["outcome"] == "done" and "вывезен" in r["evidence"]
    assert "будет выполнен" in ans_mod.evidence_for(text, "promise")


@pytest.mark.parametrize("greeting", [
    "Уважаемый(ая)Иванова Мария Петровна!",
    "Уважаемый(ая) Иванова Мария Петровна! ",
    "Добрый день! Уважаемый Сергей Иванович, ",
    "Здравствуйте, Полина Яковлевна!\n",
    "Алина Витальевна, здравствуйте!",
    "УВАЖАЕМАЯ Мария Петровна!\n",
    "Орлов Михаил Яковлевич, № [скрыто] ",
    "Уважаемая Мария Петровна\n",
])
def test_greeting_with_pseudonym_is_stripped(greeting):
    for body in ("Ваше обращение рассмотрено.",                               # формальный: цитата — начало текста
                 "Освещение во дворе дома восстановлено.",
                 "Согласно правилам благоустройства уборку территории организует собственник участка."):
        r = ans_mod.parse_answer(greeting + body, DAY)
        ev = r["evidence"] or ""
        for word in ("Иванова", "Мария", "Петровна", "Сергей", "Иванович", "Полина", "Яковлевна", "Алина",
                     "Витальевна", "Орлов", "Михаил", "Уважаем", "УВАЖАЕМ", "дравствуйте", "Добрый"):
            assert word not in ev, (greeting, ev)
        shown = ans_mod.strip_greetings(greeting + body)
        assert shown == body, (greeting, shown)


def test_signature_is_stripped():
    text = "Освещение восстановлено.\nС уважением, председатель комитета Петров Пётр"
    assert ans_mod.strip_greetings(text) == "Освещение восстановлено."
    assert "Петров" not in ans_mod.parse_answer(text, DAY)["evidence"]


def test_only_name_gives_no_evidence():
    r = ans_mod.parse_answer("Орлов Михаил Яковлевич, № [скрыто]", DAY)
    assert r["outcome"] == "formal" and r["evidence"] is None


# ------------------------------------------------------------------ организация, меры, кто отвечал
def test_org_needs_legal_form():
    assert ans_mod.parse_answer("Работы выполнены ООО «УКЛР».", DAY)["org_raw"] == "ООО «УКЛР»"
    assert ans_mod.parse_answer('Работы выполнены МБУ "Чистота".', DAY)["org_raw"] == 'МБУ "Чистота"'
    # просто слова в кавычках — не организация
    assert ans_mod.parse_answer("Обращение поступило через «Платформу обратной связи» округа «Город Калининград».",
                                DAY)["org_raw"] is None
    # ИП не берём: за ним имя человека; берём следующую организацию
    assert ans_mod.parse_answer("Уборку ведёт ИП «Сидоров А. А.», вывоз — АО «ЕСОО».", DAY)["org_raw"] == "АО «ЕСОО»"
    assert ans_mod.parse_answer("Уборку ведёт ИП «Сидоров А. А.».", DAY)["org_raw"] is None
    assert ans_mod.parse_answer("Письмо направлено в ООО «[скрыто]».", DAY)["org_raw"] is None


def test_measures_extraction():
    r = ans_mod.parse_answer("Выдано предписание и проведена внеплановая проверка.", DAY)
    assert r["measures"] == ["предписание", "внеплановая проверка"]
    assert "предостережение" in ans_mod.parse_answer("Обществу объявлено предостережение.", DAY)["measures"]


def test_answered_by_start_of_text():
    r = ans_mod.parse_answer("Министерство регионального контроля (надзора) Калининградской области сообщает.", DAY)
    assert r["answered_by"] == "министерство регионального контроля"
    r = ans_mod.parse_answer("Уважаемая Мария Петровна! Администрация округа рассмотрела обращение.", DAY)
    assert r["answered_by"] == "администрация округа"
    assert ans_mod.parse_answer("МБУ «Чистота» сообщает: мусор вывезен.", DAY)["answered_by"] == "иное"


def test_parse_answers_frame():
    df = pd.DataFrame({"appeal_id": [1, 2], "date": [DAY, DAY], "answer": ["Мусор вывезен.", None]})
    out = ans_mod.parse_answers(df)
    assert list(out.columns) == ans_mod.OUTCOME_COLS
    assert list(out["outcome"]) == ["done", "empty"]
    assert json.loads(out["measures"][0]) == []


# ------------------------------------------------------------------ случаи
def row(appeal_id, day, oc, due=None, person=1, voice=None, answered=None, allc=None, serial=0, group="roof", house=10):
    return {"appeal_id": appeal_id, "house_id": house, "group_code": group, "person_id": person,
            "voice_id": voice if voice is not None else appeal_id, "date": day, "outcome": oc,
            "outcomes_all": json.dumps(allc if allc is not None else [oc]), "due_date": due,
            "answer_date": answered, "serial": serial}


def cases_of(*rows):
    return ans_mod.find_cases(pd.DataFrame(list(rows))).to_dict("records")


def test_broken_promise_after_due_plus_14():
    c = cases_of(row(1, "2026-01-01", "promise", due="2026-01-10"), row(2, "2026-01-30", "explain"))
    assert len(c) == 1 and c[0]["kind"] == "broken_promise"
    assert (c[0]["first_appeal_id"], c[0]["next_appeal_id"]) == (1, 2)
    assert c[0]["due_date"] == "2026-01-10" and c[0]["days_after"] == 20      # дней после срока


def test_broken_promise_before_due_not_case():
    assert cases_of(row(1, "2026-01-01", "promise", due="2026-02-01"), row(2, "2026-01-20", "explain")) == []
    # в пределах 14 дней после срока — тоже ещё не случай
    assert cases_of(row(1, "2026-01-01", "promise", due="2026-02-01"), row(2, "2026-02-15", "explain")) == []


def test_broken_promise_looks_past_early_complaint():
    # первая повторная жалоба подана до срока, вторая — после срока + 14 дней: случай по второй
    c = cases_of(row(1, "2026-01-01", "promise", due="2026-03-01"),
                 row(2, "2026-01-20", "explain"),
                 row(3, "2026-04-01", "explain"))
    assert [(x["kind"], x["first_appeal_id"], x["next_appeal_id"]) for x in c] == [("broken_promise", 1, 3)]
    assert c[0]["days_after"] == 31


def test_same_voice_is_not_a_new_complaint():
    assert cases_of(row(1, "2026-01-01", "promise", due="2026-01-10", voice=7),
                    row(2, "2026-02-20", "explain", voice=7)) == []


def test_promise_inside_done_answer_counts():
    c = cases_of(row(1, "2026-01-01", "done", due="2026-03-01", allc=["done", "promise"]),
                 row(2, "2026-06-01", "explain"))
    assert [x["kind"] for x in c] == ["broken_promise"]


def test_open_promise_counts_from_answer_date():
    # ответ 01.03, жалоба 20.05 — 80 дней после ответа (хотя 139 после обращения): не случай
    assert cases_of(row(1, "2026-01-01", "promise", answered="2026-03-01"), row(2, "2026-05-20", "explain")) == []
    c = cases_of(row(1, "2026-01-01", "promise", answered="2026-03-01"),
                 row(2, "2026-05-20", "explain"), row(3, "2026-06-15", "explain"))
    assert [(x["kind"], x["next_appeal_id"], x["days_after"]) for x in c] == [("open_promise", 3, 106)]
    assert c[0]["due_date"] is None
    # даты ответа нет — оценка: обращение + 30 дней
    assert cases_of(row(1, "2026-01-01", "promise"), row(2, "2026-04-20", "explain")) == []
    assert len(cases_of(row(1, "2026-01-01", "promise"), row(2, "2026-05-05", "explain"))) == 1


def test_returned_counts_from_answer_date():
    c = cases_of(row(1, "2026-01-01", "done", answered="2026-01-20"), row(2, "2026-03-15", "empty", person=2))
    assert [(x["kind"], x["days_after"]) for x in c] == [("returned", 54)]
    # 61-й день после ответа — уже не случай; жалоба до ответа — тоже
    assert cases_of(row(1, "2026-01-01", "done", answered="2026-01-20"), row(2, "2026-03-22", "explain")) == []
    assert cases_of(row(1, "2026-01-01", "done", answered="2026-01-20"), row(2, "2026-01-10", "explain")) == []
    # ранняя жалоба не мешает найти ту, что в окне
    c = cases_of(row(1, "2026-01-01", "done", answered="2026-01-20"),
                 row(2, "2026-01-10", "explain"), row(3, "2026-02-10", "explain"))
    assert [(x["kind"], x["next_appeal_id"]) for x in c] == [("returned", 3)]


def test_ignored_empty_within_90():
    c = cases_of(row(1, "2026-01-01", "empty"), row(2, "2026-01-15", "explain", person=2))
    assert [(x["kind"], x["days_after"]) for x in c] == [("ignored", 14)]
    assert cases_of(row(1, "2026-01-01", "formal"), row(2, "2026-05-15", "explain")) == []


def test_ping_pong_one_case_per_chain():
    c = cases_of(row(1, "2026-01-01", "redirect"), row(2, "2026-01-10", "redirect", person=2),
                 row(3, "2026-02-10", "redirect", person=3), row(4, "2026-03-10", "redirect"))
    assert len(c) == 1 and c[0]["kind"] == "ping_pong"
    assert (c[0]["first_appeal_id"], c[0]["next_appeal_id"]) == (1, 2)      # вторая переадресация
    assert c[0]["days_after"] == 9
    # одна переадресация или вторая позже 180 дней — не случай
    assert cases_of(row(1, "2026-01-01", "redirect")) == []
    assert cases_of(row(1, "2026-01-01", "redirect"), row(2, "2026-08-01", "redirect")) == []
    # другая группа тем — другая цепочка
    assert cases_of(row(1, "2026-01-01", "redirect"), row(2, "2026-01-10", "redirect", group="yard")) == []


def test_serial_applicant_flagged():
    c = cases_of(row(1, "2026-01-01", "done", answered="2026-01-10"),
                 row(2, "2026-02-15", "explain", person=2, serial=1))
    assert len(c) == 1 and c[0]["serial"] == 1          # серийность — у автора повторной жалобы


def test_no_cases_without_house():
    assert cases_of(row(1, "2026-01-01", "empty", house=None), row(2, "2026-01-15", "explain", house=None)) == []


def test_case_ids_are_unique():
    c = cases_of(row(1, "2026-01-01", "empty"), row(2, "2026-01-15", "empty"), row(3, "2026-01-25", "explain"))
    assert [x["case_id"] for x in c] == list(range(1, len(c) + 1)) and len(c) >= 2


# ------------------------------------------------------------------ запись в базу
def test_build_answers_writes_tables_indexes_and_honest_proof(tmp_path):
    from sqlalchemy import create_engine, text

    a = pd.DataFrame([
        {"appeal_id": 1, "date": "2026-01-01", "house_id": 10, "group_code": "roof", "person_id": 1, "voice_id": 1,
         "answer": "Ремонт кровли будет выполнен до 01.02.2026."},
        {"appeal_id": 2, "date": "2026-03-01", "house_id": 10, "group_code": "roof", "person_id": 2, "voice_id": 2,
         "answer": "Кровля отремонтирована."},
        {"appeal_id": 3, "date": "2026-03-05", "house_id": None, "group_code": "yard", "person_id": 3, "voice_id": 3,
         "answer": None},
    ])
    m = a.merge(ans_mod.parse_answers(a), on="appeal_id")
    m["serial"] = 0
    eng = create_engine(f"sqlite:///{(tmp_path / 'x.db').as_posix()}")
    proof = ans_mod.build_answers(m, eng)
    ans_mod.build_answers(m, eng)                                   # повторный запуск заменяет таблицы
    with eng.connect() as con:
        assert con.execute(text("SELECT COUNT(*) FROM a_outcomes")).scalar() == 3
        kinds = [r[0] for r in con.execute(text("SELECT kind FROM a_cases"))]
        indexed = {r[0] for r in con.execute(text(
            "SELECT tbl_name || '.' || name FROM sqlite_master WHERE type = 'index'"))}
        report = json.loads(con.execute(text("SELECT report FROM a_proof")).scalar())
    eng.dispose()
    assert kinds == ["broken_promise"]
    assert {"a_outcomes.ix_a_outcomes_appeal", "a_cases.ix_a_cases_house", "a_cases.ix_a_cases_kind"} <= indexed
    assert proof["by_outcome"]["promise"] == 1 and proof["by_outcome"]["done"] == 1 and proof["by_outcome"]["empty"] == 1
    assert proof["promises"] == 1 and proof["promises_with_due"] == 1
    assert proof["cases_by_kind"]["broken_promise"] == 1
    # точность не измерялась — отчёт не должен утверждать обратное
    assert report["accuracy_measured"] is False
    assert "не измерена" in report["note"] and "проверена на размеченной" not in report["note"]
