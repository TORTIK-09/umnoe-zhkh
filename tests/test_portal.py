"""Портал: авторизация, роли, восстановление пароля, демо-режим, защита от чужих запросов."""
from __future__ import annotations

import hashlib
import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from tests.test_api import _source

ADMIN = ("anisim@anisim-site.ru", "admin123")
WORKER = ("worker@anisim-site.ru", "worker123")
CITIZEN = ("user@anisim-site.ru", "user123")
UA = {"user-agent": "pytest"}


def make(tmp_path: Path, monkeypatch, demo: bool, **env) -> tuple[TestClient, Path]:
    src = _source()
    if src is None:
        pytest.skip("нет собранной базы data/apitest или data/test")
    shutil.copy(src / "domovoy.db", tmp_path / "domovoy.db")
    monkeypatch.setenv("DOMOVOY_DEMO", "1" if demo else "0")
    for k in ("DOMOVOY_ADMIN_EMAIL", "DOMOVOY_ADMIN_PASSWORD", "SMTP_PASSWORD", "SMTP_HOST", "DOMOVOY_ALLOWED_HOSTS"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return TestClient(create_app(tmp_path), headers=UA), tmp_path


@pytest.fixture
def demo(tmp_path, monkeypatch) -> TestClient:
    return make(tmp_path, monkeypatch, True)[0]


def login(c: TestClient, who: tuple[str, str]) -> dict:
    r = c.post("/api/auth/login", json={"email": who[0], "password": who[1]})
    assert r.status_code == 200, r.text
    c.cookies.clear()                                  # дальше — только явный заголовок
    return {"authorization": "Bearer " + r.json()["token"]}


def users(path: Path) -> list[tuple]:
    con = sqlite3.connect(path / "domovoy.db")
    try:
        return con.execute("SELECT email, role FROM portal_users").fetchall()
    finally:
        con.close()


# ------------------------------------------------------------------ демо-режим и учётные записи
def test_no_known_accounts_outside_demo(tmp_path, monkeypatch):
    c, path = make(tmp_path, monkeypatch, False)
    assert users(path) == []
    assert c.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}).status_code == 401


def test_admin_from_environment_outside_demo(tmp_path, monkeypatch):
    c, path = make(tmp_path, monkeypatch, False, DOMOVOY_ADMIN_EMAIL="Boss@Example.org", DOMOVOY_ADMIN_PASSWORD="long-enough-pass")
    assert users(path) == [("boss@example.org", "admin")]
    h = login(c, ("boss@example.org", "long-enough-pass"))
    assert c.get("/api/admin/users", headers=h).status_code == 200


def test_short_admin_password_from_environment_is_ignored(tmp_path, monkeypatch):
    _, path = make(tmp_path, monkeypatch, False, DOMOVOY_ADMIN_EMAIL="boss@example.org", DOMOVOY_ADMIN_PASSWORD="short")
    assert users(path) == []


def test_demo_accounts_exist_in_demo(demo):
    for who in (ADMIN, WORKER, CITIZEN):
        login(demo, who)


# ------------------------------------------------------------------ доступ и роли
def test_api_requires_login(demo):
    assert demo.get("/api/uks", headers={"x-enforce-auth": "1"}).status_code == 401
    assert demo.get("/api/admin/users").status_code == 401
    assert demo.get("/api/portal/my-complaints").status_code == 401


def test_test_bypass_needs_explicit_flag(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, True)
    assert c.get("/api/meta").status_code == 200           # флаг тестов выставлен в conftest
    monkeypatch.setenv("DOMOVOY_TESTING", "0")
    assert c.get("/api/meta").status_code == 401           # без флага имя клиента «testclient» ничего не даёт
    for _ in range(3):                                     # три неверных пароля — дальше капча обязательна
        assert c.post("/api/auth/login", json={"email": ADMIN[0], "password": "не тот"}).status_code == 401
    r = c.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]})
    assert r.status_code == 422 and "капч" in r.text       # и имя клиента «testclient» её не отменяет


