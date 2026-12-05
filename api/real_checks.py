"""API нейросети-фильтра (спека 5, пункт 3): вкладка «Проверка» — расхождения правил и нейросети, решения по ним.

Только администратору. Проверка идёт в фоне: поток раз в минуту отдаёт нейросети пачку ещё не проверенных
заявок «На рассмотрении». Нейросеть выключена или не отвечает — проход пропускается.
"""
from __future__ import annotations

import os
import threading

from fastapi import Body, Query, Request

from domovoy.ai import client as AI
from domovoy.real import checks as C

PASS_SECONDS = 60.0


def register(app, ctx) -> None:
    state = {"error": None}

    def one_pass() -> dict:
        """Один проход проверки. Наружу уходит только текст обращения. Никогда не падает."""
        if AI.settings()["mode"] == "off":
            state["error"] = None
            return {"checked": 0, "flags": 0, "skipped": "off"}
        try:
            rows = ctx.read(lambda con, today: C.todo(con))
            if not rows:
                return {"checked": 0, "flags": 0}
            answers = AI.classify([r["text"] for r in rows])          # сеть — вне блокировки записи

            def save(con, today):
                flags = 0
                for r, a in zip(rows, answers):
                    res = C.compare(r, a.get("label") or "", a.get("score"))
                    C.save(con, r["task_id"], "intake", res, today)
                    flags += res["differs"]
                return {"checked": len(rows), "flags": flags}
            state["error"] = None
            return ctx.write(save)
        except AI.AIError as e:
            state["error"] = str(e)
            return {"checked": 0, "flags": 0, "skipped": "error"}

    app.state.checks_pass = one_pass

    @app.get("/api/real/checks")
    def listing(request: Request, scope: str = Query("open", pattern="^(open|decided)$")):
        ctx.require(request, ctx.ADMINS)
        mode = AI.settings()["mode"]
        return ctx.J(ctx.read(lambda con, today: {
            "items": C.listing(con, scope), "stats": C.stats(con), "ai_on": mode != "off", "ai_error": state["error"]}))

    @app.post("/api/real/checks/run")
    def run(request: Request):
        """Проверить ещё одну пачку сейчас, не дожидаясь фонового прохода."""
        ctx.require(request, ctx.ADMINS)
        return ctx.J({"ok": True, **one_pass(), "ai_error": state["error"]})

    @app.post("/api/real/checks/{check_id}/decide")
    def decide(request: Request, check_id: int, decision: str = Body(..., embed=True)):
        sess = ctx.require(request, ctx.ADMINS)
        return ctx.J({"ok": True, **ctx.write(lambda con, today: C.decide(con, check_id, decision, int(sess["user_id"]), today))})

    def watch(stop: threading.Event) -> None:
        while not stop.wait(PASS_SECONDS):
            try:
                one_pass()
            except Exception:                              # noqa: BLE001 — сбой прохода работу не останавливает
                pass

    if os.environ.get("DOMOVOY_TESTING") != "1" and os.environ.get("DOMOVOY_CHECKS_WATCH", "1") != "0":
        stop = threading.Event()
        threading.Thread(target=watch, args=(stop,), name="checks-watch", daemon=True).start()
        app.state.checks_watch_stop = stop
