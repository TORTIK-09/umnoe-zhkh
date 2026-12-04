"""Приём обращений из внешних систем: справочник полей, повторы, ключи, вход API."""
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text

from domovoy.real import intake as IN
from domovoy.real import tasks as T
from tests.test_portal import ADMIN, login, make

D = date(2026, 11, 9)
INSP = ("inspektor1@anisim-site.ru", "worker123")


@pytest.fixture
def con():
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE portal_users (user_id INTEGER PRIMARY KEY, full_name TEXT, role TEXT, active INTEGER, district TEXT)"))
        c.execute(text("CREATE TABLE houses (house_id INTEGER PRIMARY KEY, district TEXT, address TEXT)"))
        c.execute(text("CREATE TABLE appeals (appeal_id INTEGER PRIMARY KEY, source_key TEXT, day TEXT, registered_at TEXT, house_id INTEGER, "
                       "topic TEXT, channel TEXT, text TEXT, raw_address TEXT, group_code TEXT, municipality TEXT, subject TEXT)"))
        c.execute(text("INSERT INTO houses VALUES (1, 'Балтийский округ', 'ул. Тестовая, д. 1')"))
        T.ensure_schema(c)
        yield c


def resolve(address: str):
    return SimpleNamespace(house_id=1 if "Тестовая" in address else None, confidence=0.95)


def test_fields_are_recognised_by_their_other_names():
    got = IN.map_columns(["Текст обращения", "АДРЕС  дома", "Рег. номер", "Дата поступления", "Примечание", "E-mail"])
    assert got == {"Текст обращения": "text", "АДРЕС  дома": "address", "Рег. номер": "external_id",
                   "Дата поступления": "registered_at", "E-mail": "applicant_email"}
    assert IN.map_columns(["Краткое содержание"], "sed_delo") == {"Краткое содержание": "text"}
    assert IN.map_columns(["Краткое содержание"], "pos") == {}


def test_appeal_becomes_a_task_on_review(con):
    r = IN.accept(con, "pos", {"Номер": "П-1", "Текст": "Третий день холодные батареи в квартире", "Адрес": "ул. Тестовая, д. 1",
                               "Дата": "05.11.2026", "Почта": "Resident@Example.org", "ФИО": "Иванов И. И."}, D, resolve)
    assert r["created"] and r["house_found"] and not r["duplicate"]
    t = T.task_row(con, r["task_id"])
    assert t["status"] == "review" and t["house_id"] == 1 and t["created_at"] == "2026-11-05"
    assert t["channel"] == "pos" and t["municipality"] == "Балтийский округ" and t["applicant_email"] == "resident@example.org"
    a = dict(con.execute(text("SELECT * FROM appeals WHERE appeal_id = :a"), {"a": r["appeal_id"]}).mappings().first())
    assert a["source_key"] == "pos:П-1" and "Иванов" not in " ".join(str(v) for v in a.values())   # лишние поля не сохраняются


def test_same_record_twice_is_one_task(con):
    p = {"external_id": "77", "text": "Течёт крыша над пятым этажом", "address": "ул. Тестовая, д. 1"}
    first = IN.accept(con, "gis_zhkh", p, D, resolve)
    again = IN.accept(con, "gis_zhkh", p, D, resolve)
    assert again["duplicate"] and again["task_id"] == first["task_id"]
    other = IN.accept(con, "onf", p, D, resolve)                       # тот же номер у другого источника — другое обращение
    assert other["created"] and other["task_id"] != first["task_id"]
    nameless = {"text": "Не горит свет в подъезде", "address": "ул. Тестовая, д. 1"}
    assert IN.accept(con, "api", nameless, D, resolve)["created"]
    assert IN.accept(con, "api", nameless, D, resolve)["duplicate"]    # без номера повтор ловится по отпечатку
    assert con.execute(text("SELECT COUNT(*) FROM t_tasks")).scalar() == 3


def test_bad_records_are_refused_in_plain_words(con):
    with pytest.raises(IN.IntakeError, match="адрес дома"):
        IN.accept(con, "pos", {"text": "Течёт крыша над пятым этажом"}, D)
    with pytest.raises(IN.IntakeError, match="Дата поступления"):
        IN.accept(con, "pos", {"text": "Течёт крыша", "address": "ул. Тестовая, д. 1", "date": "позавчера"}, D)
    with pytest.raises(IN.IntakeError) as e:
        IN.accept(con, "nobody", {"text": "Течёт крыша", "address": "ул. Тестовая, д. 1"}, D)
    assert e.value.status == 404
    assert con.execute(text("SELECT COUNT(*) FROM appeals")).scalar() == 0


def test_batch_keeps_good_records_and_reports_bad(con):
    r = IN.accept_many(con, "pos", [
        {"id": "1", "text": "Течёт крыша над пятым этажом", "address": "ул. Тестовая, д. 1"},
        {"id": "2", "text": "", "address": "ул. Тестовая, д. 1"},
        {"id": "1", "text": "Течёт крыша над пятым этажом", "address": "ул. Тестовая, д. 1"},
    ], D, resolve)
    assert (r["created"], r["duplicates"], r["errors"]) == (1, 1, 1)
    assert r["items"][1]["external_id"] == "2" and "текст" in r["items"][1]["error"]
    with pytest.raises(IN.IntakeError):
        IN.accept_many(con, "pos", [{}] * (IN.BATCH_MAX + 1), D)


