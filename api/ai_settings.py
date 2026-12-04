"""API настроек подключения к нейросети. Только главный админ: адрес службы задаёт, куда сервер ходит сам."""
from __future__ import annotations

from fastapi import Body, HTTPException, Request

from domovoy.ai import client as AI

MODE_NAMES = {"off": "выключено", "local": "на этом компьютере", "remote": "на другом компьютере"}


def register_ai(app, J) -> None:
    def admin(request: Request) -> dict:
        return app.state.require_user(request, allowed_roles=("admin",))

    def view(probe: bool = False) -> dict:
        """Настройки для страницы. Без probe в сеть не ходит: страница открывается и сохраняет сразу,
        а связь проверяется отдельно, по шагам (/probe)."""
        st = AI.status() if probe else {**AI.settings(), "ok": None, "model": None, "device": None, "error": None}
        return {**st, "mode_name": MODE_NAMES[st["mode"]], "machine": AI.machine(),
                "env_file": AI.env_path().name, "local_example": AI.LOCAL_DEFAULT}

    @app.get("/api/admin/ai")
    def get(request: Request):
        admin(request)
        return J(view())

    @app.post("/api/admin/ai")
    def save(request: Request, mode: str = Body(...), url: str = Body(""), local_url: str = Body("")):
        admin(request)
        try:
            AI.save(mode, url, local_url)
        except AI.AIError as e:
            raise HTTPException(422, str(e))
        except OSError:
            raise HTTPException(500, "Не удалось записать настройки в файл .env: проверьте права на запись")
        return J({"ok": True, **view()})

    @app.post("/api/admin/ai/check")
    def check(request: Request, text: str = Body("", embed=True)):
        """Проверка связи; с текстом — ещё и пробный разбор одного обращения."""
        admin(request)
        st = view(probe=True)
        sample = None
        if st["ok"] and text.strip():
            try:
                sample = AI.classify([text.strip()])[0]
            except AI.AIError as e:
                st["ok"], st["error"] = False, str(e)
        return J({**st, "sample": sample})

    @app.get("/api/admin/ai/steps")
    def steps(request: Request):
        admin(request)
        return J({"steps": [{"key": k, "title": t} for k, t in AI.STEPS]})

    @app.post("/api/admin/ai/probe")
    def probe(request: Request, step: str = Body(...), text: str = Body("")):
        """Один шаг проверки подключения: страница зовёт шаги по очереди и показывает ход проверки."""
        admin(request)
        if step not in dict(AI.STEPS):
            raise HTTPException(422, "Неизвестный шаг проверки")
        return J({"step": step, **AI.probe(step, text)})
