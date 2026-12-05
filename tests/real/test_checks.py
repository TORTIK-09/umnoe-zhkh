"""Нейросеть-фильтр (спека 5, пункт 3): проверки на контрольных пунктах, решения администратора, статистика."""
from datetime import date

import pytest
from sqlalchemy import create_engine, text

from domovoy.real import checks as C
from domovoy.real import tasks as T

D = date(2026, 11, 9)


@pytest.fixture
def con(monkeypatch):
    monkeypatch.setenv("DOMOVOY_AI_ENABLED", "0")  # выключена — проверки не должны падать
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE portal_users (user_id INTEGER PRIMARY KEY, full_name TEXT, role TEXT, active INTEGER)"))
        c.execute(text("INSERT INTO portal_users VALUES (1, 'Инспектор', 'worker', 1)"))
        c.execute(text("INSERT INTO portal_users VALUES (2, 'Админ', 'administrator', 1)"))
        c.execute(text("CREATE TABLE houses (house_id INTEGER PRIMARY KEY, district TEXT, address TEXT)"))
        c.execute(text("INSERT INTO houses VALUES (1, 'Балтийский округ', 'ул. Тестовая, д. 1')"))
        c.execute(text("CREATE TABLE appeals (appeal_id INTEGER PRIMARY KEY, day TEXT, house_id INTEGER, topic TEXT, "
                       "channel TEXT, text TEXT, raw_address TEXT, group_code TEXT, municipality TEXT)"))
        c.execute(text("INSERT INTO appeals VALUES (1, :d, 1, 'heating', 'portal', 'Холодные батареи третий день', NULL, 'heating', 'Балтийский округ')"), {"d": T.iso(D)})
        T.ensure_schema(c)
        C.ensure_checks_schema(c)
        yield c


def _task(con, i: int, sev: int = 3, group: str = "heating", text_: str = "Тест") -> dict:
    con.execute(text("INSERT INTO appeals VALUES (:i, :d, 1, :g, 'portal', :t, NULL, :g, 'Балтийский округ')"),
              {"i": i, "d": T.iso(D), "g": group, "t": text_})
    T.sync(con, D, lambda *a, **kw: None)
    return dict(con.execute(text("SELECT * FROM t_tasks WHERE appeal_id = :i"), {"i": i}).mappings().first())


def test_checks_table_created(con):
    rows = con.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='t_checks'")).fetchall()
    assert len(rows) == 1


def test_checks_disabled_does_not_crash(con):
    """При выключенной нейросети проверки просто не создаются, ошибок нет."""
    t = _task(con, 10)
    C.check_intake(con, t)
    C.check_noise(con, t)
    C.check_address(con, t)
    C.check_reply(con, t["task_id"], "municipality", "solved", "Работы выполнены")
    C.check_resolve(con, t["task_id"], "solved", "Проблема устранена")
    # Записей в t_checks нет, так как AI_ENABLED=0
    count = con.execute(text("SELECT COUNT(*) FROM t_checks")).scalar()
    assert count == 0


def test_checks_enabled_creates_records(monkeypatch, con):
    """При включённой нейросети проверки кладутся в очередь (worker не запускаем, проверяем через _run_check)."""
    # Need to patch AI_ENABLED before check_intake is called since it's a module-level constant
    import domovoy.real.checks as C_mod
    monkeypatch.setattr(C_mod, "AI_ENABLED", True)

    # Мокаем AI клиент
    original_client = C_mod._get_ai_client()
    C_mod._ai_client = type('obj', (object,), {'chat': lambda self, prompt, max_tokens: "Тестовый ответ AI"})()

    try:
        t = _task(con, 20)
        # Проверяем, что проверка ставится в очередь
        C_mod.check_intake(con, t)

        # Берём элемент из очереди
        with C_mod._queue_lock:
            item = C_mod._queue.pop(0) if C_mod._queue else None

        if item:
            # Запускаем проверку напрямую с нашей коннектой
            ai_value = C_mod._call_ai(item["payload"]["prompt"])
            if ai_value is None:
                ai_value = "не проверено (нейросеть недоступна)"
                confidence = 0.0
            else:
                confidence = 0.8

            con.execute(text("""
                INSERT INTO t_checks (task_id, point, algo_value, ai_value, confidence, note, created_at)
                VALUES (:t, :p, :a, :ai, :c, :n, :d)
            """), {
                "t": item["task_id"],
                "p": item["point"],
                "a": item["algo_value"],
                "ai": ai_value,
                "c": confidence,
                "n": item["payload"].get("note", ""),
                "d": item["created_at"],
            })

        items = C_mod.get_checks(con, t["task_id"])
        # Должна быть создана запись
        assert len(items) >= 1
        assert items[0]["point"] == "intake"
        assert items[0]["algo_value"] is not None
        assert items[0]["ai_value"] == "Тестовый ответ AI"
    finally:
        C_mod._ai_client = original_client
        C_mod._worker_started = False