def test_roles(demo):
    citizen, worker, admin = login(demo, CITIZEN), login(demo, WORKER), login(demo, ADMIN)
    assert demo.get("/api/uks", headers=citizen).status_code == 403
    assert demo.get("/api/worker/complaints", headers=citizen).status_code == 403
    assert demo.get("/api/admin/users", headers=citizen).status_code == 403
    assert demo.get("/api/admin/users", headers=worker).status_code == 403
    assert demo.get("/api/admin/smtp", headers=worker).status_code == 403
    assert demo.get("/api/worker/complaints", headers=worker).status_code == 200
    assert demo.get("/api/admin/users", headers=admin).status_code == 200
    assert demo.get("/api/uks", headers=admin).status_code == 200


def test_session_bound_to_browser(demo):
    h = login(demo, CITIZEN)
    assert demo.get("/api/profile", headers=h).status_code == 200
    assert demo.get("/api/profile", headers={**h, "user-agent": "other"}).status_code == 401


# ------------------------------------------------------------------ восстановление пароля
def test_reset_code_not_returned_outside_demo(tmp_path, monkeypatch):
    c, path = make(tmp_path, monkeypatch, False, DOMOVOY_ADMIN_EMAIL="boss@example.org", DOMOVOY_ADMIN_PASSWORD="long-enough-pass")
    known = c.post("/api/auth/forgot-password", json={"email": "boss@example.org"})
    unknown = c.post("/api/auth/forgot-password", json={"email": "nobody@example.org"})
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json() == {"ok": True, "demo": False}      # ни кода, ни признака «есть такой»
    con = sqlite3.connect(path / "domovoy.db")
    stored = con.execute("SELECT code FROM portal_password_resets").fetchall()
    con.close()
    assert len(stored) == 1 and len(stored[0][0]) == 64                       # в базе хэш, а не код


def code_from(resp) -> str:
    body = resp.json()["email_notification"]["body_text"]
    line = next(x for x in body.splitlines() if "Код восстановления пароля:" in x)
    return line.rsplit(":", 1)[1].strip()


def test_reset_flow_in_demo_and_sessions_dropped(demo):
    old = login(demo, CITIZEN)
    r = demo.post("/api/auth/forgot-password", json={"email": CITIZEN[0]})
    code = code_from(r)
    assert demo.post("/api/auth/reset-password", json={"email": CITIZEN[0], "code": code, "new_password": "short"}).status_code == 422
    ok = demo.post("/api/auth/reset-password", json={"email": CITIZEN[0], "code": code, "new_password": "new-password-1"})
    assert ok.status_code == 200
    assert demo.get("/api/profile", headers=old).status_code == 401           # прежний вход завершён
    assert demo.post("/api/auth/login", json={"email": CITIZEN[0], "password": CITIZEN[1]}).status_code == 401
    login(demo, (CITIZEN[0], "new-password-1"))
    again = demo.post("/api/auth/reset-password", json={"email": CITIZEN[0], "code": code, "new_password": "new-password-2"})
    assert again.status_code == 422                                           # код одноразовый


def test_reset_code_guessing_is_limited(demo):
    demo.post("/api/auth/forgot-password", json={"email": CITIZEN[0]})
    codes = [demo.post("/api/auth/reset-password", json={"email": CITIZEN[0], "code": f"{i:06d}", "new_password": "new-password-1"}).status_code
             for i in range(7)]
    assert codes[:5] == [422] * 5 and codes[5:] == [429, 429]


def test_forgot_password_is_limited(demo):
    codes = [demo.post("/api/auth/forgot-password", json={"email": CITIZEN[0]}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_login_guessing_is_limited(demo):
    codes = [demo.post("/api/auth/login", json={"email": ADMIN[0], "password": f"wrong-{i}"}).status_code for i in range(9)]
    assert codes[:8] == [401] * 8 and codes[8] == 429
    assert demo.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}).status_code == 429


# ------------------------------------------------------------------ регистрация, профиль
def register(c: TestClient, email: str, password: str = "password-1") -> dict:
    r = c.post("/api/auth/register", json={"email": email, "password": password, "full_name": "Тест Тестов"})
    assert r.status_code == 200, r.text
    c.cookies.clear()
    return {"authorization": "Bearer " + r.json()["token"]}


