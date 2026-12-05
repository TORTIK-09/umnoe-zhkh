"""Спека 5: производственный календарь (пункт 1), календарь по месяцам (6а), файлы к заявкам (11)."""
from __future__ import annotations

import base64
import io
import zipfile
from datetime import date, datetime, timedelta

import pytest

from domovoy.real import files as F
from domovoy.real import holidays as H
from domovoy.real import workdays as W
from tests.test_portal import ADMIN, login, make

ADMINISTRATOR = ("admin@anisim-site.ru", "admin123")
INSP1 = ("inspektor1@anisim-site.ru", "worker123")
INSP2 = ("inspektor2@anisim-site.ru", "worker123")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
def cal_dir(tmp_path, monkeypatch):
    """Свои файлы календаря — во временной папке; в сеть никто не ходит."""
    monkeypatch.setenv("DOMOVOY_HOLIDAYS_DIR", str(tmp_path / "holidays"))
    monkeypatch.setattr(H, "_fetch", lambda year: (_ for _ in ()).throw(H.CalendarError("сети нет")))
    W.reload()
    yield tmp_path / "holidays"
    monkeypatch.undo()
    W.reload()


# ------------------------------------------------------------------ пункт 1: праздники и переносы
def _year_string(year: int, off: set[date]) -> str:
    d, out = date(year, 1, 1), []
    while d.year == year:
        out.append("1" if d in off or (d.weekday() >= 5 and d != date(year, 1, 15)) else "0")
        d += timedelta(days=1)
    return "".join(out)


def test_refresh_adds_year_from_source_and_workdays_see_it(cal_dir, monkeypatch):
    assert 2028 not in W._years()
    off = {date(2028, 1, 3), date(2028, 5, 8)}
    answer = _year_string(2028, off)

    class Res:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return answer.encode()

    asked = []
    monkeypatch.undo()                                                     # настоящий _fetch, но с подменённой сетью
    monkeypatch.setenv("DOMOVOY_HOLIDAYS_DIR", str(cal_dir))
    monkeypatch.setattr(H.urllib.request, "urlopen", lambda req, timeout: (asked.append(req.full_url), Res())[1])
    res = H.run(now=datetime(2027, 12, 1, 12, 0))
    assert res["year"] == 2028 and res["source"] == "isdayoff" and (cal_dir / "2028.json").is_file()
    assert asked and all("2028" in u and "isdayoff.ru" in u for u in asked)
    assert 2028 in W._years()                                              # рабочие дни пересчитаны без перезапуска
    assert not W.is_workday(date(2028, 5, 8)) and W.is_workday(date(2028, 1, 15))   # перенос и рабочая суббота
    asked.clear()
    H.run(now=datetime(2027, 12, 2, 12, 0))
    assert asked == []                                                     # год уже есть — второй раз не тянем


def test_without_network_unknown_year_uses_article_112_and_alerts(cal_dir):
    assert not W.is_workday(date(2028, 1, 5)) and not W.is_workday(date(2028, 6, 12)) and W.is_workday(date(2028, 6, 13))
    assert W.add_workdays(date(2027, 12, 31), 1) == date(2028, 1, 10)      # через новогодние праздники: 8-е суббота
    for n in range(H.TRY_NIGHTS):
        res = H.run(now=datetime(2027, 12, 1 + n, 3, 0))
    assert res["alert"] and H.load_state()["alerted"]
    from domovoy.real import health
    assert any(a["kind"] == "calendar" and "2028" in a["text"] for a in health._calendar_alerts())


def test_builtin_years_keep_working(cal_dir):
    assert not W.is_workday(date(2026, 1, 9)) and W.add_workdays(date(2026, 12, 31), 1) == date(2027, 1, 11)


