"""Загрузка заявок из Excel/JSON (спека 5, пункт 9б): превью, импорт, watchdog, журнал."""
import json
import tempfile
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from domovoy.real import importer as IM
from domovoy.real import intake
from domovoy.real import tasks as T

D = date(2026, 11, 9)


@pytest.fixture
def con(monkeypatch):
    monkeypatch.setenv("DOMOVOY_WATCHDOG_ENABLED", "0")
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE portal_users (user_id INTEGER PRIMARY KEY, full_name TEXT, role TEXT, active INTEGER)"))
        c.execute(text("INSERT INTO portal_users VALUES (1, 'Инспектор', 'worker', 1)"))
        c.execute(text("INSERT INTO portal_users VALUES (2, 'Админ', 'administrator', 1)"))
        c.execute(text("CREATE TABLE houses (house_id INTEGER PRIMARY KEY, district TEXT, address TEXT, municipality TEXT)"))
        c.execute(text("INSERT INTO houses VALUES (1, 'Балтийский округ', 'ул. Тестовая, д. 1', 'Балтийский округ')"))
        c.execute(text("CREATE TABLE appeals (appeal_id INTEGER PRIMARY KEY, day TEXT, house_id INTEGER, topic TEXT, "
                       "channel TEXT, text TEXT, raw_address TEXT, group_code TEXT, municipality TEXT)"))
        T.ensure_schema(c)
        IM.ensure_imports_schema(c)
        intake.ensure_intake_schema(c)
        yield c


def _write_xlsx(path: Path, headers: list[str], rows: list[list]) -> None:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    wb.save(path)


def _write_json(path: Path, data: list[dict]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_load_fields_ref(con):
    """Справочник полей загружается."""
    ref = IM.load_fields_ref()
    assert "text" in ref or "Текст обращения" in str(ref)


def test_guess_field_exact_match(con):
    """Точное совпадение по справочнику."""
    mapping = IM.guess_field("Текст обращения", ["Холодно"], {"text": ["Текст обращения", "текст"]})
    assert mapping.our_field == "text"
    assert mapping.confidence == 1.0


def test_guess_field_heuristics(con):
    """Эвристики: длинный текст, адрес, email, дата, номер."""
    # Длинный текст
    m = IM.guess_field("Описание", ["Это очень длинный текст обращения жителя о проблеме с отоплением в квартире"], {})
    assert m.our_field == "text"
    assert m.confidence >= 0.7

    # Адрес
    m = IM.guess_field("Адрес дома", ["ул. Ленина, д. 10"], {})
    assert m.our_field == "address"
    assert m.confidence >= 0.8

    # Email
    m = IM.guess_field("Почта", ["test@example.com"], {})
    assert m.our_field == "applicant_email"
    assert m.confidence >= 0.9

    # Дата
    m = IM.guess_field("Дата", ["2026-11-09"], {})
    assert m.our_field == "date"
    assert m.confidence >= 0.8


def test_preview_import_xlsx(con):
    """Превью XLSX показывает маппинг и статистику."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.xlsx"
        _write_xlsx(path, ["Текст обращения", "Адрес", "Почта"], [
            ["Холодные батареи", "ул. Ленина 10", "a@b.ru"],
            ["Течёт крыша", "ул. Мира 5", "c@d.ru"],
        ])
        preview = IM.preview_import(path)
        assert preview["headers"] == ["Текст обращения", "Адрес", "Почта"]
        assert len(preview["mappings"]) == 3
        assert preview["ok_rows"] == 2
        assert preview["can_import"] is True


def test_preview_import_json(con):
    """Превью JSON работает."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.json"
        _write_json(path, [
            {"Текст обращения": "Холодно", "Адрес": "ул. Ленина 1"},
            {"Текст обращения": "Течёт", "Адрес": "ул. Мира 2"},
        ])
        preview = IM.preview_import(path)
        assert preview["total_rows"] == 2
        assert preview["ok_rows"] == 2


def test_import_file_creates_tasks(con):
    """Импорт создаёт заявки через intake.accept."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.xlsx"
        _write_xlsx(path, ["Текст обращения", "Адрес"], [
            ["Холодные батареи третий день", "ул. Ленина 10"],
            ["Течёт крыша в подъезде", "ул. Мира 5"],
        ])
        IM.ensure_imports_schema(con)
        result = IM.import_file(con, path, "button", D, 2)
        assert result["created"] == 2
        assert result["skipped_duplicate"] == 0
        assert result["errors"] == 0


def test_import_duplicate_by_fingerprint(con):
    """Дедуп по отпечатку (текст + адрес + дата)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.xlsx"
        _write_xlsx(path, ["Текст обращения", "Адрес", "Дата"], [
            ["Холодные батареи", "ул. Ленина 10", "2026-11-01"],
            ["Холодные батареи", "ул. Ленина 10", "2026-11-01"],  # дубль
        ])
        IM.ensure_imports_schema(con)
        result = IM.import_file(con, path, "button", D, 2)
        assert result["created"] == 1
        assert result["skipped_duplicate"] == 1


def test_import_missing_required_fields(con):
    """Строки без text или address — ошибка."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.xlsx"
        _write_xlsx(path, ["Текст обращения", "Адрес"], [
            ["", "ул. Ленина 10"],  # нет текста
            ["Течёт", ""],  # нет адреса
        ])
        IM.ensure_imports_schema(con)
        result = IM.import_file(con, path, "button", D, 2)
        assert result["created"] == 0
        assert result["errors"] == 2


def test_import_log_recorded(con):
    """В t_imports записывается журнал загрузки."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "test.xlsx"
        _write_xlsx(path, ["Текст обращения", "Адрес"], [
            ["Холодно", "ул. Ленина 1"],
        ])
        IM.ensure_imports_schema(con)
        IM.import_file(con, path, "button", D, 2)
        logs = IM.get_imports_log(con, 10)
        assert len(logs) == 1
        assert logs[0]["source"] == "button"
        assert logs[0]["created"] == 1


def test_fingerprint_stable():
    """Отпечаток детерминирован."""
    fp1 = IM.fingerprint("Текст", "Адрес", "2026-11-01")
    fp2 = IM.fingerprint("Текст", "Адрес", "2026-11-01")
    assert fp1 == fp2
    fp3 = IM.fingerprint("Другой текст", "Адрес", "2026-11-01")
    assert fp1 != fp3


def test_inbox_status(con):
    """Статус папки входящих."""
    status = IM.get_inbox_status()
    assert "path" in status
    assert "enabled" in status
    assert "watch_since" in status
    assert "files_waiting" in status