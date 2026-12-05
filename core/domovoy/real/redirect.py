"""Review and record transfers of requests outside housing supervision."""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
from typing import Optional
import json
from pathlib import Path
import re

from sqlalchemy import text

from . import tasks

_EMAIL_ATOM = re.compile(r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+", re.IGNORECASE | re.ASCII)
_DOMAIN_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.IGNORECASE | re.ASCII)
_EMAIL_EVENT = "Почта заявителя изменена"


@lru_cache(maxsize=1)
def _scope_words():
    config = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
    return {key: re.compile("|".join(patterns), re.IGNORECASE) for key, patterns in config.items()}


def matches_keywords(description: Optional[str]) -> bool:
    """Identify explicit public infrastructure, keeping mixed house requests for review."""
    words = _scope_words()
    description = description or ""
    return bool(words["outside"].search(description) and not words["inside"].search(description))


def deadline(task: dict) -> date:
    return tasks.day(task.get("redirect_until")) or (
        tasks.day(task["created_at"]) + timedelta(days=tasks.REDIRECT_DAYS)
    )


def open_task(con, task_id: int) -> dict:
    task = tasks.task_row(con, task_id)
    if not task or task["status"] != "review" or not task["out_of_scope"] or task["assignee_id"] is not None:
        raise tasks.TaskError("Заявки больше нет в списке «Не по теме». Обновите список.", 404)
    return task


def _validate_email(address: str) -> None:
    local, _, domain = address.partition("@")
    try:
        ascii_domain = domain.encode("idna").decode("ascii")
    except UnicodeError:
        ascii_domain = ""
    labels = ascii_domain.split(".")
    if (len(local) > 64 or len(local) + 1 + len(ascii_domain) > 254 or len(labels) < 2
            or not all(_EMAIL_ATOM.fullmatch(part) for part in local.split("."))
            or not all(_DOMAIN_LABEL.fullmatch(label) for label in labels)):
        raise tasks.TaskError("Введите один действующий электронный адрес.", 422)


def drafts(task: dict, description: str) -> dict:
    created = tasks.day(task["created_at"])
    reference = f'№ {task["appeal_id"]} от {created:%d.%m.%Y}'
    subject = f"Обращение {reference}"
    draft = (
        f"Кому:\nТема: {subject}\n\n"
        "Просим рассмотреть обращение в пределах ваших полномочий.\n\n"
        f'Адрес: {task.get("address") or "не указан"}\n'
        f'Тема обращения: {tasks.group_name(task["group_code"])}\n\n'
        f"Текст обращения:\n{description.strip() or 'Текст обращения отсутствует.'}"
    )
    notice = (
        f"Ваше обращение {reference} рассмотрено. Вопрос не относится к полномочиям жилищного надзора, "
        "поэтому обращение направлено в компетентный орган. Ответ по существу вы получите от него."
    )
    return {"draft_text": draft, "notice_text": notice, "notice_subject": f"О перенаправлении. {subject}"}


def change_scope(con, ids: list[int], outside: bool, today: date, actor_id: int) -> int:
    if not ids:
        raise tasks.TaskError("Отметьте хотя бы одну заявку.", 422)
    changed = 0
    for task_id in dict.fromkeys(ids):
        task = tasks.task_row(con, task_id)
        if not task or task["status"] != "review" or task["assignee_id"] is not None:
            raise tasks.TaskError("Одна из заявок уже передана или закрыта. Обновите список.")
        if bool(task["out_of_scope"]) == outside:
            continue
        tasks.set_status(
            con, task_id, "review", today, actor_id, "manual", kind="scope",
            reason="Не наша тема" if outside else "Это наша тема",
            out_of_scope=int(outside), self_answer=0,
            redirect_until=tasks.iso(tasks.day(task["created_at"]) + timedelta(days=tasks.REDIRECT_DAYS)) if outside else None,
        )
        changed += 1
    return changed


def save_email(con, task_id: int, value: str, today: date, actor_id: int) -> str:
    task = open_task(con, task_id)
    email = value.strip()
    if email:
        _validate_email(email)
    if email != (task["applicant_email"] or ""):
        con.execute(text("UPDATE t_tasks SET applicant_email = :email WHERE task_id = :task_id"),
                    {"task_id": task_id, "email": email or None})
        tasks.log_event(con, task_id, "applicant_email_changed", actor_id, "manual", _EMAIL_EVENT, today=today)
    return email


def record_redirect(con, task_id: int, today: date, actor_id: int, notice_text: str | None,
                    without_notice: bool, to_note: str, expected_email: str | None = None) -> bool:
    task = open_task(con, task_id)
    if today > deadline(task):
        raise tasks.TaskError("Срок перенаправления истёк. На заявку ответит инспектор.")
    email = (task["applicant_email"] or "").strip()
    if expected_email is not None and email != expected_email:
        raise tasks.TaskError("Почта заявителя изменилась. Откройте карточку снова и проверьте адрес.")
    if email and without_notice:
        raise tasks.TaskError("У заявки есть адрес. Откройте карточку снова и подтвердите отправку сообщения.")
    if not email and not without_notice:
        raise tasks.TaskError("Укажите почту заявителя или подтвердите перенаправление без сообщения.", 422)
    to_note = " ".join(to_note.split())
    if "@" in to_note:
        raise tasks.TaskError("В заметке укажите название организации без электронного адреса.", 422)

    reason = f"Куда направили: {to_note}" if to_note else None
    if not email:
        reason = f"{reason}. Сообщение заявителю не отправлено" if reason else "Сообщение заявителю не отправлено"
    letter = drafts(task, "")
    body = letter["notice_text"] if notice_text is None else notice_text.strip()
    if email and not body:
        raise tasks.TaskError("Введите текст сообщения заявителю.", 422)
    if email:
        _validate_email(email)
    tasks.set_status(con, task_id, "redirected", today, actor_id, "manual", reason=reason)
    if email:
        tasks.queue_letter(con, task_id, "applicant", email, letter["notice_subject"], body, today=today)
    return bool(email)
