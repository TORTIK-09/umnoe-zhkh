#!/usr/bin/env python3
import sys
sys.path.insert(0, 'core')
sys.path.insert(0, '.')
from sqlalchemy import create_engine, text
from datetime import date

print('Testing test_importer...')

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

    # Test load_fields_ref
    ref = IM.load_fields_ref()
    assert "text" in ref or "Текст обращения" in str(ref)
    print('✓ test_load_fields_ref passed')

    # Test guess_field_exact_match
    mapping = IM.guess_field("Текст обращения", ["Холодно"], {"text": ["Текст обращения", "текст"]})
    assert mapping.our_field == "text"
    assert mapping.confidence == 1.0
    print('✓ test_guess_field_exact_match passed')

    # Test guess_field_heuristics
    m = IM.guess_field("Описание", ["Это очень длинный текст обращения жителя о проблеме с отоплением в квартире"], {})
    assert m.our_field == "text"
    assert m.confidence >= 0.7

    m = IM.guess_field("Адрес дома", ["ул. Ленина, д. 10"], {})
    assert m.our_field == "address"
    assert m.confidence >= 0.8

    m = IM.guess_field("Почта", ["test@example.com"], {})
    assert m.our_field == "applicant_email"
    assert m.confidence >= 0.9

    m = IM.guess_field("Дата", ["2026-11-09"], {})
    assert m.our_field == "date"
    assert m.confidence >= 0.8
    print('✓ test_guess_field_heuristics passed')

    # Test preview_import_xlsx
    from pathlib import Path
    import tempfile
    import openpyxl

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Текст обращения", "Адрес", "Почта"])
        ws.append(["Холодные батареи", "ул. Ленина 10", "a@b.ru"])
        ws.append(["Течёт крыша", "ул. Мира 5", "c@d.ru"])
        wb.save(path)
        preview = IM.preview_import(path)
        assert preview["headers"] == ["Текст обращения", "Адрес", "Почта"]
        assert len(preview["mappings"]) == 3
        assert preview["ok_rows"] == 2
        assert preview["can_import"] is True
    print('✓ test_preview_import_xlsx passed')

    # Test preview_import_json
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.json"
        import json
        path.write_text(json.dumps([
            {"Текст обращения": "Холодно", "Адрес": "ул. Ленина 1"},
            {"Текст обращения": "Течёт", "Адрес": "ул. Мира 2"},
        ], ensure_ascii=False), encoding="utf-8")
        preview = IM.preview_import(path)
        assert preview["total_rows"] == 2
        assert preview["ok_rows"] == 2
    print('✓ test_preview_import_json passed')

    # Test import_file_creates_tasks
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Текст обращения", "Адрес"])
        ws.append(["Холодные батареи третий день", "ул. Ленина 10"])
        ws.append(["Течёт крыша в подъезде", "ул. Мира 5"])
        wb.save(path)
        IM.ensure_imports_schema(c)
        result = IM.import_file(c, path, "button", D, 2)
        assert result["created"] == 2
        assert result["skipped_duplicate"] == 0
        assert result["errors"] == 0
    print('✓ test_import_file_creates_tasks passed')

    # Test import_duplicate_by_fingerprint
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Текст обращения", "Адрес", "Дата"])
        ws.append(["Холодные батареи", "ул. Ленина 10", "2026-11-01"])
        ws.append(["Холодные батареи", "ул. Ленина 10", "2026-11-01"])
        wb.save(path)
        IM.ensure_imports_schema(c)
        result = IM.import_file(c, path, "button", D, 2)
        assert result["created"] == 1
        assert result["skipped_duplicate"] == 1
    print('✓ test_import_duplicate_by_fingerprint passed')

    # Test import_missing_required_fields
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Текст обращения", "Адрес"])
        ws.append(["", "ул. Ленина 10"])
        ws.append(["Течёт", ""])
        wb.save(path)
        IM.ensure_imports_schema(c)
        result = IM.import_file(c, path, "button", D, 2)
        assert result["created"] == 0
        assert result["errors"] == 2
    print('✓ test_import_missing_required_fields passed')

    # Test import_log_recorded
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Текст обращения", "Адрес"])
        ws.append(["Холодно", "ул. Ленина 1"])
        wb.save(path)
        IM.ensure_imports_schema(c)
        IM.import_file(c, path, "button", D, 2)
        logs = IM.get_imports_log(c, 10)
        # Get the most recent log for this file
        log = next(l for l in logs if l["file_name"] == "test.xlsx")
        assert log["source"] == "button"
        assert log["created"] == 1
    print('✓ test_import_log_recorded passed')

    # Test fingerprint_stable
    fp1 = IM.fingerprint("Текст", "Адрес", "2026-11-01")
    fp2 = IM.fingerprint("Текст", "Адрес", "2026-11-01")
    assert fp1 == fp2
    fp3 = IM.fingerprint("Другой текст", "Адрес", "2026-11-01")
    assert fp1 != fp3
    print('✓ test_fingerprint_stable passed')

    # Test inbox_status
    status = IM.get_inbox_status()
    assert "path" in status
    assert "enabled" in status
    assert "watch_since" in status
    assert "files_waiting" in status
    print('✓ test_inbox_status passed')

    print('All importer tests passed!')