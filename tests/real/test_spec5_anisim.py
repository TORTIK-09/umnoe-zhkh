"""Спека 5, часть Анисима: письма УК и шаблон (4), загрузка файлов (9б), нейросеть-фильтр (3), сетевые аварии."""
from __future__ import annotations

import base64
import io
import json
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest
from sqlalchemy import create_engine, text

from domovoy.real import accidents as A
from domovoy.real import checks as C
from domovoy.real import importer as IM
from domovoy.real import intake as IN
from domovoy.real import letters as L
from domovoy.real import tasks as T
from tests.test_portal import ADMIN, login, make

D = date(2026, 11, 9)
INSP = ("inspektor1@anisim-site.ru", "worker123")


@pytest.fixture
def con(monkeypatch):
    monkeypatch.setenv("DOMOVOY_LETTERS_TO", "box@example.org")
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE portal_users (user_id INTEGER PRIMARY KEY, full_name TEXT, role TEXT, active INTEGER, district TEXT)"))
        c.execute(text("INSERT INTO portal_users VALUES (2, 'Админ', 'administrator', 1, NULL)"))
        c.execute(text("CREATE TABLE houses (house_id INTEGER PRIMARY KEY, district TEXT, address TEXT, uk_name TEXT)"))
        c.execute(text("INSERT INTO houses VALUES (1, 'Балтийский округ', 'ул. Тестовая, д. 1', 'ООО «Уютный дом»')"))
        c.execute(text("INSERT INTO houses VALUES (2, 'Балтийский округ', 'ул. Морская, д. 7', NULL)"))
        c.execute(text("CREATE TABLE appeals (appeal_id INTEGER PRIMARY KEY, source_key TEXT, day TEXT, registered_at TEXT, house_id INTEGER, "
                       "topic TEXT, channel TEXT, text TEXT, raw_address TEXT, group_code TEXT, municipality TEXT, subject TEXT)"))
        T.ensure_schema(c)
        for part in (A, C, IM):
            part.ensure_schema(c)
        yield c


def resolve(address: str):
    hid = 1 if "Тестовая" in address else 2 if "Морская" in address else None
    return SimpleNamespace(house_id=hid, confidence=0.95)


def _accept(c, n: int, address: str = "ул. Тестовая, д. 1", email: str = "", txt: str = "Третий день холодные батареи в квартире",
            group: str = "heating") -> dict:
    r = IN.accept(c, "pos", {"Номер": f"П-{n}", "Текст": txt, "Адрес": address, "Почта": email, "group": group}, D, resolve,
                  on_created=L.on_task_created)
    return T.task_row(c, r["task_id"])


# ------------------------------------------------------------------ пункт 4: письма и шаблон
def test_letters_go_to_municipality_and_uk_with_addressee_line(con):
    t = _accept(con, 1)
    rows = {r["to_kind"]: dict(r) for r in con.execute(text("SELECT * FROM t_letters WHERE task_id = :t"), {"t": t["task_id"]}).mappings()}
    assert set(rows) == {"municipality", "uk"}
    assert rows["uk"]["to_email"] == "box@example.org" and f"[Домовой #{t['task_id']} uk]" in rows["uk"]["subject"]
    assert rows["uk"]["body"].startswith("Кому: ООО «Уютный дом»")
    assert rows["municipality"]["body"].startswith("Кому: администрация — Балтийский округ")
    assert L.parse_reply(rows["uk"]["subject"], "решено")["to_kind"] == "uk"


def test_no_uk_letter_and_no_noise_when_company_is_unknown(con):
    t = _accept(con, 2, address="ул. Морская, д. 7")
    kinds = [r[0] for r in con.execute(text("SELECT to_kind FROM t_letters WHERE task_id = :t"), {"t": t["task_id"]})]
    assert kinds == ["municipality"]
    assert con.execute(text("SELECT COUNT(*) FROM t_events WHERE task_id = :t AND kind = 'letter_skipped'"), {"t": t["task_id"]}).scalar() == 0


