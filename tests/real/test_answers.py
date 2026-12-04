"""Тесты спеки 2: разбор ответов ведомств и поиск случаев."""
import pandas as pd

from domovoy.real import answers as ans_mod


def test_outcome_order_first_match():
    # «работы выполнены, запланировано» — первый подходящий по таблице — done
    r = ans_mod.parse_answer("Работы выполнены, ремонт запланирован на следующий год.", None)
    assert r["outcome"] == "done"

    # только «запланировано» — promise
    r = ans_mod.parse_answer("Запланировано на II квартал.", None)
    assert r["outcome"] == "promise"

    # пустой текст — empty
    r = ans_mod.parse_answer("", None)
    assert r["outcome"] == "empty"

    # формальный короткий ответ — formal
    r = ans_mod.parse_answer("Обращение рассмотрено. Ответ направлен.", "2026-01-01")
    assert r["outcome"] == "formal"

    # переадресация — redirect
    r = ans_mod.parse_answer("Направлено в другую организацию.", None)
    assert r["outcome"] == "redirect"

    # отказ — refusal
    r = ans_mod.parse_answer("Нарушений не выявлено.", None)
    assert r["outcome"] == "refusal"

    # ничего не подошло — explain
    r = ans_mod.parse_answer("В accordance с правилами всё в порядке.", None)
    assert r["outcome"] == "explain"


def test_negation_blocks_emergency():
    """«Запаха газа нет» — не авария (проверка negation в спеке 1, но раздел общий)."""
    # negation влияет на срочность (спека 1), а здесь проверяем, что разбор не ломается
    r = ans_mod.parse_answer("Запаха газа нет, всё в порядке.", None)
    assert r["outcome"] in ("formal", "explain")


def test_date_extraction_exact():
    r = ans_mod.parse_answer("Работы будут выполнены до 15.06.2026.", "2026-01-01")
    assert r["due_date"] == "2026-06-15"
    assert r["answer_date_source"] == "text"


def test_date_extraction_month_end():
    r = ans_mod.parse_answer("До конца мая 2026 будет устранено.", "2026-01-01")
    assert r["due_date"] == "2026-05-31"
    assert r["answer_date_source"] == "text"


def test_date_extraction_quarter():
    r = ans_mod.parse_answer("Включено в план на II квартал 2026 года.", "2026-01-01")
    assert r["due_date"] == "2026-06-30"
    assert r["answer_date_source"] == "text"


def test_date_extraction_working_days():
    r = ans_mod.parse_answer("В течение 10 рабочих дней будет устранено.", "2026-01-01")
    assert r["answer_date_source"] == "estimate"
    assert r["due_date"] is not None


def test_date_extraction_calendar_days():
    r = ans_mod.parse_answer("В течение 30 дней будет устранено.", "2026-01-01")
    assert r["answer_date_source"] == "estimate"
    assert r["due_date"] is not None


def test_date_default_estimate():
    r = ans_mod.parse_answer("Обращение рассмотрено.", "2026-01-01")
    assert r["due_date"] is None  # срока в тексте нет — без даты
    assert r["answer_date_source"] == "estimate"
    assert r["answer_date"] == "2026-01-31"  # дата ответа — оценка +30 дней


def test_evidence_is_quote():
    r = ans_mod.parse_answer("Работы выполнены. Фото прилагаем.", None)
    assert r["evidence"] is not None
    assert len(r["evidence"]) <= 200


def test_org_extraction():
    r = ans_mod.parse_answer('Работы wykonаны ООО «УКЛР».', None)
    assert r["org_raw"] == "ООО «УКЛР»"


def test_measures_extraction():
    r = ans_mod.parse_answer("Выдано предписание и проведена внеплановая проверка.", None)
    assert "предписание" in r["measures"]
    assert "внеплановая проверка" in r["measures"]