def test_house_of_another_municipality_is_not_attached(con):
    r = IN.accept(con, "pos", {"text": "Течёт крыша над пятым этажом", "address": "ул. Тестовая, д. 1",
                               "municipality": "Гурьевский округ"}, D, resolve)
    t = T.task_row(con, r["task_id"])
    assert not r["house_found"] and t["house_id"] is None and t["municipality"] == "Гурьевский округ"


def test_group_comes_from_source_subject_or_from_the_text(con):
    by_subject = IN.accept(con, "pos", {"text": "Жалоба на состояние дома", "address": "ул. Тестовая, д. 1",
                                        "Тема": "Многоквартирные дома", "Подтема": "Ненадлежащее отопление"}, D, resolve)
    assert T.task_row(con, by_subject["task_id"])["group_code"] == "heating"
    by_text = IN.accept(con, "onf", {"text": "Холодные батареи третий день", "address": "ул. Тестовая, д. 1", "Тема": "Разное"},
                        D, resolve, classify=lambda body: "heating")
    t = T.task_row(con, by_text["task_id"])
    assert t["group_code"] == "heating" and not t["out_of_scope"]
    explicit = IN.accept(con, "api", {"text": "Не работает лифт вторую неделю", "address": "ул. Тестовая, д. 1", "group": "elevator"}, D, resolve)
    assert T.task_row(con, explicit["task_id"])["group_code"] == "elevator"


def test_future_date_counts_as_today_and_state_is_told_in_simple_words(con):
    r = IN.accept(con, "sed_delo", {"РК": "Д-5", "Краткое содержание": "Обрушилась штукатурка в подъезде", "Адрес": "ул. Тестовая, д. 1",
                                    "Дата регистрации": "2027-01-01"}, D, resolve)
    assert T.task_row(con, r["task_id"])["created_at"] == T.iso(D)
    s = IN.status_for(con, "sed_delo", "Д-5", D)
    assert s["state"] == "received" and s["task_id"] == r["task_id"] and s["due_on"]
    assert IN.status_for(con, "pos", "Д-5", D) is None


def test_key_is_shown_once_and_old_one_stops_working(con):
    assert not IN.check_key(con, "pos", "")
    with pytest.raises(IN.IntakeError):
        IN.set_enabled(con, "pos", True)                               # без ключа источник не включить
    k1 = IN.issue_key(con, "pos")
    assert IN.check_key(con, "pos", k1) and not IN.check_key(con, "onf", k1)
    assert k1 not in [r[0] for r in con.execute(text("SELECT value FROM t_settings"))]   # хранится отпечаток, не ключ
    k2 = IN.issue_key(con, "pos")
    assert IN.check_key(con, "pos", k2) and not IN.check_key(con, "pos", k1)
    IN.set_enabled(con, "pos", False)
    assert not IN.check_key(con, "pos", k2)


# ------------------------------------------------------------------ вход API
@pytest.fixture(scope="module")
def c(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    try:
        yield make(tmp_path_factory.mktemp("intake"), mp, True)[0]
    finally:
        mp.undo()


def test_api_needs_a_key_and_only_main_admin_issues_it(c):
    body = {"external_id": "A-1", "text": "В подвале прорвало трубу, вода прибывает", "address": "ул. Парковая, д. 1"}
    assert c.post("/api/integrations/pos/appeals", json=body, headers={"x-enforce-auth": "1"}).status_code == 401
    assert c.post("/api/integrations/pos/appeals", json=body, headers={"x-api-key": "dmv_pos_wrong"}).status_code == 401
    assert c.post("/api/admin/integrations/pos/key", headers=login(c, INSP)).status_code == 403
    assert c.get("/api/integrations/schema", headers={"x-enforce-auth": "1"}).status_code == 200

    admin = login(c, ADMIN)
    key = c.post("/api/admin/integrations/pos/key", headers=admin).json()["key"]
    r = c.post("/api/integrations/pos/appeals", json=body, headers={"x-api-key": key, "x-enforce-auth": "1"})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["created"] and got["task_id"]
    assert c.post("/api/integrations/pos/appeals", json=body, headers={"x-api-key": key}).json()["duplicate"]
    assert c.post("/api/integrations/onf/appeals", json=body, headers={"x-api-key": key}).status_code == 401   # ключ ПОС не годится для ОНФ

    card = c.get(f"/api/real/tasks/{got['task_id']}", headers=admin).json()
    assert card["status"] == "review" and "прорвало трубу" in card["excerpt"] and card["channel"] == "pos"
    st = c.get("/api/integrations/pos/appeals/A-1", headers={"x-api-key": key})
    assert st.status_code == 200 and st.json()["state"] == "received"
    assert c.get("/api/integrations/pos/appeals/nope", headers={"x-api-key": key}).status_code == 404

    bad = c.post("/api/integrations/pos/appeals", json={"text": "Коротко"}, headers={"x-api-key": key})
    assert bad.status_code == 422 and "адрес" in bad.json()["detail"]
    many = c.post("/api/integrations/pos/appeals", headers={"x-api-key": key}, json={"items": [
        {"Номер": "A-2", "Текст": "Не работает лифт вторую неделю", "Адрес": "ул. Парковая, д. 2"}, {"Номер": "A-3"}]}).json()
    assert (many["created"], many["errors"]) == (1, 1)

    pos = next(s for s in c.get("/api/admin/integrations", headers=admin).json()["sources"] if s["code"] == "pos")
    assert pos["enabled"] and pos["has_key"] and pos["received"] == 2
    assert c.post("/api/admin/integrations/pos/enabled", json={"on": False}, headers=admin).status_code == 200
    assert c.post("/api/integrations/pos/appeals", json=body, headers={"x-api-key": key}).status_code == 401
