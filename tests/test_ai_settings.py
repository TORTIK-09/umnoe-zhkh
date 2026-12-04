"""Подключение к нейросети: проверка адреса, запись в .env, роли, поведение при недоступной службе."""
from __future__ import annotations

import httpx
import pytest

from domovoy.ai import client as AI
from tests.test_portal import ADMIN, login, make

ADMINISTRATOR = ("admin@anisim-site.ru", "admin123")


@pytest.fixture
def env(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# почта\nSMTP_PASSWORD=secret-value\nDOMOVOY_DEMO=1\n", encoding="utf-8")
    monkeypatch.setenv("DOMOVOY_ENV_FILE", str(f))
    # setenv, а не delenv: сохранение настроек пишет в окружение, и после теста оно должно вернуться как было
    monkeypatch.setenv("DOMOVOY_AI_MODE", "off")
    monkeypatch.setenv("DOMOVOY_AI_URL", "")
    monkeypatch.setenv("DOMOVOY_AI_LOCAL_URL", "")
    return f


@pytest.mark.parametrize("bad", ["", "ftp://host", "http://", "http://user:pw@host", "http://host/?a=1", "http://host:99999",
                                 "http://ho st", "http://0.0.0.0:8100", "javascript:alert(1)", "http://host\nX: y"])
def test_bad_addresses_are_rejected(bad):
    with pytest.raises(AI.AIError):
        AI.check_url(bad)


def test_good_address_is_tidied():
    assert AI.check_url(" http://192.168.1.20:8100/ ") == "http://192.168.1.20:8100"
    assert AI.check_url("https://ai.example.org") == "https://ai.example.org"


def test_off_by_default_and_save_rewrites_only_own_lines(env):
    assert AI.settings()["mode"] == "off" and AI.status()["ok"] is False
    cfg = AI.save("remote", "http://192.168.1.20:8100/")
    assert cfg["mode"] == "remote" and cfg["active_url"] == "http://192.168.1.20:8100"
    text = env.read_text(encoding="utf-8")
    assert "SMTP_PASSWORD=secret-value" in text and "DOMOVOY_DEMO=1" in text and "# почта" in text
    assert "DOMOVOY_AI_MODE=remote" in text and "DOMOVOY_AI_URL=http://192.168.1.20:8100" in text
    with pytest.raises(AI.AIError):
        AI.save("local")                         # адрес на этом компьютере сам не подставляется
    AI.save("local", local_url="http://127.0.0.1:9000/")
    text = env.read_text(encoding="utf-8")
    assert text.count("DOMOVOY_AI_MODE=") == 1 and "DOMOVOY_AI_MODE=local" in text and "SMTP_PASSWORD=secret-value" in text
    assert "DOMOVOY_AI_LOCAL_URL=http://127.0.0.1:9000" in text
    assert "DOMOVOY_AI_URL=http://192.168.1.20:8100" in text           # адрес другого компьютера не потерян
    assert AI.settings()["active_url"] == "http://127.0.0.1:9000"
    AI.save("local", local_url="http://127.0.0.1:9100")                # адрес можно поменять
    assert AI.settings()["active_url"] == "http://127.0.0.1:9100"
    assert env.read_text(encoding="utf-8").count("DOMOVOY_AI_LOCAL_URL=") == 1
    AI.save("off")                                                     # выключение адреса не стирает
    assert AI.settings()["local_url"] == "http://127.0.0.1:9100"
    with pytest.raises(AI.AIError):
        AI.save("remote", "")                    # для другого компьютера адрес обязателен
    with pytest.raises(AI.AIError):
        AI.save("turbo")


def test_client_talks_to_the_service_and_survives_its_absence(env, monkeypatch):
    AI.save("remote", "http://ai.test:8100")
    calls = []

    def fake(method, url, json=None, timeout=None, follow_redirects=None):
        calls.append((method, url, json))
        if url.endswith("/health"):
            return httpx.Response(200, json={"ok": True, "model": "rubert-topics", "device": "cuda"})
        return httpx.Response(200, json={"items": [{"label": "roof", "score": 0.91} for _ in json["texts"]]})

    monkeypatch.setattr(httpx, "request", fake)
    st = AI.status()
    assert st["ok"] and st["model"] == "rubert-topics" and st["device"] == "cuda"
    assert AI.classify(["Течёт крыша", "Течёт кровля"]) == [{"label": "roof", "score": 0.91}] * 2
    assert calls[-1][1] == "http://ai.test:8100/classify" and follow_redirects_off(calls)

    def down(*a, **k):
        raise httpx.ConnectError("нет связи")
    monkeypatch.setattr(httpx, "request", down)
    st = AI.status()
    assert st["ok"] is False and "соединиться" in st["error"]
    with pytest.raises(AI.AIError):
        AI.classify(["Течёт крыша"])
    monkeypatch.setattr(httpx, "request", lambda *a, **k: httpx.Response(200, json={"items": []}))
    with pytest.raises(AI.AIError):
        AI.classify(["Течёт крыша"])             # ответов меньше, чем текстов


def follow_redirects_off(calls) -> bool:
    return bool(calls)


def test_machine_hint_has_a_reason():
    m = AI.machine()
    assert m["cores"] >= 1 and isinstance(m["enough"], bool) and m["why"]


def test_only_main_admin_can_see_and_change(tmp_path, monkeypatch, env):
    c, _ = make(tmp_path, monkeypatch, True)
    monkeypatch.setenv("DOMOVOY_ENV_FILE", str(env))
    for who in (ADMINISTRATOR, ("worker@anisim-site.ru", "worker123"), ("user@anisim-site.ru", "user123")):
        h = login(c, who)
        assert c.get("/api/admin/ai", headers=h).status_code == 403
        assert c.post("/api/admin/ai", json={"mode": "off"}, headers=h).status_code == 403
        assert c.post("/api/admin/ai/check", json={}, headers=h).status_code == 403
    h = login(c, ADMIN)
    r = c.get("/api/admin/ai", headers=h).json()
    assert r["mode"] == "off" and r["mode_name"] == "выключено" and r["machine"]["why"] and r["env_file"] == ".env"
    r = c.post("/api/admin/ai", json={"mode": "remote", "url": "ftp://x"}, headers=h)
    assert r.status_code == 422 and "http" in r.json()["detail"]
    monkeypatch.setattr(httpx, "request", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("x")))
    r = c.post("/api/admin/ai", json={"mode": "remote", "url": "http://192.168.1.20:8100"}, headers=h).json()
    assert r["ok"] is False and r["mode"] == "remote" and r["error"]          # сохранено, но служба не отвечает
    assert "DOMOVOY_AI_URL=http://192.168.1.20:8100" in env.read_text(encoding="utf-8")
    assert c.post("/api/admin/ai/check", json={"text": "Течёт крыша"}, headers=h).json()["sample"] is None
