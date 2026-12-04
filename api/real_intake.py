"""API приёма обращений из внешних систем (ПОС, ГИС ЖКХ, ОНФ, СЭД «Дело», другая система).

Внешняя система входит не под учётной записью, а с ключом источника в заголовке X-Api-Key. Ключ выпускает
главный админ в «Настройках системы → Интеграции»; хранится только его отпечаток. Расчёт — в
core/domovoy/real/intake.py.
"""
from __future__ import annotations

from fastapi import Body, HTTPException, Request

from api.portal import RateLimiter, _classify_text, _client_ip
from domovoy.real import intake as IN

BAD_KEYS = 20              # столько неверных ключей с одного адреса за WINDOW секунд — и адрес ждёт
WINDOW = 600.0


def register(app, ctx) -> None:
    limiter = RateLimiter()

    def resolve(address: str):
        fn = getattr(app.state, "resolve_address", None)
        return fn(address) if fn else None

    def classify(body: str) -> str:
        return _classify_text(body)["topic"]

    def guard(request: Request, source: str) -> None:
        """Пускает только с верным ключом включённого источника. Чужому не говорит, чего именно не хватило."""
        who = f"intake:{_client_ip(request)}"
        if not limiter.allowed(who, BAD_KEYS, WINDOW):
            raise HTTPException(429, "Слишком много запросов с неверным ключом. Повторите позже")
        key = (request.headers.get("x-api-key") or "").strip()
        if not ctx.read(lambda con, today: IN.check_key(con, source, key)):
            limiter.hit(who, BAD_KEYS, WINDOW)
            raise HTTPException(401, "Ключ неверен или источник выключен")

    def run(fn):
        try:
            return fn()
        except IN.IntakeError as e:
            raise HTTPException(e.status, str(e))

    # ------------------------------------------------------------- для внешних систем
    @app.get("/api/integrations/schema")
    def schema():
        """Какие поля принимаем и как они могут называться. Открыто: здесь нет данных, только описание."""
        return ctx.J(IN.schema())

    @app.post("/api/integrations/{source}/appeals")
    def accept(request: Request, source: str, payload: dict = Body(...)):
        """Принять одно обращение (объект с полями) или пачку ({"items": [...]})."""
        guard(request, source)
        many = isinstance(payload.get("items"), list)

        def work(con, today):
            if many:
                return IN.accept_many(con, source, payload["items"], today, resolve, ctx.on_created, classify)
            return IN.accept(con, source, payload, today, resolve, ctx.on_created, classify)
        return ctx.J({"ok": True, **run(lambda: ctx.write(work))})

    @app.get("/api/integrations/{source}/appeals/{external_id}")
    def status(request: Request, source: str, external_id: str):
        """Что стало с обращением: принято, в работе, решено, отклонено."""
        guard(request, source)
        out = ctx.read(lambda con, today: IN.status_for(con, source, external_id, today))
        if not out:
            raise HTTPException(404, "Обращение с таким номером от этого источника не поступало")
        return ctx.J(out)

    # ------------------------------------------------------------- настройка: только главный админ
    @app.get("/api/admin/integrations")
    def overview(request: Request):
        ctx.require(request, ("admin",))
        return ctx.J({"sources": ctx.write(lambda con, today: IN.overview(con)), "batch_max": IN.BATCH_MAX,
                      "fields": IN.schema()["fields"]})

    @app.post("/api/admin/integrations/{source}/key")
    def issue(request: Request, source: str):
        """Выпустить ключ. Показывается один раз; прежний ключ источника перестаёт работать."""
        ctx.require(request, ("admin",))
        return ctx.J({"ok": True, "key": run(lambda: ctx.write(lambda con, today: IN.issue_key(con, source)))})

    @app.post("/api/admin/integrations/{source}/enabled")
    def enabled(request: Request, source: str, on: bool = Body(..., embed=True)):
        ctx.require(request, ("admin",))
        run(lambda: ctx.write(lambda con, today: IN.set_enabled(con, source, on)))
        return ctx.J({"ok": True, "enabled": on})