def test_register_password_length_and_role(demo):
    assert demo.post("/api/auth/register", json={"email": "a@example.org", "password": "1234567", "full_name": "Тест"}).status_code == 422
    h = register(demo, "a@example.org")
    assert demo.get("/api/profile", headers=h).json()["user"]["role"] == "user"
    assert demo.get("/api/admin/users", headers=h).status_code == 403


def test_email_change_needs_password_and_does_not_expose_others(demo):
    h = register(demo, "b@example.org")
    body = {"full_name": "Тест Тестов", "email": "resident5@kaliningrad.ru"}
    assert demo.post("/api/profile", headers=h, json=body).status_code == 422                   # без пароля нельзя
    assert demo.post("/api/profile", headers=h, json={**body, "current_password": "password-1"}).status_code == 200
    # жалобы и письма выбираются по учётной записи, а не по совпадению почты
    assert demo.get("/api/portal/my-complaints", headers=h).json()["items"] == []
    assert all(m["user_id"] is not None for m in demo.get("/api/portal/my-emails", headers=h).json()["items"])


def test_password_change_drops_other_sessions(demo):
    first = register(demo, "c@example.org")
    second = login(demo, ("c@example.org", "password-1"))
    r = demo.post("/api/profile/password", headers=first, json={"current_password": "password-1", "new_password": "password-2"})
    assert r.status_code == 200
    assert demo.get("/api/profile", headers=first).status_code == 200
    assert demo.get("/api/profile", headers=second).status_code == 401


# ------------------------------------------------------------------ жалобы
def test_complaint_flow_and_no_double_resolve(demo):
    citizen, worker = login(demo, CITIZEN), login(demo, WORKER)
    r = demo.post("/api/portal/complaints", headers=citizen, json={"text": "В подъезде третий день нет отопления, батареи холодные"})
    assert r.status_code == 200, r.text
    cid = r.json()["complaint_id"]
    assert demo.post(f"/api/worker/complaints/{cid}/resolve", headers=citizen, json={"resolution_note": "сделано"}).status_code == 403
    assert demo.post(f"/api/worker/complaints/{cid}/take", headers=worker, json={}).status_code == 200
    assert demo.post(f"/api/worker/complaints/{cid}/resolve", headers=worker, json={"resolution_note": "Запущен стояк"}).status_code == 200
    assert demo.post(f"/api/worker/complaints/{cid}/resolve", headers=worker, json={"resolution_note": "Запущен стояк"}).status_code == 409
    assert demo.post(f"/api/worker/complaints/{cid}/take", headers=worker, json={}).status_code == 409


def test_repeat_complaints_do_not_move_house_again(tmp_path, monkeypatch):
    c, path = make(tmp_path, monkeypatch, True)
    h = login(c, CITIZEN)
    text = "В подъезде третий день нет отопления, батареи холодные"

    def risk() -> list:
        con = sqlite3.connect(path / "domovoy.db")
        try:
            hid = con.execute("SELECT house_id FROM portal_users WHERE email = ?", (CITIZEN[0],)).fetchone()[0]
            return con.execute("SELECT risk_f, risk_l FROM house_daily WHERE house_id = ? ORDER BY date DESC LIMIT 1", (hid,)).fetchall()
        finally:
            con.close()

    assert c.post("/api/portal/complaints", headers=h, json={"text": text}).status_code == 200
    after_first = risk()
    for _ in range(3):
        assert c.post("/api/portal/complaints", headers=h, json={"text": text}).status_code == 200
    assert risk() == after_first


