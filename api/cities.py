"""Несколько городов в одном сервере: настоящий (наборы данных кейса) и вымышленный (генератор).

Каждый город — отдельная база и отдельное приложение со своими учётными записями и жалобами.
Город запроса берётся из заголовка X-Domovoy-City или cookie domovoy_city; по умолчанию — настоящий.
"""
from __future__ import annotations

import json
from http.cookies import SimpleCookie
from pathlib import Path

from api.app import create_app

# порядок = приоритет по умолчанию
KNOWN = [
    ("real", "real", "Калининградская область", "Настоящие обращения и протоколы жилищного надзора"),
    ("demo", "demo", "Вымышленный город", "Сгенерированный город с известной «правдой» — для проверки метода"),
]
HEADER = b"x-domovoy-city"
COOKIE = "domovoy_city"


def city_router(data_root: Path):
    apps, info = {}, []
    for key, folder, name, about in KNOWN:
        d = Path(data_root) / folder
        if (d / "domovoy.db").exists():
            apps[key] = create_app(d, city_key=key)
            info.append({"key": key, "name": name, "about": about, "kind": "real" if key == "real" else "demo"})
    if not apps:
        raise RuntimeError(f"В {data_root} нет ни одной собранной базы — сначала выполните сборку (run.ps1 build)")
    default = info[0]["key"]

    def pick(scope) -> str:
        key = None
        for k, v in scope.get("headers") or []:
            if k == HEADER:
                key = v.decode("latin-1").strip()
                break
        if key is None:
            for k, v in scope.get("headers") or []:
                if k == b"cookie":
                    c = SimpleCookie()
                    try:
                        c.load(v.decode("latin-1"))
                    except Exception:
                        break
                    key = c[COOKIE].value if COOKIE in c else None
                    break
        return key if key in apps else default

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                msg = await receive()
                if msg["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif msg["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        if scope["type"] != "http":
            return
        key = pick(scope)
        if scope["path"] == "/api/cities" and scope["method"] in ("GET", "HEAD"):
            body = json.dumps({"cities": info, "default": default, "current": key}, ensure_ascii=False).encode()
            await send({"type": "http.response.start", "status": 200, "headers": [
                (b"content-type", b"application/json"), (b"cache-control", b"no-store"),
                (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": b"" if scope["method"] == "HEAD" else body})
            return
        await apps[key](scope, receive, send)

    app.cities = info          # для тестов и запуска
    app.apps = apps
    return app