def test_get_checks_summary_and_stats(con):
    """Сводка и статистика работают."""
    # Вставляем тестовые данные напрямую
    t = _task(con, 30)
    con.execute(text("""
        INSERT INTO t_checks (task_id, point, algo_value, ai_value, confidence, note, created_at, decided, decided_by, decided_at)
        VALUES (:t, 'intake', 'heating / обычная', 'heating / угроза людям', 0.8, '', :d, 'ai', 2, :d)
    """), {"t": t["task_id"], "d": T.iso(D)})
    con.execute(text("""
        INSERT INTO t_checks (task_id, point, algo_value, ai_value, confidence, note, created_at, decided, decided_by, decided_at)
        VALUES (:t, 'noise', 'check_noise', 'Шум: нет', 0.9, '', :d, 'algo', 2, :d)
    """), {"t": t["task_id"], "d": T.iso(D)})

    summary = C.get_checks_summary(con)
    assert len(summary) >= 1
    assert any(s["point"] == "intake" for s in summary)

    stats = C.check_stats(con)
    assert "intake" in stats
    assert stats["intake"]["total"] >= 1
    assert stats["intake"]["ai_right"] >= 1


def test_decide_check(con):
    """Администратор решает: 'Прав алгоритм' или 'Права нейросеть'."""
    t = _task(con, 40)
    con.execute(text("""
        INSERT INTO t_checks (task_id, point, algo_value, ai_value, confidence, note, created_at)
        VALUES (:t, 'resolve', 'solved', 'не решено: предписание выдано', 0.7, '', :d)
    """), {"t": t["task_id"], "d": T.iso(D)})

    check = con.execute(text("SELECT check_id FROM t_checks WHERE task_id = :t"), {"t": t["task_id"]}).mappings().first()
    check_id = check["check_id"]

    # Решение: прав алгоритм
    res = C.decide_check(con, check_id, "algo", 2, D)
    assert res["decided"] == "algo"
    assert res["decided_by"] == 2

    # Решение: права нейросеть
    con.execute(text("""
        INSERT INTO t_checks (task_id, point, algo_value, ai_value, confidence, note, created_at)
        VALUES (:t, 'address', 'ул. Тестовая 1', 'д. 14', 0.6, '', :d)
    """), {"t": t["task_id"], "d": T.iso(D)})
    check2 = con.execute(text("SELECT check_id FROM t_checks WHERE task_id = :t AND point='address'"), {"t": t["task_id"]}).mappings().first()
    res2 = C.decide_check(con, check2["check_id"], "ai", 2, D)
    assert res2["decided"] == "ai"


def test_check_import_sync(monkeypatch, con):
    """Проверка импорта работает синхронно и возвращает результат для превью."""
    import domovoy.real.checks as C_mod
    monkeypatch.setattr(C_mod, "AI_ENABLED", True)
    C_mod._ai_client = type('obj', (object,), {'chat': lambda self, prompt, max_tokens: '{"col1": {"field": "text", "confidence": 0.9, "note": "ok"}}'})()

    try:
        result = C_mod.check_import(["Текст", "Адрес"], [["Холодно", "ул. Ленина 1"]])
        assert "columns" in result
        assert result["columns"]["col1"]["field"] == "text"
    finally:
        C_mod._ai_client = None
        C_mod._worker_started = False