def test_complaints_per_hour_limited(demo):
    h = login(demo, CITIZEN)
    codes = [demo.post("/api/portal/complaints", headers=h, json={"text": f"Течёт крыша над квартирой, вода на потолке {i}"}).status_code
             for i in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


# ------------------------------------------------------------------ капча
def test_captcha_has_no_text_and_is_required_without_test_flag(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, True)
    svg = c.get("/api/auth/captcha").json()["svg"]
    assert "<text" not in svg and "<line" in svg


def test_login_asks_captcha_only_after_three_wrong_passwords(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, True)
    bad = {"email": ADMIN[0], "password": "не тот пароль", "captcha_id": "нет-такой", "captcha_answer": "0000"}
    assert c.post("/api/auth/login-state", json={"email": ADMIN[0]}).json() == {"captcha": False}
    for _ in range(3):
        assert c.post("/api/auth/login", json=bad).status_code == 401       # капчу ещё не спрашивают
    assert c.post("/api/auth/login-state", json={"email": ADMIN[0]}).json() == {"captcha": True}
    r = c.post("/api/auth/login", json={**bad, "password": ADMIN[1]})
    assert r.status_code == 422 and "капч" in r.json()["detail"].lower()    # теперь без верного кода не войти
    cap = c.get("/api/auth/captcha").json()
    assert c.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1], "captcha_id": cap["captcha_id"],
                                           "captcha_answer": "не тот код"}).status_code == 422
    assert c.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}).status_code == 200  # тестовый клиент
    assert c.post("/api/auth/login-state", json={"email": ADMIN[0]}).json() == {"captcha": False}        # после входа сброс


# ------------------------------------------------------------------ чужие запросы и заголовки
def test_foreign_host_and_origin_rejected(demo):
    assert demo.get("/api/auth/captcha", headers={"host": "evil.example"}).status_code == 403
    r = demo.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    r = demo.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}, headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403
    assert demo.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]},
                     headers={"origin": "http://testserver"}).status_code == 200


def test_allowed_hosts_from_environment(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, True, DOMOVOY_ALLOWED_HOSTS="domovoy.example, other.example")
    assert c.get("/api/auth/captcha", headers={"host": "domovoy.example"}).status_code == 200
    assert c.get("/api/auth/captcha", headers={"host": "evil.example"}).status_code == 403


def test_security_headers_and_no_docs(demo):
    r = demo.get("/api/auth/captcha")
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert demo.get("/openapi.json").headers.get("content-type", "").startswith("text/html") or demo.get("/openapi.json").status_code == 404
    assert "swagger" not in demo.get("/docs").text.lower()


@pytest.mark.parametrize("path", ["/%5C%5Cevil.example%5Cshare%5Cfile", "/C:%5CWindows%5Cwin.ini", "/..%2F..%2Fpyproject.toml",
                                  "/%2F%2Fevil.example/share"])
def test_static_path_never_leaves_site_folder(demo, path):
    r = demo.get(path)
    assert r.status_code in (200, 404)
    assert "[project]" not in r.text and "for 16-bit app support" not in r.text


def test_smtp_placeholder_password_means_no_sending(tmp_path, monkeypatch):
    c, _ = make(tmp_path, monkeypatch, True, SMTP_PASSWORD="YOUR_SMTP_PASSWORD_HERE", SMTP_HOST="mail.invalid")
    h = login(c, ADMIN)
    assert c.get("/api/admin/smtp", headers=h).json()["has_password"] is False
    mail = c.post("/api/auth/forgot-password", json={"email": CITIZEN[0]}).json()["email_notification"]
    assert mail["status"] == "delivered_local" and "не ответил" not in mail["smtp_info"]


def test_menu_layout_is_kept_per_account(demo):
    h = login(demo, ADMIN)
    assert demo.get("/api/profile", headers=h).json()["user"]["menu_layout"] == "top"
    assert demo.post("/api/profile/menu", json={"layout": "диагональ"}, headers=h).status_code == 422
    assert demo.post("/api/profile/menu", json={"layout": "side"}, headers=h).json()["menu_layout"] == "side"
    assert demo.get("/api/profile", headers=h).json()["user"]["menu_layout"] == "side"
    assert demo.get("/api/auth/me", headers=h).json()["user"]["menu_layout"] == "side"   # и после перезагрузки страницы
    w = login(demo, ("worker@anisim-site.ru", "worker123"))
    assert demo.get("/api/profile", headers=w).json()["user"]["menu_layout"] == "top"      # у другого человека — своё
    assert demo.post("/api/profile/menu", json={"layout": "side"}).status_code == 401
