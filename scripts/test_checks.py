#!/usr/bin/env python3
import sys
sys.path.insert(0, 'core')
sys.path.insert(0, '.')
from sqlalchemy import create_engine, text
from datetime import date

print('Testing test_checks...')

# Create a test connection
eng = create_engine('sqlite://')
with eng.begin() as c:
    c.execute(text('CREATE TABLE portal_users (user_id INTEGER PRIMARY KEY, full_name TEXT, role TEXT, active INTEGER)'))
    c.execute(text('INSERT INTO portal_users VALUES (1, "Инспектор", "worker", 1)'))
    c.execute(text('INSERT INTO portal_users VALUES (2, "Админ", "administrator", 1)'))
    c.execute(text('CREATE TABLE houses (house_id INTEGER PRIMARY KEY, district TEXT, address TEXT)'))
    c.execute(text('INSERT INTO houses VALUES (1, "Балтийский округ", "ул. Тестовая, д. 1")'))
    c.execute(text('CREATE TABLE appeals (appeal_id INTEGER PRIMARY KEY, day TEXT, house_id INTEGER, topic TEXT, channel TEXT, text TEXT, raw_address TEXT, group_code TEXT, municipality TEXT)'))
    c.execute(text('INSERT INTO appeals VALUES (1, :d, 1, "heating", "portal", "Холодные батареи третий день", NULL, "heating", "Балтийский округ")'), {'d': '2026-11-09'})

    from domovoy.real import tasks as T, checks as C
    T.ensure_schema(c)
    C.ensure_checks_schema(c)

    D = date(2026, 11, 9)

    # Test checks table created
    rows = c.execute(text('SELECT name FROM sqlite_master WHERE type="table" AND name="t_checks"')).fetchall()
    assert len(rows) == 1
    print('✓ test_checks_table_created passed')

    # Test checks disabled does not crash
    def _task(con, i, sev=3, group='heating', text_='Тест'):
        con.execute(text('INSERT INTO appeals VALUES (:i, :d, 1, :g, "portal", :t, NULL, :g, "Балтийский округ")'),
                    {'i': i, 'd': T.iso(D), 'g': group, 't': text_})
        T.sync(con, D, lambda *a, **kw: None)
        return dict(con.execute(text('SELECT * FROM t_tasks WHERE appeal_id = :i'), {'i': i}).mappings().first())

    t = _task(c, 10)
    C.check_intake(c, t)
    C.check_noise(c, t)
    C.check_address(c, t)
    C.check_reply(c, t['task_id'], 'municipality', 'solved', 'Работы выполнены')
    C.check_resolve(c, t['task_id'], 'solved', 'Проблема устранена')
    count = c.execute(text('SELECT COUNT(*) FROM t_checks')).scalar()
    assert count == 0
    print('✓ test_checks_disabled_does_not_crash passed')

    # Test get_checks_summary_and_stats
    t = _task(c, 30)
    c.execute(text("""
        INSERT INTO t_checks (task_id, point, algo_value, ai_value, confidence, note, created_at, decided, decided_by, decided_at)
        VALUES (:t, 'intake', 'heating / обычная', 'heating / угроза людям', 0.8, '', :d, 'ai', 2, :d)
    """), {'t': t['task_id'], 'd': T.iso(D)})
    c.execute(text("""
        INSERT INTO t_checks (task_id, point, algo_value, ai_value, confidence, note, created_at, decided, decided_by, decided_at)
        VALUES (:t, 'noise', 'check_noise', 'Шум: нет', 0.9, '', :d, 'algo', 2, :d)
    """), {'t': t['task_id'], 'd': T.iso(D)})

    summary = C.get_checks_summary(c)
    assert len(summary) >= 1
    assert any(s['point'] == 'intake' for s in summary)

    stats = C.check_stats(c)
    assert 'intake' in stats
    assert stats['intake']['total'] >= 1
    assert stats['intake']['ai_right'] >= 1
    print('✓ test_get_checks_summary_and_stats passed')

    # Test decide_check
    t = _task(c, 40)
    c.execute(text("""
        INSERT INTO t_checks (task_id, point, algo_value, ai_value, confidence, note, created_at)
        VALUES (:t, 'resolve', 'solved', 'не решено: предписание выдано', 0.7, '', :d)
    """), {'t': t['task_id'], 'd': T.iso(D)})

    check = c.execute(text('SELECT check_id FROM t_checks WHERE task_id = :t'), {'t': t['task_id']}).mappings().first()
    check_id = check['check_id']

    res = C.decide_check(c, check_id, 'algo', 2, D)
    assert res['decided'] == 'algo'
    assert res['decided_by'] == 2
    print('✓ test_decide_check (algo) passed')

    c.execute(text("""
        INSERT INTO t_checks (task_id, point, algo_value, ai_value, confidence, note, created_at)
        VALUES (:t, 'address', 'ул. Тестовая 1', 'д. 14', 0.6, '', :d)
    """), {'t': t['task_id'], 'd': T.iso(D)})
    check2 = c.execute(text('SELECT check_id FROM t_checks WHERE task_id = :t AND point="address"'), {'t': t['task_id']}).mappings().first()
    res2 = C.decide_check(c, check2['check_id'], 'ai', 2, D)
    assert res2['decided'] == 'ai'
    print('✓ test_decide_check (ai) passed')

    print('All checks tests passed!')