def test_broken_promise_after_due_plus_14():
    rows = [
        {"appeal_id": 1, "house_id": 10, "group_code": "roof", "person_id": 1, "voice_id": 1,
         "date": "2026-01-01", "outcome": "promise", "due_date": "2026-01-10", "serial": 0},
        {"appeal_id": 2, "house_id": 10, "group_code": "roof", "person_id": 1, "voice_id": 2,
         "date": "2026-01-30", "outcome": "done", "due_date": None, "serial": 0},
    ]
    df = pd.DataFrame(rows)
    cases = ans_mod.find_cases(df)
    assert len(cases) == 1
    assert cases.iloc[0]["kind"] == "broken_promise"
    assert cases.iloc[0]["days_after"] == 29


def test_broken_promise_before_due_not_case():
    rows = [
        {"appeal_id": 1, "house_id": 10, "group_code": "roof", "person_id": 1, "voice_id": 1,
         "date": "2026-01-01", "outcome": "promise", "due_date": "2026-02-01", "serial": 0},
        {"appeal_id": 2, "house_id": 10, "group_code": "roof", "person_id": 1, "voice_id": 2,
         "date": "2026-01-20", "outcome": "done", "due_date": None, "serial": 0},
    ]
    df = pd.DataFrame(rows)
    cases = ans_mod.find_cases(df)
    assert len(cases) == 0  # повтор до срока — не случай


def test_returned_after_done_within_60():
    rows = [
        {"appeal_id": 1, "house_id": 10, "group_code": "roof", "person_id": 1, "voice_id": 1,
         "date": "2026-01-01", "outcome": "done", "due_date": None, "serial": 0},
        {"appeal_id": 2, "house_id": 10, "group_code": "roof", "person_id": 2, "voice_id": 2,
         "date": "2026-02-15", "outcome": "empty", "due_date": None, "serial": 0},
    ]
    df = pd.DataFrame(rows)
    cases = ans_mod.find_cases(df)
    assert len(cases) == 1
    assert cases.iloc[0]["kind"] == "returned"


def test_ignored_empty_within_90():
    rows = [
        {"appeal_id": 1, "house_id": 10, "group_code": "roof", "person_id": 1, "voice_id": 1,
         "date": "2026-01-01", "outcome": "empty", "due_date": None, "serial": 0},
        {"appeal_id": 2, "house_id": 10, "group_code": "roof", "person_id": 2, "voice_id": 2,
         "date": "2026-01-15", "outcome": "done", "due_date": None, "serial": 0},
    ]
    df = pd.DataFrame(rows)
    cases = ans_mod.find_cases(df)
    assert len(cases) == 1
    assert cases.iloc[0]["kind"] == "ignored"


def test_ping_pong_two_redirects():
    rows = [
        {"appeal_id": 1, "house_id": 10, "group_code": "roof", "person_id": 1, "voice_id": 1,
         "date": "2026-01-01", "outcome": "redirect", "due_date": None, "serial": 0},
        {"appeal_id": 2, "house_id": 10, "group_code": "roof", "person_id": 2, "voice_id": 2,
         "date": "2026-01-10", "outcome": "redirect", "due_date": None, "serial": 0},
    ]
    df = pd.DataFrame(rows)
    cases = ans_mod.find_cases(df)
    assert len(cases) == 1
    assert cases.iloc[0]["kind"] == "ping_pong"


def test_serial_applicant_flagged():
    rows = [
        {"appeal_id": 1, "house_id": 10, "group_code": "roof", "person_id": 1, "voice_id": 1,
         "date": "2026-01-01", "outcome": "done", "due_date": None, "serial": 0},
        {"appeal_id": 2, "house_id": 10, "group_code": "roof", "person_id": 2, "voice_id": 2,
         "date": "2026-02-15", "outcome": "empty", "due_date": None, "serial": 1},
    ]
    df = pd.DataFrame(rows)
    cases = ans_mod.find_cases(df)
    assert len(cases) == 1
    assert cases.iloc[0]["serial"] == 1  # серийность берётся из повторного обращения
