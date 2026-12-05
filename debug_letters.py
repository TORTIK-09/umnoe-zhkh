import sys
sys.path.insert(0, 'core')
sys.path.insert(0, '.')
from sqlalchemy import create_engine, text
from datetime import date

eng = create_engine('sqlite://')
with eng.begin() as c:
    c.execute(text('CREATE TABLE portal_users (user_id INTEGER PRIMARY KEY, full_name TEXT, role TEXT, active INTEGER, district TEXT)'))
    c.execute(text('CREATE TABLE houses (house_id INTEGER PRIMARY KEY, district TEXT, address TEXT)'))
    c.execute(text('CREATE TABLE appeals (appeal_id INTEGER PRIMARY KEY, day TEXT, house_id INTEGER, topic TEXT, channel TEXT, text TEXT, raw_address TEXT, group_code TEXT, municipality TEXT)'))
    c.execute(text("INSERT INTO portal_users VALUES (1, 'Инспектор', 'worker', 1, NULL)"))
    c.execute(text('INSERT INTO houses VALUES (1, "Балтийский округ", "ул. Тестовая, д. 1")'))

    from domovoy.real import tasks as T, letters as L
    T.ensure_schema(c)

    D = date(2026, 11, 9)

    c.execute(text("INSERT INTO appeals VALUES (:i, :d, 1, 'other', 'portal', 'Холодные батареи третий день', NULL, :g, :m)"),
              {"i": 1, "d": T.iso(D), "g": "heating", "m": "Балтийский округ"})
    T.sync(c, D, L.on_task_created)
    t = dict(c.execute(text("SELECT * FROM t_tasks WHERE appeal_id = :i"), {"i": 1}).mappings().first())
    print('task:', t)

    rows = c.execute(text("SELECT * FROM t_letters WHERE task_id = :t"), {"t": t["task_id"]}).mappings().all()
    for r in rows:
        print('letter:', dict(r))