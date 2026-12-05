#!/usr/bin/env python3
import sys
sys.path.insert(0, 'core')
sys.path.insert(0, '.')
from sqlalchemy import create_engine, text
from datetime import date

eng = create_engine('sqlite://')
with eng.begin() as c:
    c.execute(text('CREATE TABLE portal_users (user_id INTEGER PRIMARY KEY, full_name TEXT, role TEXT, active INTEGER)'))
    c.execute(text('INSERT INTO portal_users VALUES (1, "Инспектор", "worker", 1)'))
    c.execute(text('INSERT INTO portal_users VALUES (2, "Админ", "administrator", 1)'))
    c.execute(text('CREATE TABLE houses (house_id INTEGER PRIMARY KEY, district TEXT, address TEXT, municipality TEXT)'))
    c.execute(text('INSERT INTO houses VALUES (1, "Балтийский округ", "ул. Тестовая, д. 1", "Балтийский округ")'))
    c.execute(text('CREATE TABLE appeals (appeal_id INTEGER PRIMARY KEY, day TEXT, house_id INTEGER, topic TEXT, channel TEXT, text TEXT, raw_address TEXT, group_code TEXT, municipality TEXT)'))

    from domovoy.real import tasks as T, importer as IM, intake
    T.ensure_schema(c)
    IM.ensure_imports_schema(c)
    intake.ensure_intake_schema(c)

    D = date(2026, 11, 9)

    from pathlib import Path
    import tempfile
    import openpyxl

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'test.xlsx'
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(['Текст обращения', 'Адрес'])
        ws.append(['Холодно', 'ул. Ленина 1'])
        wb.save(path)

        IM.ensure_imports_schema(c)
        IM.import_file(c, path, 'button', D, 2)
        logs = IM.get_imports_log(c, 10)
        print(f'logs len: {len(logs)}')
        print(f'source: {logs[0].get("source")}')
        print(f'created: {logs[0].get("created")}')
        assert len(logs) == 1
        assert logs[0]['source'] == 'button'
        assert logs[0]['created'] == 1
        print('test_import_log_recorded passed')