# ------------------------------------------------------------------ API
@pytest.fixture(scope="module")
def app(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    try:
        mp.setenv("DOMOVOY_HOLIDAYS_DIR", str(tmp_path_factory.mktemp("holidays")))
        c, path = make(tmp_path_factory.mktemp("spec5"), mp, True)
        yield c, path
    finally:
        mp.undo()
        W.reload()


@pytest.fixture(scope="module")
def c(app):
    return app[0]


def test_calendar_settings_upload_and_roles(c):
    admin = login(c, ADMIN)
    assert c.get("/api/admin/calendar", headers=login(c, INSP1)).status_code == 403
    assert 2026 in c.get("/api/admin/calendar", headers=admin).json()["status"]["years"]
    body = {"year": 2029, "content": '{"days": ["2029-01-01", "2029-05-03"], "working_weekends": ["2029-04-28"]}'}
    r = c.post("/api/admin/calendar/upload", json=body, headers=admin)
    assert r.status_code == 200 and r.json()["days"] == 2 and 2029 in r.json()["status"]["from_files"]
    assert not W.is_workday(date(2029, 5, 3)) and W.is_workday(date(2029, 4, 28))
    assert c.post("/api/admin/calendar/upload", json={"year": 2029, "content": "2029-01-01\n2029-01-02"}, headers=admin).status_code == 200
    for bad in ('{"days": ["2030-01-01"]}', "не календарь", '["2030-01-01"]', ""):
        assert c.post("/api/admin/calendar/upload", json={"year": 2029, "content": bad}, headers=admin).status_code == 422
    assert "items" in c.get("/api/admin/health", headers=admin).json()


def test_month_calendar_past_from_history_future_from_plan(c):
    me = login(c, INSP1)
    today = c.get("/api/real/tasks/my/calendar?days=1", headers=me).json()["today"]
    r = c.get(f"/api/real/tasks/my/calendar?month={today[:7]}", headers=me).json()
    days = r["days"]
    assert r["month"] == today[:7] and days[0]["date"] == today[:7] + "-01" and len(days) in (28, 29, 30, 31)
    assert all({"busy", "full", "past", "limit", "holiday", "workday"} <= set(d) for d in days)
    past = [x for d in days if d["past"] for x in d["first"] + d["repeat"]]
    future = [x for d in days if not d["past"] for x in d["first"] + d["repeat"]]
    assert past and all(x["visit_outcome"] in ("solved", "not_solved", "unknown", "missed") for x in past)
    assert future and all(x["status"] == "in_work" and "visit_outcome" not in x for x in future)
    for d in days:
        if not d["past"]:
            assert d["busy"] == len(d["first"]) + len(d["repeat"]) and d["full"] == (d["busy"] >= 3)
    nov = c.get("/api/real/tasks/my/calendar?month=2026-11", headers=me).json()["days"]
    assert next(d for d in nov if d["date"] == "2026-11-04")["holiday"] == "День народного единства"
    for bad in ("2026-13", "26-11", "0001-01"):
        assert c.get(f"/api/real/tasks/my/calendar?month={bad}", headers=me).status_code == 422


def _docx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document/>")
    return buf.getvalue()


def _zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("run.sh", "echo")
    return buf.getvalue()


def test_file_types_by_content():
    assert F.detect_mime(PNG) == ("image/png", ".png") and F.detect_mime(b"%PDF-1.7") == ("application/pdf", ".pdf")
    assert F.detect_mime(_docx()) == (F.DOCX_MIME, ".docx")
    assert F.detect_mime(_zip()) is None and F.detect_mime(b"MZ\x90\x00") is None and F.detect_mime(b"<html>") is None


def test_files_upload_access_and_download(c, app):
    me, other, admin = login(c, INSP1), login(c, INSP2), login(c, ADMINISTRATOR)
    sec = c.get("/api/real/tasks/my", headers=me).json()["sections"]
    task = (sec["visits_first"] + sec["visits_repeat"])[0]["task_id"]
    b64 = lambda raw: base64.b64encode(raw).decode()                        # noqa: E731
    up = lambda who, raw, name="../../фото.exe", t=task: c.post(            # noqa: E731
        "/api/real/files", json={"task_id": t, "name": name, "content": b64(raw)}, headers=who)

    assert up(other, PNG).status_code == 403                               # чужая заявка
    assert up(me, _zip()).status_code == 422 and up(me, b"").status_code == 422
    assert up(me, PNG, t=10 ** 9).status_code == 404
    assert c.post("/api/real/files", json={"task_id": task, "content": "не base64!"}, headers=me).status_code == 422
    r = up(me, PNG)
    assert r.status_code == 200 and r.json()["name"] == "фото.exe.png"       # путь отрезан, расширение — по содержимому
    fid = r.json()["file_id"]
    assert up(admin, _docx(), "предписание").json()["name"] == "предписание.docx"

    lst = c.get(f"/api/real/files?task_id={task}", headers=other).json()    # смотреть может любой сотрудник
    assert [f["name"] for f in lst["items"]] == ["фото.exe.png", "предписание.docx"] and not lst["can_add"]
    assert not any(f["can_delete"] for f in lst["items"]) and "path" not in lst["items"][0] and "sha256" not in lst["items"][0]
    mine = c.get(f"/api/real/files?task_id={task}", headers=me).json()
    assert mine["can_add"] and [f["can_delete"] for f in mine["items"]] == [True, False]

    d = c.get(f"/api/real/files/{fid}/download", headers=other)
    assert d.status_code == 200 and d.content == PNG and d.headers["content-disposition"].startswith("attachment")
    assert d.headers["x-content-type-options"] == "nosniff"
    stored = list((app[1] / "files" / str(task)).iterdir())
    assert len(stored) == 2 and all("фото" not in p.name for p in stored)   # на диске — случайные имена

    assert c.delete(f"/api/real/files/{fid}", headers=other).status_code == 403
    assert c.delete(f"/api/real/files/{fid}", headers=me).status_code == 200
    assert c.get(f"/api/real/files/{fid}/download", headers=me).status_code == 404
    assert len(list((app[1] / "files" / str(task)).iterdir())) == 1
    kinds = [e["kind"] for e in c.get(f"/api/real/tasks/{task}", headers=admin).json()["history"]]
    assert kinds.count("file_added") == 2 and kinds.count("file_removed") == 1


def test_files_attach_to_visit_on_not_solved(c):
    me = login(c, INSP1)
    sec = c.get("/api/real/tasks/my", headers=me).json()["sections"]
    t = sec["visits_first"][0]
    fid = c.post("/api/real/files", json={"task_id": t["task_id"], "name": "акт.png", "content": base64.b64encode(PNG).decode()},
                 headers=me).json()["file_id"]
    today = date.fromisoformat(c.get("/api/real/tasks/my/calendar?days=1", headers=me).json()["today"])
    nxt = W.add_workdays(today + timedelta(days=20), 1).isoformat()
    r = c.post(f"/api/real/tasks/{t['task_id']}/resolve", headers=me,
               json={"solved": False, "note": "Выдано предписание", "next_date": nxt, "file_ids": [fid]})
    assert r.status_code == 200, r.text
    f = next(x for x in c.get(f"/api/real/files?task_id={t['task_id']}", headers=me).json()["items"] if x["file_id"] == fid)
    assert f["visit_no"] == t["visit_no"]