def test_card_template_has_no_label_and_names_the_three_words(con):
    t = _accept(con, 3)
    uk = L.template(con, t, "uk")
    assert uk["to_name"] == "ООО «Уютный дом»" and "[Домовой" not in uk["subject"]
    assert all(w in uk["body"] for w in ("«принято»", "«решено»", "«не решено»", "холодные батареи"))
    assert L.template(con, t, "municipality")["body"].startswith("Кому: администрация")
    with pytest.raises(T.TaskError):
        L.template(con, t, "applicant")


# ------------------------------------------------------------------ пункт 9б: загрузка файла
def _xlsx(rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


HEAD = ["Рег. номер", "Дата поступления", "Заявитель", "Что случилось", "Адрес дома", "Контакт"]
ROWS = [
    ["К-1", "05.11.2026", "Петров П. П.", "В подъезде третий день нет отопления, батареи ледяные, дети мёрзнут, просим принять меры",
     "ул. Тестовая, д. 1", "petrov@example.org"],
    ["К-2", "06.11.2026", "Сидорова А. А.", "Течёт крыша над пятым этажом, вода идёт по стене в квартиру, штукатурка уже отваливается",
     "ул. Морская, д. 7", "sidorova@example.org"],
    ["К-3", "06.11.2026", "Иванов И. И.", "", "ул. Морская, д. 7", ""],
]


def test_columns_are_found_by_name_and_by_content():
    p = IM.preview("заявки.xlsx", _xlsx([HEAD, *ROWS]), D)
    got = {c["name"]: (c["field"], c["how"]) for c in p["columns"]}
    assert got["Рег. номер"] == ("external_id", "по названию") and got["Адрес дома"][0] == "address"
    assert got["Что случилось"] == ("text", "по содержимому") and got["Контакт"] == ("applicant_email", "по содержимому")
    assert got["Заявитель"] == (None, "")                                        # фамилии никуда не идут
    assert (p["total"], p["ok"], p["bad"]) == (3, 2, 1) and p["can_import"] and p["problems"][0]["row"] == 4


def test_file_becomes_tasks_once_and_extra_columns_are_not_stored(con):
    raw = _xlsx([HEAD, *ROWS])
    r = IM.run(con, "заявки.xlsx", raw, D, "button", 2, None, resolve, L.on_task_created)
    assert (r["created"], r["duplicates"], r["errors"]) == (2, 0, 1)
    t = dict(con.execute(text("SELECT * FROM t_tasks ORDER BY task_id LIMIT 1")).mappings().first())
    assert t["status"] == "review" and t["channel"] == "file" and t["house_id"] == 1 and t["created_at"] == "2026-11-05"
    assert t["applicant_email"] == "petrov@example.org"
    stored = " ".join(str(v) for row in con.execute(text("SELECT * FROM appeals")) for v in row)
    assert "Петров" not in stored and "Сидорова" not in stored
    again = IM.run(con, "заявки.xlsx", raw, D, "button", 2, None, resolve)
    assert (again["created"], again["duplicates"]) == (0, 2)
    log = IM.log(con)
    assert [x["created"] for x in log] == [0, 2] and log[0]["origin_name"] == "кнопка" and log[1]["actor"] == "Админ"


def test_json_file_manual_mapping_and_bad_files(con):
    raw = json.dumps([{"msg": "Не работает лифт вторую неделю", "where": "ул. Тестовая, д. 1", "fio": "Иванов"}], ensure_ascii=False).encode()
    assert not IM.preview("a.json", raw, D)["can_import"]
    p = IM.preview("a.json", raw, D, {"msg": "text", "where": "address"})
    assert p["can_import"] and p["ok"] == 1
    with pytest.raises(IM.ImportError_, match="обязательные колонки"):
        IM.run(con, "a.json", raw, D)
    assert IM.run(con, "a.json", raw, D, mapping={"msg": "text", "where": "address"}, resolve=resolve)["created"] == 1
    for name, data, msg in (("a.csv", b"x", "Excel"), ("a.xlsx", b"not a zip", "не читается"), ("a.json", b"{", "JSON"),
                            ("a.json", b"[]", "нет строк"), ("a.json", raw, "двух колонок")):
        with pytest.raises(IM.ImportError_, match=msg):
            IM.preview(name, data, D, {"msg": "text", "where": "text"} if msg == "двух колонок" else None)


def test_file_source_is_internal():
    assert "file" in IN.sources() and "file" not in IN.outer_sources()
    assert "file" not in [s["code"] for s in IN.schema()["sources"]]


def test_folder_rules(tmp_path):
    project = tmp_path / "project"
    (project / "data" / "inbox").mkdir(parents=True)
    assert IM.check_folder("data/inbox", project) == (project / "data" / "inbox").resolve()
    for bad in ("/", str(project), str(tmp_path), "/etc/domovoy", str(Path.home()), ""):
        with pytest.raises(IM.ImportError_):
            IM.check_folder(bad, project)
    box = project / "data" / "inbox"
    (box / "old.xlsx").write_bytes(b"x")
    past = time.time() - 3600
    os.utime(box / "old.xlsx", (past, past))
    (box / "new.json").write_bytes(b"[]")
    (box / "~$new.xlsx").write_bytes(b"x")
    (box / "note.txt").write_bytes(b"x")
    since = datetime.now() - timedelta(minutes=5)
    assert [p.name for p in IM.waiting(box, since)] == ["new.json"]              # старое и чужое не трогаем
    moved = IM.to_errors(box / "new.json", "В JSON нужен список обращений")
    assert moved.parent.name == "_errors" and not (box / "new.json").exists()
    assert "список обращений" in moved.with_suffix(".txt").read_text(encoding="utf-8")


# ------------------------------------------------------------------ пункт 3: нейросеть-фильтр
def test_ai_disagreement_raises_a_flag_and_admin_decides(con):
    a = _accept(con, 10, txt="Искрит щиток в подъезде, пахнет гарью", group="common")
    b = _accept(con, 11, txt="Холодные батареи третий день", group="heating")
    topic = {g: t for t, g in T.rules()["demo_groups"].items()}
    answers = {a["task_id"]: {"label": topic["heating"], "score": 0.91}, b["task_id"]: {"label": topic["heating"], "score": 0.95}}
    order = [r["task_id"] for r in C.todo(con)]
    res = C.run_intake(con, D, lambda texts: [answers[i] for i in order])
    assert res == {"checked": 2, "flags": 1}
    flags = C.open_flags(con)
    assert list(flags) == [a["task_id"]] and "Нейросеть: «Отопление» (уверенность 91%)" in flags[a["task_id"]]
    assert C.run_intake(con, D, lambda texts: 1 / 0) == {"checked": 0, "flags": 0}      # второй раз не проверяем
    item = C.listing(con)[0]
    C.decide(con, item["check_id"], "ai", 2, D)
    assert C.open_flags(con) == {} and C.listing(con, "decided")[0]["decided_name"] == "Права нейросеть"
    with pytest.raises(T.TaskError):
        C.decide(con, item["check_id"], "algo", 2, D)
    st = {p["point"]: p for p in C.stats(con)["points"]}
    assert (st["intake"]["checked"], st["intake"]["flags"], st["intake"]["ai_right"]) == (2, 1, 1) and not st["noise"]["working"]
    assert T.task_row(con, a["task_id"])["group_code"] == "common"                     # само ничего не меняется


def test_unsure_ai_raises_no_flag(con):
    t = _accept(con, 12, group="common")
    topic = {g: k for k, g in T.rules()["demo_groups"].items()}
    assert C.compare(t, topic["heating"], 0.4)["differs"] == 0
    assert C.compare(t, "нет такой темы", 0.99)["differs"] == 0


# ------------------------------------------------------------------ сетевые аварии
def test_accident_picks_tasks_by_street_answers_and_closes(con):
    with_mail = _accept(con, 20, email="a@example.org")
    no_mail = _accept(con, 21, group="common", txt="Нет холодной воды с утра, сосед говорит прорыв трубы")
    other = _accept(con, 22, address="ул. Морская, д. 7", email="b@example.org")
    acc = A.create(con, D, 2, "Прорыв водовода", ["улица Тестовая", "  "], "2026-11-08", "2026-11-12", "Подвоз воды — у дома 3.")
    found = A.candidates(con, acc)
    assert [t["task_id"] for t in found] == [with_mail["task_id"], no_mail["task_id"]] and found[0]["by_topic"] and not found[1]["by_topic"]
    assert A.listing(con)[0]["waiting"] == 2
    subject, body = A.reply_text(acc, with_mail)
    assert "Прорыв водовода" in body and "12.11.2026" in body and "ул. Тестовая, д. 1" in body and "Подвоз воды" in body
    res = A.answer(con, acc["accident_id"], [with_mail["task_id"], no_mail["task_id"], other["task_id"] + 100], D, 2)
    assert res == {"closed": 2, "sent": 1, "by_hand": 1, "skipped": 1}
    t = T.task_row(con, with_mail["task_id"])
    assert t["status"] == "accident" and t["closed_at"] == T.iso(D) and "Прорыв водовода" in t["close_reason"]
    letter = dict(con.execute(text("SELECT * FROM t_letters WHERE task_id = :t AND to_kind = 'applicant'"), {"t": t["task_id"]}).mappings().first())
    assert letter["to_email"] == "a@example.org" and letter["sent_at"] is None
    assert T.task_row(con, other["task_id"])["status"] == "review"
    assert A.candidates(con, acc) == [] and len(A.answered(con, acc["accident_id"])) == 2
    assert IN.status_for(con, "pos", "П-20", D)["state"] == "answered"
    A.close(con, acc["accident_id"], D, 2, "Подача восстановлена")
    with pytest.raises(T.TaskError):
        A.answer(con, acc["accident_id"], [other["task_id"]], D, 2)
    assert A.listing(con) == [] and A.listing(con, "history")[0]["answered"] == 2


def test_accident_input_is_checked(con):
    for kw in ({"title": "Ой"}, {"streets": ["ул"]}, {"streets": []}, {"date_from": "вчера"}, {"date_to": "2026-11-01"}):
        args = {"title": "Отключение тепла", "streets": ["Морская"], "date_from": "2026-11-08", "date_to": "", **kw}
        with pytest.raises(T.TaskError):
            A.create(con, D, 2, **args)
    assert A.street_key("ул. Генерала Челнокова") == "генерала челнокова" and A.street_key("Ленинский пр-кт") == "ленинский"
    acc = A.create(con, D, 2, "Отключение тепла", ["Мор"], "2026-11-08")
    assert A.candidates(con, acc) == []                                            # «Мор» — не «Морская»: сравниваем словами


# ------------------------------------------------------------------ через API
@pytest.fixture(scope="module")
def c(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    try:
        yield make(tmp_path_factory.mktemp("spec5a"), mp, True)[0]
    finally:
        mp.undo()


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


class As:
    """Клиент от имени одного сотрудника."""

    def __init__(self, client, who):
        self.c, self.h, self.app = client, login(client, who), client.app

    def get(self, url, **kw):
        return self.c.get(url, headers=self.h, **kw)

    def post(self, url, **kw):
        return self.c.post(url, headers=self.h, **kw)


def test_api_import_template_accident_and_checks(c, tmp_path, monkeypatch):
    client, c = c, As(c, INSP)
    for method, url in (("post", "/api/real/import/preview"), ("get", "/api/real/accidents"), ("get", "/api/real/checks"),
                        ("get", "/api/real/import/folder")):
        assert getattr(c, method)(url, **({"json": {"name": "a.json", "content_b64": ""}} if method == "post" else {})).status_code == 403
    c = As(client, ADMIN)
    raw = json.dumps([{"Текст": "В подвале прорвало трубу, вода заливает подвал и подъезд", "Адрес": "ул. Выдуманная, д. 999",
                       "Номер": "Ф-1", "Почта": "житель@example.org", "ФИО": "Петров"}], ensure_ascii=False).encode()
    p = c.post("/api/real/import/preview", json={"name": "a.json", "content_b64": _b64(raw)}).json()
    assert p["can_import"] and p["ok"] == 1 and [x["field"] for x in p["columns"]][-1] is None
    assert c.post("/api/real/import/preview", json={"name": "a.json", "content_b64": "!!!"}).status_code == 422
    assert c.post("/api/real/import/preview", json={"name": "a.txt", "content_b64": _b64(b"x")}).status_code == 422
    r = c.post("/api/real/import/run", json={"name": "a.json", "content_b64": _b64(raw)}).json()
    assert r["created"] == 1 and c.post("/api/real/import/run", json={"name": "a.json", "content_b64": _b64(raw)}).json()["duplicates"] == 1
    assert c.get("/api/real/import/log").json()["items"][0]["duplicates"] == 1

    review = c.get("/api/real/tasks/review", params={"q": "Выдуманная"}).json()["items"]
    assert len(review) == 1 and review[0]["check_note"] is None
    tid = review[0]["task_id"]
    tpl = c.get(f"/api/real/tasks/{tid}/letter-template", params={"to": "uk"}).json()
    assert tpl["body"].startswith("Кому:") and "прорвало трубу" in tpl["body"]
    assert c.get(f"/api/real/tasks/{tid}/letter-template", params={"to": "x"}).status_code == 422

    # папка: то, что лежало до включения, не трогаем; новое загружаем и удаляем; непонятное — в _errors
    box = tmp_path / "inbox"
    box.mkdir()
    (box / "old.json").write_bytes(raw)
    past = time.time() - 3600
    os.utime(box / "old.json", (past, past))
    assert c.post("/api/real/import/folder", json={"path": "/", "enabled": True}).status_code == 422
    st = c.post("/api/real/import/folder", json={"path": str(box), "enabled": True}).json()
    assert st["enabled"] and st["waiting"] == 0
    scan = _scan(c)
    fresh = json.dumps([{"Текст": "Во дворе на улице Выдуманной нет света третий вечер подряд", "Адрес": "ул. Выдуманная, д. 5"}],
                       ensure_ascii=False).encode()
    future = time.time() + 5
    for name, data in (("new.json", fresh), ("bad.json", b"{oops")):
        (box / name).write_bytes(data)
        os.utime(box / name, (future, future))
    assert scan() == 0 and scan() == 2                                            # первый проход только запоминает размер
    assert sorted(p.name for p in box.iterdir() if p.is_file()) == ["old.json"]
    assert len(list((box / "_errors").glob("bad.*.json"))) == 1 and len(list((box / "_errors").glob("bad.*.txt"))) == 1
    st = c.get("/api/real/import/folder").json()
    assert "bad.json" in st["last_error"] and c.get("/api/real/import/log").json()["items"][0]["origin_name"] == "папка"
    c.post("/api/real/import/folder", json={"path": str(box), "enabled": False})

    # авария по улице: обе заявки с неё находятся, с почтой — письмо, без почты — вручную
    acc = c.post("/api/real/accidents", json={"title": "Повреждён кабель", "streets": ["Выдуманная"], "date_from": "2026-11-01"}).json()["accident"]
    card = c.get(f"/api/real/accidents/{acc['accident_id']}").json()
    assert len(card["waiting"]) == 2 and "Срок завершения работ уточняется" in card["reply_sample"]
    assert {w["has_email"] for w in card["waiting"]} == {True, False}
    done = c.post(f"/api/real/accidents/{acc['accident_id']}/answer", json={"task_ids": [w["task_id"] for w in card["waiting"]]}).json()
    assert (done["closed"], done["sent"], done["by_hand"]) == (2, 1, 1)
    assert c.get(f"/api/real/tasks/{tid}").json()["status_name"] == "Ответ дан: авария на сетях"
    assert c.get(f"/api/real/accidents/{acc['accident_id']}").json()["waiting"] == []
    assert c.post(f"/api/real/accidents/{acc['accident_id']}/close", json={"note": ""}).json()["accident"]["active"] is False
    assert c.get("/api/real/accidents/999").status_code == 404

    # проверка: нейросеть выключена — пропуск без ошибок
    from domovoy.ai import client as AI
    monkeypatch.setattr(AI, "settings", lambda: {"mode": "off", "active_url": ""})
    out = c.post("/api/real/checks/run").json()
    assert out["skipped"] == "off" and c.get("/api/real/checks").json()["ai_on"] is False


def _scan(c):
    """Проход слежения за папкой у приложения города (в тестах фоновый поток не запускается)."""
    app = c.app
    for holder in (app, *getattr(app.state, "apps", {}).values()):
        fn = getattr(getattr(holder, "state", None), "import_scan", None)
        if fn:
            return fn
    raise AssertionError("слежение за папкой не найдено")
