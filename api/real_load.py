"""API части 4 «Нагрузка» (спека 4): загрузка инспекторов, история, сигналы, переброс.

Заглушка: наполняет владелец части. Что нужно сделать — docs/specs/04-razdelenie.md.
ctx — общие средства из api/real_tasks.py: eng, write_lock, J, require(request, роли), write(fn), read(fn),
today_of(con), decorate(con, rows, today), ADMINS, INSPECTOR, STAFF, send_email, letters_to, demo.
"""
from __future__ import annotations


def register(app, ctx) -> None:
    """Маршруты части. Каждый начинается с ctx.require(request, роли)."""
