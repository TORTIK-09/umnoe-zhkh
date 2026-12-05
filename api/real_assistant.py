"""API помощника: вопрос человека → ответ цифрами из системы и ссылки на разделы.

Доступен каждому вошедшему, включая жителя: ответ собирается только из того, что этой роли и так видно.
Вопросы не сохраняются. Если главный админ подключил службу нейросети, вопрос, который не удалось понять
по словам, уходит на её адрес (как и тексты обращений) — она выбирает подходящее намерение из готового списка;
ответ всё равно собирает алгоритм. Расчёт — в core/domovoy/real/assistant.py.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from fastapi import Body, HTTPException, Request
from fastapi.responses import Response

from domovoy.ai import client as AI
from domovoy.real import assistant as AS
from domovoy.real import assistant_xlsx as AX
from domovoy.real import tasks as T

ROLES = ("user", "worker", "administrator", "admin")
PER_MINUTE = 40
EXPORTS_PER_MINUTE = 10
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
AI_TIMEOUT = 3.0          # разговор не ждёт: дольше — отвечаем без нейросети
AI_PAUSE = 60.0           # после сбоя минуту к службе не ходим, чтобы каждый вопрос не висел


INDEX = Path(__file__).resolve().parents[1] / "web" / "dist" / "index.html"
_build = {"at": 0.0, "name": None}


def build_name() -> str | None:
    """Имя главного файла текущей сборки сайта. По нему открытая вкладка узнаёт, что она устарела."""
    try:
        at = INDEX.stat().st_mtime
        if at != _build["at"]:
            m = re.search(r"assets/(index-[A-Za-z0-9_-]+\.js)", INDEX.read_text(encoding="utf-8"))
            _build.update(at=at, name=m.group(1) if m else None)
    except OSError:
        return None
    return _build["name"]


class AiHelp:
    """Нейросеть как помощник разбора. Любой сбой — тихо, без неё; возможность, которой у службы нет, запоминается."""

    def __init__(self) -> None:
        self.down_until = 0.0
        self.no_match = False

    def on(self) -> bool:
        return AI.settings()["mode"] != "off" and time.time() >= self.down_until

    def _fail(self, e: Exception) -> None:
        self.down_until = time.time() + AI_PAUSE

    def match(self, text: str, options: list[dict]):
        if self.no_match or not self.on():
            return None
        try:
            return AI.match(text, options, timeout=AI_TIMEOUT)
        except AI.AIError as e:
            if "404" in str(e) or "405" in str(e):      # служба старая: выбирать по смыслу не умеет
                self.no_match = True
            else:
                self._fail(e)
            return None

    def topic(self, text: str):
        if not self.on():
            return None
        try:
            data = AI._call("POST", "/classify", {"texts": [text[:1000]]}, timeout=AI_TIMEOUT)
            it = (data.get("items") or [{}])[0]
            return str(it.get("label") or ""), float(it.get("score"))
        except (AI.AIError, TypeError, ValueError, IndexError, AttributeError) as e:
            self._fail(e)
            return None


def register(app, ctx) -> None:
    from api.portal import RateLimiter                               # noqa: PLC0415
    from api.portal import _classify_text                             # noqa: PLC0415
    limiter = RateLimiter()
    ai = AiHelp()
    app.state.assistant_ai = ai

    def topic_of(body: str) -> str:
        return _classify_text(body)["topic"]

    @app.post("/api/real/assistant/ask")
    def ask(request: Request, question: str = Body(""), path: str = Body(""), thread: dict | None = Body(None, alias="ctx")):
        sess = ctx.require(request, ROLES)
        if len(question) > 500 or len(path) > 200:
            raise HTTPException(422, "Вопрос слишком длинный — напишите короче")
        who = f"assistant:{sess['user_id']}"
        if not limiter.allowed(who, PER_MINUTE, 60):
            raise HTTPException(429, "Слишком много вопросов подряд. Подождите минуту")
        limiter.hit(who, PER_MINUTE, 60)
        return ctx.J({"ok": True, "build": build_name(), **ctx.read(lambda con, today: AS.ask(
            con, sess["role"], int(sess["user_id"]), today, question, path, topic_of, ai if ai.on() else None,
            thread if isinstance(thread, dict) and len(thread) <= 6 else None))})

    @app.post("/api/real/assistant/export")
    def export(request: Request, spec: dict = Body(..., embed=True, alias="export")):
        """Файл Excel по тому, что помощник только что показал: список заявок по условиям, нагрузка, сводка."""
        sess = ctx.require(request, ("worker", "administrator", "admin"))
        who = f"assistant-export:{sess['user_id']}"
        if not limiter.allowed(who, EXPORTS_PER_MINUTE, 60):
            raise HTTPException(429, "Слишком много выгрузок подряд. Подождите минуту")
        limiter.hit(who, EXPORTS_PER_MINUTE, 60)
        try:
            name, data, _ = ctx.read(lambda con, today: AX.build(con, sess["role"], int(sess["user_id"]), today, spec))
        except T.TaskError as e:
            raise HTTPException(e.status, str(e))
        return Response(data, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                        "Cache-Control": "no-store"})
