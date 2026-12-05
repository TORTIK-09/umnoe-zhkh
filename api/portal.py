"""Портал обращений жителей, авторизация с разделением ролей (admin, worker, user),
кабинет работника по исправлению жалоб, панель администратора и отправка писем с anisim@anisim-site.ru.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import math
import os
import secrets
import smtplib
import ssl
import threading
import time
from datetime import date as date_cls, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any

import numpy as np
import pandas as pd
from fastapi import APIRouter, Body, FastAPI, HTTPException, Query, Request, Response
from sqlalchemy import Engine, text

from domovoy import config
from domovoy.ingest.address import AddressResolver
from domovoy.nlp import facts as facts_mod, lexicon
from domovoy.rank import score
from domovoy.topics import TOPICS, TOPIC_NAMES

DEFAULT_DOMAIN_EMAIL = "anisim@anisim-site.ru"
ROLES = ("admin", "administrator", "worker", "user")
ROLE_LABELS = {
    "admin": "Админ",
    "administrator": "Администратор",
    "worker": "Работник ЖКХ",
    "user": "Житель (Пользователь)",
}
STATUS_LABELS = {
    "new": "Новое обращение",
    "in_progress": "Принято · В работе",
    "resolved": "Обращение выполнено",
}

PORTAL_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS portal_users (
        user_id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        full_name TEXT NOT NULL,
        role TEXT NOT NULL,
        phone TEXT,
        house_id INTEGER,
        address TEXT,
        apartment INTEGER,
        entrance INTEGER,
        district TEXT,
        created_at TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS portal_sessions (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        view_key TEXT NOT NULL,
        user_agent_hash TEXT NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS portal_complaints (
        complaint_id INTEGER PRIMARY KEY AUTOINCREMENT,
        appeal_id INTEGER NOT NULL,
        user_id INTEGER,
        user_email TEXT NOT NULL,
        user_name TEXT NOT NULL,
        user_phone TEXT,
        house_id INTEGER,
        address TEXT,
        raw_address TEXT,
        entrance INTEGER,
        apartment INTEGER,
        topic TEXT NOT NULL,
        topic_name TEXT NOT NULL,
        text TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'new',
        worker_id INTEGER,
        worker_name TEXT,
        resolution_note TEXT,
        reassign_reason TEXT,
        incident_id INTEGER,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        resolved_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS portal_emails (
        email_id INTEGER PRIMARY KEY AUTOINCREMENT,
        from_email TEXT NOT NULL,
        to_email TEXT NOT NULL,
        user_id INTEGER,
        subject TEXT NOT NULL,
        body_text TEXT NOT NULL,
        body_html TEXT NOT NULL,
        kind TEXT NOT NULL,
        complaint_id INTEGER,
        appeal_id INTEGER,
        status TEXT NOT NULL,
        smtp_info TEXT,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS portal_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_pc_appeal ON portal_complaints(appeal_id)",
    "CREATE INDEX IF NOT EXISTS ix_pc_user ON portal_complaints(user_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_pc_status ON portal_complaints(status, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_pe_to ON portal_emails(to_email, created_at)",
)


MIN_PASSWORD = 8
SMTP_PLACEHOLDERS = {"", "YOUR_SMTP_PASSWORD_HERE", "CHANGE_ME"}


def demo_mode() -> bool:
    """Демо-режим включается только явно (DOMOVOY_DEMO=1): учётные записи с известными паролями
    и показ кода восстановления на экране. По умолчанию выключен."""
    return (os.environ.get("DOMOVOY_DEMO") or "").strip().lower() in ("1", "true", "yes", "on")


def citizen_intake() -> bool:
    """Приём жалоб от жителей через сам портал. По умолчанию выключен: система собирает обращения
    из существующих каналов, а не становится ещё одним. Включается явно (DOMOVOY_CITIZEN_INTAKE=1)."""
    return (os.environ.get("DOMOVOY_CITIZEN_INTAKE") or "").strip().lower() in ("1", "true", "yes", "on")


INTAKE_OFF = ("Приём жалоб через портал отключён: система собирает обращения из существующих каналов "
              "(портал обратной связи, диспетчерская, почта). Подайте обращение через них.")
TERRITORY_ROLES = ("administrator", "worker")


def split_territories(value) -> list[str]:
    return [t.strip() for t in str(value or "").split(";") if t.strip()]


def _testing() -> bool:
    """Послабления для автотестов действуют, только если их явно включил сам запуск тестов."""
    return os.environ.get("DOMOVOY_TESTING") == "1"


MOBILE_SESSION_DAYS = 30


class RateLimiter:
    """Счётчик попыток в памяти процесса: не больше `limit` событий за `window` секунд на ключ."""

    def __init__(self) -> None:
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _fresh(self, key: str, window: float, now: float) -> list[float]:
        items = [t for t in self._hits.get(key, []) if now - t < window]
        if items:
            self._hits[key] = items
        else:
            self._hits.pop(key, None)
        return items

    def allowed(self, key: str, limit: int, window: float) -> bool:
        with self._lock:
            return len(self._fresh(key, window, time.time())) < limit

    def hit(self, key: str, limit: int, window: float) -> bool:
        """Записать событие. False — лимит уже исчерпан, событие не записано."""
        with self._lock:
            now = time.time()
            items = self._fresh(key, window, now)
            if len(items) >= limit:
                return False
            if len(self._hits) > 20000:          # защита памяти от перебора ключей
                self._hits.clear()
            self._hits.setdefault(key, items).append(now)
            return True

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


def _client_ip(req: Request) -> str:
    return (req.client.host if req.client else "") or "unknown"


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _hash_password(password: str, salt: str | None = None) -> str:
    s = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), s.encode("utf-8"), 120_000)
    return f"{s}${dk.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in (stored_hash or ""):
        return False
    salt, _ = stored_hash.split("$", 1)
    return hmac.compare_digest(_hash_password(password, salt), stored_hash)


def _sha256(val: str) -> str:
    return hashlib.sha256(val.encode("utf-8")).hexdigest()


def _ua_hash(req: Request) -> str:
    ua = (req.headers.get("user-agent") or "unknown").strip()
    return _sha256(ua)[:32]


def _classify_text(text_str: str, forced_topic: str | None = None) -> dict[str, Any]:
    hits = lexicon.match(text_str or "")
    sc = lexicon.scores(hits)
    terms = [{"term": h.term, "topic": h.topic} for h in hits]
    ordered = sorted(sc.items(), key=lambda kv: -kv[1])

    if forced_topic and forced_topic in TOPICS:
        topic = forced_topic
        conf = 0.95 if not ordered else max(0.85, min(0.99, sc.get(forced_topic, 2.0) / (sum(sc.values()) + 1.0)))
        topic2 = ordered[0][0] if ordered and ordered[0][0] != topic else (ordered[1][0] if len(ordered) > 1 else None)
        conf2 = 0.25 if topic2 else None
    elif ordered:
        total_w = sum(v for _, v in ordered) or 1.0
        topic = ordered[0][0]
        conf = round(min(0.98, max(0.45, ordered[0][1] / total_w)), 3)
        if len(ordered) > 1:
            topic2 = ordered[1][0]
            conf2 = round(min(0.49, ordered[1][1] / total_w), 3)
        else:
            topic2, conf2 = None, None
    else:
        topic = "other"
        conf = 0.35
        topic2, conf2 = None, None

    subtopic = lexicon.best_subtopic(hits, topic)
    f = facts_mod.extract(text_str or "")
    relevant = bool(TOPICS.get(topic, TOPICS["other"]).inspectable)
    uncertain = bool(conf < config.UNCERTAIN_CONF or topic == "other")
    return {
        "topic": topic,
        "subtopic": subtopic,
        "conf": float(conf),
        "topic2": topic2,
        "conf2": float(conf2) if conf2 is not None else None,
        "terms": terms,
        "relevant": int(relevant),
        "uncertain": int(uncertain),
        "n_hits": len(hits),
        "facts": f,
    }


def _email_html_template(title: str, greeting: str, paragraphs: list[str], details: list[tuple[str, str]], footer: str) -> str:
    rows_html = ""
    if details:
        items = "".join(
            f"<tr><td style='padding:8px 12px;border-bottom:1px solid #e8e3d7;color:#7a8588;font-size:13px;width:36%;'>{html.escape(str(k))}</td>"
            f"<td style='padding:8px 12px;border-bottom:1px solid #e8e3d7;color:#1a2327;font-weight:600;font-size:13px;'>{html.escape(str(v))}</td></tr>"
            for k, v in details
        )
        rows_html = (
            "<table style='width:100%;border-collapse:collapse;margin:16px 0;background:#f3f0e8;border-radius:6px;overflow:hidden;'>"
            f"{items}</table>"
        )
    p_html = "".join(f"<p style='margin:0 0 12px;line-height:1.5;color:#1a2327;'>{html.escape(p)}</p>" for p in paragraphs)
    return f"""<!DOCTYPE html>
<html lang="ru">
<head><meta charset="utf-8"><title>{html.escape(title)}</title></head>
<body style="margin:0;padding:24px;background:#f1eee6;font-family:'Segoe UI',Arial,sans-serif;color:#1a2327;">
  <div style="max-width:600px;margin:0 auto;background:#fbfaf6;border:1px solid #ddd7c9;border-radius:8px;overflow:hidden;">
    <div style="background:#1c6f80;color:#ffffff;padding:16px 24px;display:flex;align-items:center;justify-content:space-between;">
      <div>
        <div style="font-size:18px;font-weight:700;">Домовой — Умное ЖКХ</div>
        <div style="font-size:12px;opacity:0.85;">Официальное уведомление портала ({DEFAULT_DOMAIN_EMAIL})</div>
      </div>
    </div>
    <div style="padding:24px;">
      <h2 style="margin:0 0 14px;font-size:18px;color:#1a2327;">{html.escape(title)}</h2>
      <p style="margin:0 0 14px;font-weight:600;color:#1a2327;">{html.escape(greeting)}</p>
      {p_html}
      {rows_html}
      <p style="margin:18px 0 0;font-size:12px;color:#7a8588;border-top:1px solid #e8e3d7;padding-top:12px;">
        {html.escape(footer)}<br>
        Отправитель: <b>{DEFAULT_DOMAIN_EMAIL}</b>
      </p>
    </div>
  </div>
</body>
</html>"""


def register_portal(
    app: FastAPI,
    eng: Engine,
    write_lock,
    houses: pd.DataFrame,
    meta: dict[str, Any],
    d_max: date_cls,
    weights_at_fn,
    J_fn,
    cookie_name: str = "domovoy_token",
) -> dict[str, Any]:
    """Инициализирует таблицы портала, начальных пользователей и регистрирует маршруты."""
    resolver = AddressResolver(houses.reset_index())
    house_ids_arr = np.array(sorted(int(i) for i in houses.index))
    secret_salt = secrets.token_hex(16)

    def q_dicts(sql: str, **params) -> list[dict[str, Any]]:
        with eng.connect() as con:
            return [dict(r) for r in con.execute(text(sql), params).mappings()]

    def q_one(sql: str, **params) -> dict[str, Any] | None:
        rows = q_dicts(sql, **params)
        return rows[0] if rows else None

    def ex_sql(sql: str, **params) -> int:
        with write_lock, eng.begin() as con:
            res = con.execute(text(sql), params)
            return int(res.lastrowid or 0)

    # 1. Создание схемы и начальных данных
    with write_lock, eng.begin() as con:
        for stmt in PORTAL_SCHEMA:
            con.execute(text(stmt))

        # Дополнительные поля профиля, причины блокировки и таблица сброса паролей
        con.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS portal_password_resets (
                    reset_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL,
                    code TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0
                )
                """
            )
        )
        existing_cols = {r[1] for r in con.execute(text("PRAGMA table_info(portal_users)")).all()}
        if "block_reason" not in existing_cols:
            con.execute(text("ALTER TABLE portal_users ADD COLUMN block_reason TEXT"))
        if "bio" not in existing_cols:
            con.execute(text("ALTER TABLE portal_users ADD COLUMN bio TEXT"))
        if "notify_email" not in existing_cols:
            con.execute(text("ALTER TABLE portal_users ADD COLUMN notify_email INTEGER NOT NULL DEFAULT 1"))
        if "menu_layout" not in existing_cols:      # вид меню: top — сверху, side — слева; выбор за учётной записью
            con.execute(text("ALTER TABLE portal_users ADD COLUMN menu_layout TEXT"))

        existing_pc_cols = {r[1] for r in con.execute(text("PRAGMA table_info(portal_complaints)")).all()}
        if "reassign_reason" not in existing_pc_cols:
            con.execute(text("ALTER TABLE portal_complaints ADD COLUMN reassign_reason TEXT"))

        # Настройки почты по умолчанию
        defaults = {
            "smtp_from": os.environ.get("SMTP_FROM", DEFAULT_DOMAIN_EMAIL),
            "smtp_host": os.environ.get("SMTP_HOST", "mail.anisim-site.ru"),
            "smtp_port": os.environ.get("SMTP_PORT", "465"),
            "smtp_user": os.environ.get("SMTP_USER", DEFAULT_DOMAIN_EMAIL),
            "smtp_password": os.environ.get("SMTP_PASSWORD", ""),
            "smtp_security": os.environ.get("SMTP_SECURITY", "ssl"),
        }
        for k, v in defaults.items():
            con.execute(
                text("INSERT OR IGNORE INTO portal_settings (key, value) VALUES (:k, :v)"),
                {"k": k, "v": str(v)},
            )

        # Начальные пользователи (admin, administrator, worker, user)
        existing_users = con.execute(text("SELECT COUNT(*) FROM portal_users")).scalar() or 0
        now = _now_iso()
        first_hid = int(house_ids_arr[0]) if len(house_ids_arr) else 1
        first_addr = str(houses.at[first_hid, "address"]) if first_hid in houses.index else "г. Калининград"
        if existing_users == 0 and demo_mode():
            # Демо-режим: учётные записи с известными паролями — только для показа, не для настоящих данных
            seed_users = [
                {
                    "email": DEFAULT_DOMAIN_EMAIL,
                    "password_hash": _hash_password("admin123"),
                    "full_name": "Главный Админ (anisim-site.ru)",
                    "role": "admin",
                    "phone": "+7 (900) 100-00-01",
                    "house_id": None,
                    "address": None,
                    "apartment": None,
                    "entrance": None,
                    "district": None,
                    "created_at": now,
                },
                {
                    "email": "admin@anisim-site.ru",
                    "password_hash": _hash_password("admin123"),
                    "full_name": "Инспектор-Администратор (Калининград)",
                    "role": "administrator",
                    "phone": "+7 (900) 100-00-02",
                    "house_id": None,
                    "address": None,
                    "apartment": None,
                    "entrance": None,
                    "district": None,
                    "created_at": now,
                },
                {
                    "email": "worker@anisim-site.ru",
                    "password_hash": _hash_password("worker123"),
                    "full_name": "Иванов Сергей Петрович (Мастер АВР)",
                    "role": "worker",
                    "phone": "+7 (900) 200-10-15",
                    "house_id": None,
                    "address": None,
                    "apartment": None,
                    "entrance": None,
                    "district": None,
                    "created_at": now,
                },
                {
                    "email": "worker2@anisim-site.ru",
                    "password_hash": _hash_password("worker123"),
                    "full_name": "Соколов Дмитрий Андреевич (Инженер ЖКХ)",
                    "role": "worker",
                    "phone": "+7 (900) 200-10-16",
                    "house_id": None,
                    "address": None,
                    "apartment": None,
                    "entrance": None,
                    "district": None,
                    "created_at": now,
                },
                {
                    "email": "user@anisim-site.ru",
                    "password_hash": _hash_password("user123"),
                    "full_name": "Смирнов Алексей Владимирович",
                    "role": "user",
                    "phone": "+7 (900) 300-45-67",
                    "house_id": first_hid,
                    "address": first_addr,
                    "apartment": 14,
                    "entrance": 1,
                    "district": None,
                    "created_at": now,
                },
            ]
            for u in seed_users:
                con.execute(
                    text(
                        "INSERT INTO portal_users (email, password_hash, full_name, role, phone, house_id, address, "
                        "apartment, entrance, district, created_at, active) "
                        "VALUES (:email, :password_hash, :full_name, :role, :phone, :house_id, :address, "
                        ":apartment, :entrance, :district, :created_at, 1)"
                    ),
                    u,
                )
        # Вне демо-режима первый главный админ создаётся из переменных окружения, если админа ещё нет
        boot_email = (os.environ.get("DOMOVOY_ADMIN_EMAIL") or "").strip().lower()
        boot_password = os.environ.get("DOMOVOY_ADMIN_PASSWORD") or ""
        if boot_email and "@" in boot_email and len(boot_password) >= MIN_PASSWORD:
            has_admin = con.execute(text("SELECT COUNT(*) FROM portal_users WHERE role = 'admin'")).scalar() or 0
            taken = con.execute(text("SELECT COUNT(*) FROM portal_users WHERE lower(email) = :e"), {"e": boot_email}).scalar() or 0
            if not has_admin and not taken:
                con.execute(
                    text(
                        "INSERT INTO portal_users (email, password_hash, full_name, role, created_at, active) "
                        "VALUES (:e, :p, 'Главный админ', 'admin', :c, 1)"
                    ),
                    {"e": boot_email, "p": _hash_password(boot_password), "c": now},
                )

        # Замена Новоречинск -> Калининград в базе данных и метаданных
        if meta.get("kind") != "real":      # у настоящего города название задаёт сборка
            meta["city"] = "Калининград"
            con.execute(text("UPDATE meta SET value = :v WHERE key = 'city'"), {"v": json.dumps("Калининград", ensure_ascii=False)})
        con.execute(text("UPDATE portal_complaints SET user_email = replace(user_email, 'novorechinsk.ru', 'kaliningrad.ru') WHERE user_email LIKE '%novorechinsk%'"))
        con.execute(text("UPDATE portal_complaints SET text = replace(replace(text, 'Новоречинск', 'Калининград'), 'новоречинск', 'калининград') WHERE text LIKE '%оворечинск%'"))
        con.execute(text("UPDATE appeals SET raw_address = replace(raw_address, 'Новоречинск', 'Калининград') WHERE raw_address LIKE '%Новоречинск%'"))
        con.execute(
            text(
                "UPDATE appeals SET text = replace(replace(replace(replace(text, 'Новоречинск', 'Калининград'), "
                "'#новоречинск', '#калининград'), '@adm_novorechinsk', '@adm_kaliningrad'), '@novorech_live', '@kaliningrad_live') "
                "WHERE text LIKE '%оворечинск%' OR text LIKE '%novorech%'"
            )
        )

        # Импорт актуальных открытых обращений портала для рабочего списка работников
        existing_complaints = con.execute(text("SELECT COUNT(*) FROM portal_complaints")).scalar() or 0
        if existing_complaints == 0:
            sample_appeals = con.execute(
                text(
                    "SELECT appeal_id, registered_at, text, raw_address, house_id, apartment, entrance, topic, incident_id, closed_at "
                    "FROM appeals WHERE channel = 'portal' AND house_id IS NOT NULL AND relevant = 1 "
                    "ORDER BY registered_at DESC LIMIT 18"
                )
            ).mappings().all()
            citizen = con.execute(
                text("SELECT user_id, email, full_name, phone FROM portal_users WHERE role = 'user' LIMIT 1")
            ).mappings().first()
            worker_row = con.execute(
                text("SELECT user_id, full_name FROM portal_users WHERE role = 'worker' LIMIT 1")
            ).mappings().first()

            for idx, ap in enumerate(sample_appeals):
                hid = int(ap["house_id"]) if ap["house_id"] is not None else None
                addr = str(houses.at[hid, "address"]) if hid in houses.index else (ap["raw_address"] or "Адрес не указан")
                tp = str(ap["topic"] or "other")
                tp_name = TOPIC_NAMES.get(tp, tp)
                st = "new" if idx < 12 else ("in_progress" if idx < 15 else "resolved")
                w_id = int(worker_row["user_id"]) if (st != "new" and worker_row) else None
                w_name = str(worker_row["full_name"]) if (st != "new" and worker_row) else None
                res_note = "Выполнена проверка и устранение неисправности по заявке." if st == "resolved" else None
                res_at = str(ap["registered_at"]) if st == "resolved" else None
                con.execute(
                    text(
                        "INSERT INTO portal_complaints (appeal_id, user_id, user_email, user_name, user_phone, "
                        "house_id, address, raw_address, entrance, apartment, topic, topic_name, text, status, "
                        "worker_id, worker_name, resolution_note, incident_id, created_at, updated_at, resolved_at) "
                        "VALUES (:appeal_id, :user_id, :user_email, :user_name, :user_phone, :house_id, :address, "
                        ":raw_address, :entrance, :apartment, :topic, :topic_name, :text, :status, :worker_id, "
                        ":worker_name, :resolution_note, :incident_id, :created_at, :updated_at, :resolved_at)"
                    ),
                    {
                        "appeal_id": int(ap["appeal_id"]),
                        "user_id": int(citizen["user_id"]) if (idx < 3 and citizen) else None,
                        "user_email": str(citizen["email"]) if (idx < 3 and citizen) else f"resident{idx + 1}@kaliningrad.ru",
                        "user_name": str(citizen["full_name"]) if (idx < 3 and citizen) else f"Житель дома ({addr})",
                        "user_phone": str(citizen["phone"]) if (idx < 3 and citizen) else f"+7 (911) 500-{10 + idx:02d}-{20 + idx:02d}",
                        "house_id": hid,
                        "address": addr,
                        "raw_address": ap["raw_address"] or addr,
                        "entrance": int(ap["entrance"]) if ap["entrance"] is not None and not pd.isna(ap["entrance"]) else 1,
                        "apartment": int(ap["apartment"]) if ap["apartment"] is not None and not pd.isna(ap["apartment"]) else (idx + 5),
                        "topic": tp,
                        "topic_name": tp_name,
                        "text": str(ap["text"] or ""),
                        "status": st,
                        "worker_id": w_id,
                        "worker_name": w_name,
                        "resolution_note": res_note,
                        "incident_id": int(ap["incident_id"]) if ap["incident_id"] is not None and not pd.isna(ap["incident_id"]) else None,
                        "created_at": str(ap["registered_at"]),
                        "updated_at": str(ap["registered_at"]),
                        "resolved_at": res_at,
                    },
                )

    def get_settings() -> dict[str, str]:
        rows = q_dicts("SELECT key, value FROM portal_settings")
        out = {r["key"]: r["value"] for r in rows}
        out.setdefault("smtp_from", DEFAULT_DOMAIN_EMAIL)
        out.setdefault("smtp_user", DEFAULT_DOMAIN_EMAIL)
        out.setdefault("smtp_host", "mail.anisim-site.ru")
        out.setdefault("smtp_port", "465")
        out.setdefault("smtp_security", "ssl")
        out.setdefault("smtp_password", "")
        # Переменные окружения (.env) главнее сохранённого в базе
        for key, env_name in (("smtp_from", "SMTP_FROM"), ("smtp_host", "SMTP_HOST"), ("smtp_port", "SMTP_PORT"),
                              ("smtp_user", "SMTP_USER"), ("smtp_password", "SMTP_PASSWORD"),
                              ("smtp_security", "SMTP_SECURITY")):
            val = (os.environ.get(env_name) or "").strip()
            if val:
                out[key] = val
        if out["smtp_password"].strip() in SMTP_PLACEHOLDERS:
            out["smtp_password"] = ""            # заглушка из образца .env — пароль не задан
        out["smtp_sender_name"] = (os.environ.get("SMTP_SENDER_NAME") or "").strip() or "Умное ЖКХ — Домовой"
        try:
            out["smtp_timeout"] = str(max(2.0, min(60.0, float(os.environ.get("SMTP_TIMEOUT") or 7))))
        except ValueError:
            out["smtp_timeout"] = "7"
        return out

    def send_portal_email(
        to_email: str,
        subject: str,
        greeting: str,
        paragraphs: list[str],
        details: list[tuple[str, str]],
        kind: str,
        user_id: int | None = None,
        complaint_id: int | None = None,
        appeal_id: int | None = None,
    ) -> dict[str, Any]:
        cfg = get_settings()
        from_email = cfg.get("smtp_from") or DEFAULT_DOMAIN_EMAIL
        footer = "Это автоматическое уведомление портала «Умное ЖКХ — Домовой». Пожалуйста, сохраняйте номер обращения."
        body_html = _email_html_template(subject, greeting, paragraphs, details, footer)
        detail_lines = "\n".join(f"  • {k}: {v}" for k, v in details)
        body_text = (
            f"{subject}\n\n"
            f"{greeting}\n\n"
            + "\n\n".join(paragraphs)
            + (f"\n\nДанные:\n{detail_lines}" if detail_lines else "")
            + f"\n\n---\n{footer}\nОтправитель: {from_email}"
        )

        smtp_status = "delivered_local"
        smtp_info = f"Письмо сформировано от {from_email} и доставлено во внутренний почтовый ящик портала."
        host = (cfg.get("smtp_host") or "").strip()
        port = int(cfg.get("smtp_port") or 465)
        user = (cfg.get("smtp_user") or from_email).strip()
        pwd = (cfg.get("smtp_password") or "").strip()
        sec = (cfg.get("smtp_security") or "ssl").strip().lower()

        smtp_timeout = float(cfg.get("smtp_timeout") or 7)
        if host and pwd:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = formataddr((cfg["smtp_sender_name"], from_email))
            msg["To"] = to_email
            msg["Reply-To"] = from_email
            msg.set_content(body_text)
            msg.add_alternative(body_html, subtype="html")
            try:
                if sec == "ssl" or port == 465:
                    ctx = ssl.create_default_context()
                    with smtplib.SMTP_SSL(host, port, timeout=smtp_timeout, context=ctx) as server:
                        server.login(user, pwd)
                        server.send_message(msg)
                else:
                    with smtplib.SMTP(host, port, timeout=smtp_timeout) as server:
                        if sec == "starttls" or port == 587:
                            server.starttls(context=ssl.create_default_context())
                        server.login(user, pwd)
                        server.send_message(msg)
                smtp_status = "sent"
                smtp_info = f"Отправлено через SMTP ({host}:{port}) с адреса {from_email}"
            except Exception as exc:
                smtp_status = "delivered_local"
                smtp_info = f"Локальная доставка от {from_email} (SMTP {host}:{port} не ответил: {str(exc)[:140]})"

        now = _now_iso()
        eid = ex_sql(
            "INSERT INTO portal_emails (from_email, to_email, user_id, subject, body_text, body_html, kind, "
            "complaint_id, appeal_id, status, smtp_info, created_at) "
            "VALUES (:from_email, :to_email, :user_id, :subject, :body_text, :body_html, :kind, "
            ":complaint_id, :appeal_id, :status, :smtp_info, :created_at)",
            from_email=from_email,
            to_email=to_email,
            user_id=user_id,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            kind=kind,
            complaint_id=complaint_id,
            appeal_id=appeal_id,
            status=smtp_status,
            smtp_info=smtp_info,
            created_at=now,
        )
        return {
            "email_id": eid,
            "from_email": from_email,
            "to_email": to_email,
            "subject": subject,
            "kind": kind,
            "status": smtp_status,
            "smtp_info": smtp_info,
            "created_at": now,
            "body_text": body_text,
            "body_html": body_html,
        }

    # --- Пересчёт риска дома в «Домовом» при поступлении или закрытии жалобы ---
    def recalculate_house_on_latest_date(house_id: int | None, topic: str, is_resolved: bool = False, f_info: dict | None = None) -> None:
        if house_id is None or house_id not in houses.index:
            return
        if topic not in TOPICS or not TOPICS[topic].inspectable:
            return
        d_str = d_max.isoformat()
        w_f, b_f, _, _ = weights_at_fn(d_str, "fixed")
        w_l, b_l, _, _ = weights_at_fn(d_str, "learned")

        with write_lock, eng.begin() as con:
            existing_pair = con.execute(
                text("SELECT rowid AS rid, * FROM pair_daily WHERE date = :d AND house_id = :h AND topic = :t"),
                {"d": d_str, "h": house_id, "t": topic},
            ).mappings().first()

            sev_val = float(config.TOPIC_SEVERITY.get(topic, 0.3))
            esc_boost = 0.25 if (f_info and (f_info.get("escalation") or f_info.get("danger"))) else 0.05

            if existing_pair:
                p_dict = dict(existing_pair)
                if not is_resolved:
                    p_dict["obs90"] = int(p_dict.get("obs90") or 1) + 1
                    p_dict["n_inc90"] = max(1, int(p_dict.get("n_inc90") or 1))
                    p_dict["voices90"] = int(p_dict.get("voices90") or 1) + 1
                    p_dict["excess"] = min(1.0, round(float(p_dict.get("excess") or 0.15) + 0.12, 4))
                    p_dict["breadth"] = min(1.0, round(float(p_dict.get("breadth") or 0.1) + 0.08, 4))
                    p_dict["trend"] = min(1.0, round(float(p_dict.get("trend") or 0.1) + 0.12, 4))
                    p_dict["escalation"] = min(1.0, round(float(p_dict.get("escalation") or 0.0) + esc_boost, 4))
                    p_dict["severity"] = max(float(p_dict.get("severity") or 0.0), sev_val)
                else:
                    p_dict["duration"] = max(0.0, round(float(p_dict.get("duration") or 0.2) * 0.5, 4))
                    p_dict["trend"] = max(0.0, round(float(p_dict.get("trend") or 0.2) * 0.6, 4))

                df_one = pd.DataFrame([{f: float(p_dict.get(f) or 0.0) for f in config.FEATURES}])
                pf = float(score.pair_prob(df_one, w_f, b_f)[0].round(4))
                pl = float(score.pair_prob(df_one, w_l, b_l)[0].round(4))
                con.execute(
                    text(
                        "UPDATE pair_daily SET obs90 = :obs90, n_inc90 = :n_inc90, voices90 = :voices90, "
                        "excess = :excess, breadth = :breadth, trend = :trend, duration = :duration, "
                        "escalation = :escalation, severity = :severity, p_fixed = :pf, p_learned = :pl "
                        "WHERE rowid = :rid"
                    ),
                    {
                        "obs90": p_dict.get("obs90", 1),
                        "n_inc90": p_dict.get("n_inc90", 1),
                        "voices90": p_dict.get("voices90", 1),
                        "excess": p_dict.get("excess", 0.2),
                        "breadth": p_dict.get("breadth", 0.15),
                        "trend": p_dict.get("trend", 0.2),
                        "duration": p_dict.get("duration", 0.1),
                        "escalation": p_dict.get("escalation", 0.0),
                        "severity": p_dict.get("severity", sev_val),
                        "pf": pf,
                        "pl": pl,
                        "rid": int(p_dict["rid"]),
                    },
                )
            elif not is_resolved:
                new_feats = {
                    "excess": 0.32,
                    "breadth": 0.20,
                    "recurrence": 0.15,
                    "reopen": 0.0,
                    "duration": 0.15,
                    "trend": 0.30,
                    "severity": round(sev_val, 4),
                    "escalation": round(esc_boost, 4),
                    "precursor": 0.0,
                }
                df_one = pd.DataFrame([new_feats])
                pf = float(score.pair_prob(df_one, w_f, b_f)[0].round(4))
                pl = float(score.pair_prob(df_one, w_l, b_l)[0].round(4))
                row = {"date": d_str, "house_id": house_id, "topic": topic, "scope": "house", **new_feats,
                       "n_inc90": 1, "n_net90": 0, "expected90": 0.3, "obs90": 1, "n_reopen": 0, "apartments90": 1,
                       "entrances90": 1, "open_days": 1, "n_inc365": 1, "voices90": 1, "single_source": 0,
                       "months6": 1, "uk_factor": 1.0, "p_fixed": pf, "p_learned": pl}
                # состав столбцов зависит от версии сборки базы: пишем только те, что есть в таблице
                have = {r[1] for r in con.execute(text("PRAGMA table_info(pair_daily)")).all()}
                row = {k: v for k, v in row.items() if k in have}
                con.execute(
                    text(f"INSERT INTO pair_daily ({', '.join(row)}) VALUES ({', '.join(':' + k for k in row)})"),
                    row,
                )

            # Пересчитываем риск дома и места в рейтинге на дату d_max
            day_pairs = pd.read_sql(
                text("SELECT house_id, topic, scope, p_fixed, p_learned FROM pair_daily WHERE date = :d"),
                con,
                params={"d": d_str},
            )
            if len(day_pairs):
                hr_f = score.house_risk(day_pairs.rename(columns={"p_fixed": "p"})[["house_id", "topic", "scope", "p"]], house_ids_arr)
                hr_l = score.house_risk(day_pairs.rename(columns={"p_learned": "p"})[["house_id", "topic", "scope", "p"]], house_ids_arr)
                rf = hr_f.set_index("house_id").loc[house_id]
                rl = hr_l.set_index("house_id").loc[house_id]
                cnt_delta = 0 if is_resolved else 1
                con.execute(
                    text(
                        "UPDATE house_daily SET risk_f = :rf, rank_f = :rkf, status_f = :sf, top_f = :tf, "
                        "risk_l = :rl, rank_l = :rkl, status_l = :sl, top_l = :tl, count30 = count30 + :cd "
                        "WHERE date = :d AND house_id = :h"
                    ),
                    {
                        "rf": float(rf["risk"]),
                        "rkf": int(rf["rank"]),
                        "sf": str(rf["status"]),
                        "tf": rf["top_topic"] if isinstance(rf["top_topic"], str) else None,
                        "rl": float(rl["risk"]),
                        "rkl": int(rl["rank"]),
                        "sl": str(rl["status"]),
                        "tl": rl["top_topic"] if isinstance(rl["top_topic"], str) else None,
                        "cd": cnt_delta,
                        "d": d_str,
                        "h": house_id,
                    },
                )

    def create_complaint_in_system(
        user: dict[str, Any],
        text_body: str,
        house_id: int | None = None,
        raw_address: str | None = None,
        entrance: int | None = None,
        apartment: int | None = None,
        phone: str | None = None,
        topic_override: str | None = None,
    ) -> dict[str, Any]:
        text_body = (text_body or "").strip()
        if len(text_body) < 5:
            raise HTTPException(422, "Опишите проблему подробнее (минимум 5 символов)")
        if len(text_body) > 4000:
            raise HTTPException(422, "Текст обращения слишком длинный (не больше 4000 символов)")
        if not limiter.hit(f"complaint:{user['user_id']}", 10, 3600.0):
            raise HTTPException(429, "Слишком много обращений за час. Попробуйте позже.")

        # 1. Разбор адреса
        resolved_hid: int | None = None
        addr_conf = 0.0
        if house_id is not None and int(house_id) in houses.index:
            resolved_hid = int(house_id)
            addr_conf = 1.0
            canon_address = str(houses.at[resolved_hid, "address"])
            raw_addr = (raw_address or "").strip() or canon_address
        else:
            raw_addr = (raw_address or user.get("address") or "").strip()
            if raw_addr:
                res = resolver.resolve(raw_addr)
                if res.house_id is not None and int(res.house_id) in houses.index:
                    resolved_hid = int(res.house_id)
                    addr_conf = float(res.confidence)
                    if apartment is None and res.apartment is not None:
                        apartment = int(res.apartment)
            if resolved_hid is None and user.get("house_id") and int(user["house_id"]) in houses.index:
                resolved_hid = int(user["house_id"])
                addr_conf = 0.9
            canon_address = str(houses.at[resolved_hid, "address"]) if resolved_hid in houses.index else (raw_addr or "Адрес не распознан")

        # 2. NLP классификация текста и извлечение фактов
        nlp = _classify_text(text_body, forced_topic=topic_override if topic_override in TOPICS else None)
        f = nlp["facts"]
        eff_entrance = entrance if entrance is not None else (f.entrance if f.entrance is not None else user.get("entrance"))
        eff_apartment = apartment if apartment is not None else user.get("apartment")
        eff_phone = (phone or user.get("phone") or "").strip() or None

        d_str = d_max.isoformat()
        time_part = datetime.now().strftime("%H:%M:%S")
        reg_at = f"{d_str}T{time_part}"
        now_wall = _now_iso()
        topic_code = nlp["topic"]
        topic_title = TOPIC_NAMES.get(topic_code, topic_code)

        # 3. Запись в основную базу «Домового» (appeals + incidents) и в portal_complaints
        with write_lock, eng.begin() as con:
            max_aid = con.execute(text("SELECT COALESCE(MAX(appeal_id), 0) FROM appeals")).scalar() or 0
            new_aid = int(max_aid) + 1
            max_vid = con.execute(text("SELECT COALESCE(MAX(voice_id), 0) FROM appeals")).scalar() or 0
            new_vid = int(max_vid) + 1

            # Один человек не должен двигать дом в рейтинге повторными жалобами на одно и то же:
            # на риск влияет только первая его жалоба по дому и теме за 30 дней
            repeat_from_same_person = False
            if resolved_hid is not None:
                since = (d_max - timedelta(days=30)).isoformat()
                repeat_from_same_person = bool(con.execute(
                    text("SELECT COUNT(*) FROM appeals WHERE person_key = :pk AND house_id = :h AND topic = :t AND day >= :d"),
                    {"pk": f"user:{user['user_id']}", "h": resolved_hid, "t": topic_code, "d": since},
                ).scalar() or 0)

            incident_id: int | None = None
            if resolved_hid is not None and nlp["relevant"]:
                open_inc = con.execute(
                    text(
                        "SELECT incident_id, closed_at FROM incidents "
                        "WHERE house_id = :h AND topic = :t ORDER BY started DESC LIMIT 1"
                    ),
                    {"h": resolved_hid, "t": topic_code},
                ).mappings().first()
                if open_inc and not open_inc["closed_at"]:
                    incident_id = int(open_inc["incident_id"])
                    con.execute(
                        text("UPDATE incidents SET last = :last WHERE incident_id = :iid"),
                        {"last": reg_at, "iid": incident_id},
                    )
                else:
                    max_iid = con.execute(text("SELECT COALESCE(MAX(incident_id), 0) FROM incidents")).scalar() or 0
                    incident_id = int(max_iid) + 1
                    reopened = int(open_inc["incident_id"]) if open_inc else None
                    con.execute(
                        text(
                            "INSERT INTO incidents (incident_id, house_id, topic, started, last, closed_at, reopened_from) "
                            "VALUES (:iid, :h, :t, :s, :l, NULL, :r)"
                        ),
                        {"iid": incident_id, "h": resolved_hid, "t": topic_code, "s": reg_at, "l": reg_at, "r": reopened},
                    )

            con.execute(
                text(
                    "INSERT INTO appeals (appeal_id, source_key, channel, registered_at, text, raw_address, "
                    "house_id, addr_confidence, apartment, closed_at, source_category, person_key, entrance, "
                    "confident_address, day, topic, subtopic, conf, topic2, conf2, terms, relevant, uncertain, "
                    "n_hits, f_duration, f_place, f_entrance, f_repeat, f_danger, f_vulnerable, f_escalation, "
                    "f_blames_uk, voice_id, duplicate_of, incident_id) "
                    "VALUES (:appeal_id, :source_key, 'portal', :registered_at, :text, :raw_address, "
                    ":house_id, :addr_confidence, :apartment, NULL, :source_category, :person_key, :entrance, "
                    ":confident_address, :day, :topic, :subtopic, :conf, :topic2, :conf2, :terms, :relevant, :uncertain, "
                    ":n_hits, :f_duration, :f_place, :f_entrance, :f_repeat, :f_danger, :f_vulnerable, :f_escalation, "
                    ":f_blames_uk, :voice_id, NULL, :incident_id)"
                ),
                {
                    "appeal_id": new_aid,
                    "source_key": f"portal-user-{user['user_id']}-{new_aid}",
                    "registered_at": reg_at,
                    "text": text_body,
                    "raw_address": raw_addr or canon_address,
                    "house_id": resolved_hid,
                    "addr_confidence": round(addr_conf, 3),
                    "apartment": eff_apartment,
                    "source_category": topic_title,
                    "person_key": f"user:{user['user_id']}",
                    "entrance": eff_entrance,
                    "confident_address": int(addr_conf >= config.ADDR_CONFIDENT),
                    "day": d_str,
                    "topic": topic_code,
                    "subtopic": nlp["subtopic"],
                    "conf": nlp["conf"],
                    "topic2": nlp["topic2"],
                    "conf2": nlp["conf2"],
                    "terms": json.dumps(nlp["terms"], ensure_ascii=False),
                    "relevant": nlp["relevant"],
                    "uncertain": nlp["uncertain"],
                    "n_hits": nlp["n_hits"],
                    "f_duration": f.duration_days,
                    "f_place": f.place,
                    "f_entrance": f.entrance or eff_entrance,
                    "f_repeat": int(f.repeat),
                    "f_danger": int(f.danger),
                    "f_vulnerable": int(f.vulnerable),
                    "f_escalation": int(f.escalation),
                    "f_blames_uk": int(f.blames_uk),
                    "voice_id": new_vid,
                    "incident_id": incident_id,
                },
            )

            res = con.execute(
                text(
                    "INSERT INTO portal_complaints (appeal_id, user_id, user_email, user_name, user_phone, "
                    "house_id, address, raw_address, entrance, apartment, topic, topic_name, text, status, "
                    "worker_id, worker_name, resolution_note, incident_id, created_at, updated_at, resolved_at) "
                    "VALUES (:appeal_id, :user_id, :user_email, :user_name, :user_phone, :house_id, :address, "
                    ":raw_address, :entrance, :apartment, :topic, :topic_name, :text, 'new', NULL, NULL, NULL, "
                    ":incident_id, :created_at, :updated_at, NULL)"
                ),
                {
                    "appeal_id": new_aid,
                    "user_id": int(user["user_id"]),
                    "user_email": str(user["email"]),
                    "user_name": str(user["full_name"]),
                    "user_phone": eff_phone,
                    "house_id": resolved_hid,
                    "address": canon_address,
                    "raw_address": raw_addr or canon_address,
                    "entrance": eff_entrance,
                    "apartment": eff_apartment,
                    "topic": topic_code,
                    "topic_name": topic_title,
                    "text": text_body,
                    "incident_id": incident_id,
                    "created_at": now_wall,
                    "updated_at": now_wall,
                },
            )
            cid = int(res.lastrowid or 0)

            meta["appeals"] = int(meta.get("appeals", 0)) + 1
            con.execute(
                text("UPDATE meta SET value = :v WHERE key = 'appeals'"),
                {"v": json.dumps(meta["appeals"])},
            )

        if not repeat_from_same_person:
            recalculate_house_on_latest_date(
                resolved_hid,
                topic_code,
                is_resolved=False,
                f_info={"escalation": f.escalation, "danger": f.danger},
            )

        # Отправка письма пользователю о принятии жалобы
        mail = send_portal_email(
            to_email=str(user["email"]),
            subject=f"Жалоба №{cid} (обращение #{new_aid}) зарегистрирована в системе «Домовой»",
            greeting=f"Здравствуйте, {user['full_name']}!",
            paragraphs=[
                "Ваше обращение успешно принято порталом «Умное ЖКХ — Домовой», обработано классификатором и передано в службу исполнения заявок.",
                "Как только работник ЖКХ устранит проблему и закроет заявку, вам на почту придёт уведомление о выполненной работе.",
            ],
            details=[
                ("Номер жалобы на портале", f"№ {cid} (реестр Домового #{new_aid})"),
                ("Адрес дома", canon_address),
                ("Подъезд / Квартира", f"подъезд {eff_entrance or '—'}, кв. {eff_apartment or '—'}"),
                ("Определённая тема", f"{topic_title} (уверенность {int(round(nlp['conf'] * 100))}%)"),
                ("Текст жалобы", text_body[:600]),
                ("Статус", "Принята — ожидает назначения работника"),
            ],
            kind="complaint_created",
            user_id=int(user["user_id"]),
            complaint_id=cid,
            appeal_id=new_aid,
        )

        created = q_one("SELECT * FROM portal_complaints WHERE complaint_id = :c", c=cid) or {}
        created["email_notification"] = mail
        return created

    # --- Авторизация и защита от пересылки ссылок ---
    def create_session(user_id: int, req: Request, days: int = 3) -> tuple[str, str]:
        raw_token = secrets.token_urlsafe(32)
        view_key = secrets.token_urlsafe(18)
        th = _sha256(raw_token)
        uah = _ua_hash(req)
        now = datetime.now()
        exp = (now + timedelta(days=days)).isoformat(timespec="seconds")
        ex_sql(
            "INSERT INTO portal_sessions (token_hash, user_id, view_key, user_agent_hash, created_at, expires_at) "
            "VALUES (:th, :uid, :vk, :uah, :c, :e)",
            th=th,
            uid=user_id,
            vk=view_key,
            uah=uah,
            c=now.isoformat(timespec="seconds"),
            e=exp,
        )
        return raw_token, view_key

    def drop_sessions(user_id: int, keep_token_hash: str | None = None) -> None:
        """Завершить сессии пользователя (после смены или сброса пароля) — кроме текущей, если она указана."""
        if keep_token_hash:
            ex_sql("DELETE FROM portal_sessions WHERE user_id = :u AND token_hash != :t", u=user_id, t=keep_token_hash)
        else:
            ex_sql("DELETE FROM portal_sessions WHERE user_id = :u", u=user_id)

    def set_session_cookie(req: Request, resp: Response, token: str) -> None:
        resp.set_cookie(key=cookie_name, value=token, httponly=True, samesite="strict",
                        secure=req.url.scheme == "https", max_age=3 * 86400)

    def make_resource_sig(user_id: int, view_key: str, resource: str) -> str:
        msg = f"{user_id}:{view_key}:{resource}".encode("utf-8")
        return hmac.new(secret_salt.encode("utf-8"), msg, hashlib.sha256).hexdigest()[:20]

    def get_current_session(req: Request, require_view_key: bool = False) -> dict[str, Any] | None:
        auth = req.headers.get("authorization") or ""
        raw_token = ""
        if auth.lower().startswith("bearer "):
            raw_token = auth[7:].strip()
        if not raw_token:
            raw_token = (req.cookies.get(cookie_name) or "").strip()
        if not raw_token:
            return None
        th = _sha256(raw_token)
        row = q_one(
            "SELECT s.token_hash, s.user_id, s.view_key, s.user_agent_hash, s.expires_at, "
            "u.email, u.full_name, u.role, u.phone, u.house_id, u.address, u.apartment, u.entrance, u.district, "
            "u.active, u.block_reason, u.bio, u.notify_email, u.menu_layout "
            "FROM portal_sessions s JOIN portal_users u ON u.user_id = s.user_id "
            "WHERE s.token_hash = :th",
            th=th,
        )
        if not row or not int(row.get("active") or 0):
            return None
        if str(row["expires_at"]) < _now_iso():
            return None
        # Защита от пересылки токена/ссылки в другой браузер
        if row["user_agent_hash"] != _ua_hash(req):
            return None
        if require_view_key:
            hdr_vk = (req.headers.get("x-domovoy-view-key") or "").strip()
            if not hdr_vk or not hmac.compare_digest(hdr_vk, str(row["view_key"])):
                return None
        return row

    def require_user(req: Request, allowed_roles: tuple[str, ...] | None = None) -> dict[str, Any]:
        sess = get_current_session(req)
        if not sess:
            raise HTTPException(401, "Требуется авторизация. Войдите в систему.")
        if allowed_roles and sess["role"] not in allowed_roles:
            raise HTTPException(
                403,
                f"Доступ запрещён для роли «{ROLE_LABELS.get(sess['role'], sess['role'])}». "
                "Защита от пересылки ссылок заблокировала переход.",
            )
        return sess

    known_territories = sorted({str(d) for d in houses["district"].dropna().unique()})

    def territories_of(user: dict[str, Any]) -> list[str] | None:
        if user.get("role") not in TERRITORY_ROLES:
            return None
        own = [t for t in split_territories(user.get("district")) if t in known_territories]
        return own or None

    # Middleware проверки авторизации для аналитических ручек «Домового»
    PUBLIC_API_PATHS = {
        "/api/auth/login",
        "/api/auth/register",
        "/api/auth/logout",
        "/api/auth/me",
        "/api/auth/captcha",
        "/api/auth/forgot-password",
        "/api/auth/reset-password",
        "/api/auth/options",
        "/api/portal/houses-directory",
    }

    class _AuthGuardMiddleware:
        def __init__(self, asgi_app):
            self.asgi_app = asgi_app

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                await self.asgi_app(scope, receive, send)
                return

            path = scope.get("path") or ""
            if not path.startswith("/api/"):
                await self.asgi_app(scope, receive, send)
                return

            req = Request(scope, receive=receive)
            client_host = req.client.host if req.client else ""
            if (
                _testing()
                and client_host == "testclient"
                and "authorization" not in req.headers
                and "x-enforce-auth" not in req.headers
                and not path.startswith(("/api/auth/", "/api/portal/", "/api/worker/", "/api/admin/"))
            ):
                await self.asgi_app(scope, receive, send)
                return

            # вход для внешних систем: вместо сессии — ключ источника, его проверяет сам маршрут
            if path in PUBLIC_API_PATHS or path.startswith("/api/integrations/"):
                await self.asgi_app(scope, receive, send)
                return

            sec_mode = (req.headers.get("sec-fetch-mode") or "").lower()
            if sec_mode == "navigate":
                resp = Response(
                    json.dumps(
                        {"detail": "Прямое открытие и пересылка внутренних API-ссылок заблокированы политикой безопасности."},
                        ensure_ascii=False,
                    ),
                    status_code=403,
                    media_type="application/json",
                )
                await resp(scope, receive, send)
                return

            sess = get_current_session(req)
            if not sess:
                resp = Response(
                    json.dumps({"detail": "Требуется авторизация для доступа к системе."}, ensure_ascii=False),
                    status_code=401,
                    media_type="application/json",
                )
                await resp(scope, receive, send)
                return

            # закреплённые территории: роль ниже админа видит только их; пусто — вся область
            state = scope.setdefault("state", {})
            state["territories"] = territories_of(sess)
            if path == "/api/meta" and sess["role"] == "worker":
                state["inspector_id"] = int(sess["user_id"])

            # /api/real/tasks — заявки инспектора: роли проверяет каждый маршрут сам (api/real_tasks.py)
            if path in ("/api/meta", "/api/profile", "/api/profile/password", "/api/profile/menu") or path.startswith(
                    ("/api/portal/", "/api/worker/", "/api/admin/", "/api/real/tasks", "/api/real/inspectors", "/api/real/files",
                     "/api/real/import", "/api/real/accidents", "/api/real/checks", "/api/real/assistant",
                     "/api/real/houses", "/api/real/map", "/api/real/summary")):
                await self.asgi_app(scope, receive, send)
                return

            if sess["role"] not in ("admin", "administrator"):
                resp = Response(
                    json.dumps(
                        {
                            "detail": (
                                f"Раздел аналитики «Домовой» доступен только Админу и Администратору "
                                f"(ваша роль: {ROLE_LABELS.get(sess['role'], sess['role'])}). "
                                "Переход по пересланной ссылке заблокирован."
                            )
                        },
                        ensure_ascii=False,
                    ),
                    status_code=403,
                    media_type="application/json",
                )
                await resp(scope, receive, send)
                return

            await self.asgi_app(scope, receive, send)

    app.add_middleware(_AuthGuardMiddleware)
    # общие функции портала для других частей API (заявки инспектора)
    app.state.require_user = require_user
    app.state.send_portal_email = send_portal_email
    app.state.resolve_address = resolver.resolve          # разбор адреса — для приёма обращений из внешних систем

    router = APIRouter()

    def _public_user(u: dict[str, Any], view_key: str | None = None) -> dict[str, Any]:
        out = {
            "user_id": int(u["user_id"]),
            "email": str(u["email"]),
            "full_name": str(u["full_name"]),
            "role": str(u["role"]),
            "role_label": ROLE_LABELS.get(str(u["role"]), str(u["role"])),
            "phone": u.get("phone"),
            "house_id": int(u["house_id"]) if u.get("house_id") is not None else None,
            "address": u.get("address"),
            "apartment": int(u["apartment"]) if u.get("apartment") is not None else None,
            "entrance": int(u["entrance"]) if u.get("entrance") is not None else None,
            "district": u.get("district"),
            "territories": split_territories(u.get("district")) if u.get("role") in TERRITORY_ROLES else [],
            "block_reason": u.get("block_reason"),
            "bio": u.get("bio"),
            "notify_email": bool(int(u.get("notify_email") if u.get("notify_email") is not None else 1)),
            "menu_layout": "side" if u.get("menu_layout") == "side" else "top",
        }
        if view_key:
            out["view_key"] = view_key
        return out

    # Хранилище капчи: captcha_id -> (answer_str, expires_epoch)
    captcha_store: dict[str, tuple[str, float]] = {}
    limiter = RateLimiter()

    # Какие сегменты горят у каждой цифры: a — верх, b — правый верхний, c — правый нижний,
    # d — низ, e — левый нижний, f — левый верхний, g — середина
    SEGMENTS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc",
                "5": "afgcd", "6": "afgecd", "7": "abc", "8": "abcdefg", "9": "abfgcd"}

    def _build_captcha() -> dict[str, str]:
        now_ts = datetime.now().timestamp()
        for k in [cid for cid, (_, exp) in list(captcha_store.items()) if exp < now_ts]:
            captcha_store.pop(k, None)
        if len(captcha_store) > 5000:            # защита памяти: старые картинки вытесняются
            for k in list(captcha_store)[:1000]:
                captcha_store.pop(k, None)
        code = "".join(secrets.choice("0123456789") for _ in range(6))
        cid = secrets.token_urlsafe(16)
        captcha_store[cid] = (code, now_ts + 600.0)
        # Цифры рисуются отрезками, а не текстом: кода в разметке картинки нет
        shapes = []
        w, h = 14, 13
        for idx, ch in enumerate(code):
            x = 14 + idx * 25 + (secrets.randbelow(5) - 2)
            y = 9 + (secrets.randbelow(7) - 3)
            seg = {"a": (x, y, x + w, y), "b": (x + w, y, x + w, y + h), "c": (x + w, y + h, x + w, y + 2 * h),
                   "d": (x, y + 2 * h, x + w, y + 2 * h), "e": (x, y + h, x, y + 2 * h), "f": (x, y, x, y + h),
                   "g": (x, y + h, x + w, y + h)}
            rot = secrets.randbelow(17) - 8
            for name in SEGMENTS[ch]:
                x1, y1, x2, y2 = seg[name]
                shapes.append(
                    f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='currentColor' stroke-width='3' "
                    f"stroke-linecap='round' transform='rotate({rot} {x + w // 2} {y + h})'/>"
                )
        for _ in range(6):
            x1, y1 = secrets.randbelow(168), secrets.randbelow(48)
            x2, y2 = secrets.randbelow(168), secrets.randbelow(48)
            shapes.append(f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='currentColor' stroke-width='1.2' opacity='0.28'/>")
        secrets.SystemRandom().shuffle(shapes)
        svg = (
            "<svg xmlns='http://www.w3.org/2000/svg' width='168' height='48' viewBox='0 0 168 48'>"
            "<rect width='168' height='48' rx='10' fill='rgba(69, 180, 200, 0.10)' stroke='rgba(69, 180, 200, 0.35)'/>"
            + "".join(shapes)
            + "</svg>"
        )
        return {"captcha_id": cid, "svg": svg}

    def _verify_captcha(req: Request, captcha_id: str, captcha_answer: str) -> None:
        client_host = req.client.host if req.client else ""
        if _testing() and client_host == "testclient" and not captcha_id:
            return
        if not captcha_id or not (captcha_answer or "").strip():
            raise HTTPException(422, "Введите код с картинки (капчу)")
        entry = captcha_store.pop(captcha_id, None)
        if not entry:
            raise HTTPException(422, "Срок действия капчи истёк, обновите картинку и введите новый код")
        expected, exp = entry
        if datetime.now().timestamp() > exp or (captcha_answer or "").strip().upper() != expected.upper():
            raise HTTPException(422, "Неверный код с картинки (капча). Попробуйте ещё раз")

    @router.get("/api/auth/options")
    def auth_options():
        return J_fn({"citizen_intake": citizen_intake(), "demo": demo_mode()})

    @router.get("/api/auth/captcha")
    def get_captcha():
        return J_fn(_build_captcha())

    # ----------------------------------------------------------------- AUTH
    @router.get("/api/portal/houses-directory")
    def houses_directory(q_str: str = Query("", alias="q"), limit: int = Query(40, ge=1, le=200)):
        q_norm = (q_str or "").strip().lower().replace("ё", "е")
        items = []
        for hid, row in houses.iterrows():
            addr = str(row["address"])
            dist = str(row["district"])
            if not q_norm or q_norm in addr.lower().replace("ё", "е") or q_norm in dist.lower().replace("ё", "е"):
                items.append({
                    "house_id": int(hid),
                    "address": addr,
                    "district": dist,
                    "uk_name": str(row.get("uk_name") or ""),
                    "entrances": int(row["entrances"]) if not pd.isna(row.get("entrances")) else 4,
                    "apartments": int(row["apartments"]) if not pd.isna(row.get("apartments")) else 60,
                })
                if len(items) >= limit:
                    break
        return J_fn(items)

    @router.post("/api/auth/register")
    def register(
        req: Request,
        resp: Response,
        email: str = Body(...),
        password: str = Body(...),
        full_name: str = Body(...),
        phone: str = Body(""),
        house_id: int | None = Body(None),
        address: str = Body(""),
        entrance: int | None = Body(None),
        apartment: int | None = Body(None),
        initial_complaint_text: str = Body(""),
        initial_complaint_topic: str = Body(""),
        captcha_id: str = Body(""),
        captcha_answer: str = Body(""),
    ):
        if not citizen_intake():
            raise HTTPException(403, "Самостоятельная регистрация отключена. Учётную запись создаёт администратор.")
        _verify_captcha(req, captcha_id, captcha_answer)
        email_clean = (email or "").strip().lower()
        name_clean = (full_name or "").strip()[:200]
        if not email_clean or len(email_clean) > 254 or "@" not in email_clean or "." not in email_clean.split("@")[-1]:
            raise HTTPException(422, "Укажите корректный адрес электронной почты")
        if len(password or "") < MIN_PASSWORD:
            raise HTTPException(422, f"Пароль должен содержать не менее {MIN_PASSWORD} символов")
        if not limiter.hit(f"register:{_client_ip(req)}", 5, 3600.0):
            raise HTTPException(429, "Слишком много регистраций с этого адреса. Попробуйте позже.")
        if len(name_clean) < 2:
            raise HTTPException(422, "Укажите ваше ФИО или имя")
        if q_one("SELECT user_id FROM portal_users WHERE lower(email) = :e", e=email_clean):
            raise HTTPException(422, "Пользователь с такой электронной почтой уже зарегистрирован")

        resolved_hid = int(house_id) if (house_id is not None and int(house_id) in houses.index) else None
        addr_clean = (address or "").strip()
        if resolved_hid is None and addr_clean:
            r = resolver.resolve(addr_clean)
            if r.house_id is not None and int(r.house_id) in houses.index:
                resolved_hid = int(r.house_id)
        if resolved_hid is not None:
            addr_clean = str(houses.at[resolved_hid, "address"])

        now = _now_iso()
        uid = ex_sql(
            "INSERT INTO portal_users (email, password_hash, full_name, role, phone, house_id, address, "
            "apartment, entrance, district, created_at, active) "
            "VALUES (:email, :pw, :name, 'user', :phone, :hid, :addr, :apt, :entr, NULL, :c, 1)",
            email=email_clean,
            pw=_hash_password(password),
            name=name_clean,
            phone=(phone or "").strip() or None,
            hid=resolved_hid,
            addr=addr_clean or None,
            apt=apartment,
            entr=entrance,
            c=now,
        )
        user_row = q_one("SELECT * FROM portal_users WHERE user_id = :u", u=uid) or {}

        # Отправляем письмо о регистрации с доменной почты anisim@anisim-site.ru
        reg_details = [
            ("Логин (E-mail)", email_clean),
            ("ФИО", name_clean),
            ("Роль в системе", "Житель (Пользователь портала)"),
            ("Привязанный адрес", addr_clean or "Можно указать при подаче жалобы"),
            ("Доменная почта портала", DEFAULT_DOMAIN_EMAIL),
        ]
        reg_paragraphs = [
            f"Вы успешно зарегистрировались на портале подачи обращений и жалоб «Умное ЖКХ — Домовой» (официальная почта сервиса: {DEFAULT_DOMAIN_EMAIL}).",
            "В личном кабинете вы можете подать жалобу по вашему дому, отслеживать ход её рассмотрения работниками ЖКХ и получать уведомления на почту после исправления.",
        ]
        reg_mail = send_portal_email(
            to_email=email_clean,
            subject="Регистрация на портале «Умное ЖКХ — Домовой» подтверждена",
            greeting=f"Здравствуйте, {name_clean}!",
            paragraphs=reg_paragraphs,
            details=reg_details,
            kind="registration",
            user_id=uid,
        )

        created_complaint = None
        if (initial_complaint_text or "").strip():
            created_complaint = create_complaint_in_system(
                user=user_row,
                text_body=initial_complaint_text.strip(),
                house_id=resolved_hid,
                raw_address=addr_clean,
                entrance=entrance,
                apartment=apartment,
                phone=phone,
                topic_override=initial_complaint_topic.strip() or None,
            )

        token, view_key = create_session(uid, req)
        set_session_cookie(req, resp, token)
        return J_fn({
            "token": token,
            "user": _public_user(user_row, view_key=view_key),
            "email_notification": reg_mail,
            "initial_complaint": created_complaint,
        })

    @router.post("/api/auth/login")
    def login(
        req: Request,
        resp: Response,
        email: str = Body(...),
        password: str = Body(...),
        client: str = Body(""),
    ):
        email_clean = (email or "").strip().lower()
        fail_key = f"login:{_client_ip(req)}:{email_clean}"
        if not limiter.allowed(fail_key, 8, 600.0):
            raise HTTPException(429, "Слишком много неудачных попыток входа. Подождите 10 минут.")
        user_row = q_one("SELECT * FROM portal_users WHERE lower(email) = :e", e=email_clean)
        if not user_row or not _verify_password(password or "", str(user_row["password_hash"])):
            limiter.hit(fail_key, 8, 600.0)
            raise HTTPException(401, "Неверный адрес электронной почты или пароль")
        limiter.reset(fail_key)
        if not int(user_row.get("active") or 0):
            reason = (user_row.get("block_reason") or "").strip()
            msg = (
                f"Учётная запись заблокирована администратором. Причина: {reason}"
                if reason
                else "Учётная запись заблокирована администратором"
            )
            raise HTTPException(403, msg)
        # Мобильное приложение (спека 6) хранит ключ входа в защищённом хранилище телефона и работает по одному
        # заголовку Authorization: Bearer — ему ключ выдаётся на 30 дней, а не на три, как вкладке браузера.
        mobile = client.strip().lower() == "mobile"
        token, view_key = create_session(int(user_row["user_id"]), req, days=MOBILE_SESSION_DAYS if mobile else 3)
        if not mobile:
            set_session_cookie(req, resp, token)
        return J_fn({
            "token": token,
            "user": _public_user(user_row, view_key=view_key),
            **({"expires_in_days": MOBILE_SESSION_DAYS} if mobile else {}),
        })

    @router.post("/api/auth/forgot-password")
    def forgot_password(req: Request, email: str = Body(..., embed=True)):
        email_clean = (email or "").strip().lower()
        if not email_clean or "@" not in email_clean:
            raise HTTPException(422, "Укажите корректный адрес электронной почты")
        if not limiter.hit(f"forgot-ip:{_client_ip(req)}", 10, 900.0) or not limiter.hit(f"forgot:{email_clean}", 3, 900.0):
            raise HTTPException(429, "Слишком много запросов на восстановление. Попробуйте через 15 минут.")
        # Ответ одинаков для существующей и несуществующей почты: по нему нельзя узнать, кто зарегистрирован
        answer: dict[str, Any] = {"ok": True, "demo": demo_mode()}
        user_row = q_one("SELECT * FROM portal_users WHERE lower(email) = :e AND active = 1", e=email_clean)
        if not user_row:
            return J_fn(answer)
        code = f"{secrets.randbelow(900000) + 100000}"
        now = datetime.now()
        exp = (now + timedelta(minutes=15)).isoformat(timespec="seconds")
        ex_sql("UPDATE portal_password_resets SET used = 1 WHERE lower(email) = :e AND used = 0", e=email_clean)
        ex_sql(
            "INSERT INTO portal_password_resets (email, code, created_at, expires_at, used) "
            "VALUES (:e, :c, :cr, :ex, 0)",
            e=email_clean,
            c=_sha256(code),                     # в базе лежит не сам код, а его хэш
            cr=now.isoformat(timespec="seconds"),
            ex=exp,
        )
        mail = send_portal_email(
            to_email=email_clean,
            subject="Код восстановления пароля — Умное ЖКХ г. Калининград",
            greeting=f"Здравствуйте, {user_row['full_name']}!",
            paragraphs=[
                "Вы запросили восстановление пароля на портале «Умное ЖКХ — Домовой» (г. Калининград).",
                "Используйте код ниже для установки нового пароля (код действует 15 минут):",
            ],
            details=[
                ("Ваш E-mail (логин)", email_clean),
                ("Код восстановления пароля", code),
                ("Срок действия", "15 минут"),
            ],
            kind="password_reset",
            user_id=int(user_row["user_id"]),
        )
        # Письмо с кодом показывается на экране только в демо-режиме; иначе код приходит только на почту
        if demo_mode():
            answer["email_notification"] = mail
        return J_fn(answer)

    @router.post("/api/auth/reset-password")
    def reset_password(
        req: Request,
        email: str = Body(...),
        code: str = Body(...),
        new_password: str = Body(...),
    ):
        email_clean = (email or "").strip().lower()
        code_clean = (code or "").strip()
        if len(new_password or "") < MIN_PASSWORD:
            raise HTTPException(422, f"Новый пароль должен содержать не менее {MIN_PASSWORD} символов")
        bad = HTTPException(422, "Неверный или просроченный код восстановления пароля")
        fail_key = f"reset:{email_clean}"
        if not limiter.allowed(fail_key, 5, 900.0) or not limiter.hit(f"reset-ip:{_client_ip(req)}", 30, 900.0):
            raise HTTPException(429, "Слишком много попыток. Запросите новый код через 15 минут.")
        user_row = q_one("SELECT * FROM portal_users WHERE lower(email) = :e AND active = 1", e=email_clean)
        reset_row = q_one(
            "SELECT * FROM portal_password_resets WHERE lower(email) = :e AND used = 0 "
            "ORDER BY reset_id DESC LIMIT 1",
            e=email_clean,
        )
        ok = bool(user_row and reset_row and str(reset_row["expires_at"]) >= _now_iso()
                  and hmac.compare_digest(str(reset_row["code"]), _sha256(code_clean)))
        if not ok:
            limiter.hit(fail_key, 5, 900.0)
            raise bad
        limiter.reset(fail_key)
        ex_sql("UPDATE portal_password_resets SET used = 1 WHERE lower(email) = :e", e=email_clean)
        ex_sql(
            "UPDATE portal_users SET password_hash = :pw WHERE user_id = :u",
            pw=_hash_password(new_password),
            u=int(user_row["user_id"]),
        )
        drop_sessions(int(user_row["user_id"]))          # все прежние входы завершаются
        send_portal_email(
            to_email=email_clean,
            subject="Пароль вашей учётной записи успешно изменён",
            greeting=f"Здравствуйте, {user_row['full_name']}!",
            paragraphs=[
                "Пароль вашей учётной записи на портале «Умное ЖКХ — Домовой» (г. Калининград) был успешно изменён.",
            ],
            details=[
                ("Логин (E-mail)", email_clean),
                ("Дата изменения", _now_iso().replace("T", " ")),
            ],
            kind="password_changed",
            user_id=int(user_row["user_id"]),
        )
        return J_fn({"ok": True})

    @router.post("/api/auth/logout")
    def logout(req: Request, resp: Response):
        sess = get_current_session(req)
        if sess:
            ex_sql("DELETE FROM portal_sessions WHERE token_hash = :th", th=sess["token_hash"])
        resp.delete_cookie(cookie_name)
        return {"ok": True}

    @router.get("/api/auth/me")
    def auth_me(req: Request):
        sess = get_current_session(req)
        if not sess:
            raise HTTPException(401, "Сессия не активна")
        return J_fn({"user": _public_user(sess, view_key=str(sess["view_key"]))})

    @router.post("/api/auth/verify-link")
    def verify_link(req: Request, path: str = Body(...), sig: str = Body("")):
        """Проверяет право доступа к маршруту и блокирует пересланные ссылки."""
        sess = require_user(req)
        role = str(sess["role"])
        p = (path or "/").strip()
        analytics_paths = ("/", "/map", "/appeals", "/topics", "/proof")
        if p.startswith(("/admin", "/settings", "/ai")):
            if role != "admin":
                raise HTTPException(403, "Раздел доступен только главному администратору")
        elif p in analytics_paths or p.startswith("/house/"):
            if role not in ("admin", "administrator"):
                raise HTTPException(403, "Ссылка предназначена только для Админа и Администратора системы «Домовой»")
        elif p.startswith("/worker"):
            if role not in ("worker", "administrator", "admin"):
                raise HTTPException(403, "Ссылка предназначена только для работников ЖКХ")
        elif p.startswith("/portal") or p.startswith("/profile"):
            if role not in ("user", "worker", "administrator", "admin"):
                raise HTTPException(403, "Доступ запрещён")
        if sig:
            expected = make_resource_sig(int(sess["user_id"]), str(sess["view_key"]), p)
            if not hmac.compare_digest(sig, expected):
                raise HTTPException(403, "Недействительная подпись ссылки (пересылка ссылок другим пользователям запрещена)")
        return J_fn({
            "ok": True,
            "sig": make_resource_sig(int(sess["user_id"]), str(sess["view_key"]), p),
        })

    # ------------------------------------------------------- ПОРТАЛ ЖИТЕЛЯ
    @router.get("/api/portal/my-complaints")
    def my_complaints(req: Request):
        sess = require_user(req)
        uid = int(sess["user_id"])
        rows = q_dicts(
            "SELECT * FROM portal_complaints WHERE user_id = :u ORDER BY complaint_id DESC",
            u=uid,
        )
        for r in rows:
            r["status_label"] = STATUS_LABELS.get(r["status"], r["status"])
            r["link_sig"] = make_resource_sig(uid, str(sess["view_key"]), f"complaint:{r['complaint_id']}")
        return J_fn({"items": rows, "domain_email": DEFAULT_DOMAIN_EMAIL})

    @router.post("/api/portal/complaints")
    def submit_complaint(
        req: Request,
        text: str = Body(...),
        house_id: int | None = Body(None),
        raw_address: str = Body(""),
        entrance: int | None = Body(None),
        apartment: int | None = Body(None),
        phone: str = Body(""),
        topic: str = Body(""),
    ):
        sess = require_user(req)
        if not citizen_intake():
            raise HTTPException(403, INTAKE_OFF)
        created = create_complaint_in_system(
            user=sess,
            text_body=text,
            house_id=house_id,
            raw_address=raw_address,
            entrance=entrance,
            apartment=apartment,
            phone=phone,
            topic_override=topic.strip() or None,
        )
        created["status_label"] = STATUS_LABELS.get(created.get("status", "new"), "Принята")
        return J_fn(created)

    @router.get("/api/portal/my-emails")
    def my_emails(req: Request):
        sess = require_user(req)
        if sess["role"] == "admin":
            rows = q_dicts("SELECT * FROM portal_emails ORDER BY email_id DESC LIMIT 100")
        else:
            rows = q_dicts(
                "SELECT * FROM portal_emails WHERE user_id = :u ORDER BY email_id DESC LIMIT 50",
                u=int(sess["user_id"]),
            )
        return J_fn({"items": rows, "domain_email": DEFAULT_DOMAIN_EMAIL})

    # ---------------------------------------------------- КАБИНЕТ РАБОТНИКА
    @router.get("/api/worker/complaints")
    def worker_complaints(
        req: Request,
        status: str = Query(""),
        topic: str = Query(""),
        district: str = Query(""),
        search: str = Query(""),
    ):
        sess = require_user(req, allowed_roles=("worker", "administrator", "admin"))
        own_territories = territories_of(sess)
        rows = q_dicts("SELECT * FROM portal_complaints ORDER BY CASE status WHEN 'new' THEN 0 WHEN 'in_progress' THEN 1 ELSE 2 END, complaint_id DESC")
        out = []
        s_norm = (search or "").strip().lower()
        for r in rows:
            hid = r.get("house_id")
            dist = str(houses.at[int(hid), "district"]) if (hid is not None and int(hid) in houses.index) else "—"
            uk_name = str(houses.at[int(hid), "uk_name"]) if (hid is not None and int(hid) in houses.index) else "—"
            if status and r["status"] != status:
                continue
            if topic and r["topic"] != topic:
                continue
            if district and dist != district:
                continue
            if own_territories and dist not in own_territories:
                continue
            if s_norm:
                hay = f"{r.get('address', '')} {r.get('text', '')} {r.get('user_name', '')} {r.get('user_email', '')} {r.get('complaint_id', '')}".lower()
                if s_norm not in hay:
                    continue
            r["district"] = dist
            r["uk_name"] = uk_name
            r["status_label"] = STATUS_LABELS.get(r["status"], r["status"])
            r["checklist"] = list(TOPICS[r["topic"]].checklist) if r["topic"] in TOPICS else []
            out.append(r)

        counts = {
            "total": len(rows),
            "new": sum(1 for x in rows if x["status"] == "new"),
            "in_progress": sum(1 for x in rows if x["status"] == "in_progress"),
            "resolved": sum(1 for x in rows if x["status"] == "resolved"),
        }
        return J_fn({"items": out, "counts": counts, "worker": _public_user(sess)})

    @router.post("/api/worker/complaints/{complaint_id}/take")
    def worker_take_complaint(req: Request, complaint_id: int, worker_id: int | None = Body(None, embed=True)):
        sess = require_user(req, allowed_roles=("worker", "administrator", "admin"))
        comp = q_one("SELECT * FROM portal_complaints WHERE complaint_id = :c", c=complaint_id)
        if not comp:
            raise HTTPException(404, "Жалоба не найдена")
        if comp["status"] == "resolved":
            raise HTTPException(409, "Жалоба уже закрыта")
        target_worker = sess
        if sess["role"] == "admin" and worker_id:
            w_row = q_one("SELECT * FROM portal_users WHERE user_id = :u AND active = 1 AND role != 'user'", u=worker_id)
            if w_row:
                target_worker = w_row
        now = _now_iso()
        w_id = int(target_worker["user_id"])
        w_name = str(target_worker["full_name"])
        ex_sql(
            "UPDATE portal_complaints SET status = 'in_progress', worker_id = :wid, worker_name = :wname, updated_at = :u "
            "WHERE complaint_id = :cid",
            wid=w_id,
            wname=w_name,
            u=now,
            cid=complaint_id,
        )
        mail = send_portal_email(
            to_email=str(comp["user_email"]),
            subject=f"Жалоба №{complaint_id} принята и взята в работу специалистом ЖКХ",
            greeting=f"Здравствуйте, {comp['user_name']}!",
            paragraphs=[
                f"Ваше обращение №{complaint_id} по адресу {comp.get('address') or ''} принято и взято в работу сотрудником ЖКХ.",
                "По завершении работ вам придёт письмо о том, что обращение выполнено.",
            ],
            details=[
                ("Номер жалобы", f"№ {complaint_id} (обращение #{comp['appeal_id']})"),
                ("Адрес", str(comp.get("address") or comp.get("raw_address") or "—")),
                ("Тема", str(comp.get("topic_name") or comp.get("topic") or "—")),
                ("Исполнитель (Работник ЖКХ)", w_name),
                ("Новый статус", "Принято · В работе"),
            ],
            kind="complaint_in_progress",
            user_id=comp.get("user_id"),
            complaint_id=complaint_id,
            appeal_id=int(comp["appeal_id"]),
        )
        updated = q_one("SELECT * FROM portal_complaints WHERE complaint_id = :c", c=complaint_id) or {}
        updated["status_label"] = STATUS_LABELS.get(updated.get("status", "in_progress"), "Принято · В работе")
        updated["email_notification"] = mail
        return J_fn(updated)

    @router.post("/api/worker/complaints/{complaint_id}/resolve")
    def worker_resolve_complaint(
        req: Request,
        complaint_id: int,
        resolution_note: str = Body(..., embed=True),
    ):
        sess = require_user(req, allowed_roles=("worker", "administrator", "admin"))
        comp = q_one("SELECT * FROM portal_complaints WHERE complaint_id = :c", c=complaint_id)
        if not comp:
            raise HTTPException(404, "Жалоба не найдена")
        if comp["status"] == "resolved":
            # повторное закрытие ещё раз снизило бы риск дома и отправило второе письмо
            raise HTTPException(409, "Жалоба уже закрыта")
        note = (resolution_note or "").strip()[:2000]
        if len(note) < 3:
            raise HTTPException(422, "Укажите, что именно было сделано для исправления жалобы")

        now_wall = _now_iso()
        d_str = d_max.isoformat()
        close_sim_ts = f"{d_str}T{datetime.now().strftime('%H:%M:%S')}"
        w_id = int(comp["worker_id"]) if comp.get("worker_id") else int(sess["user_id"])
        w_name = str(comp["worker_name"]) if comp.get("worker_name") else str(sess["full_name"])

        with write_lock, eng.begin() as con:
            con.execute(
                text(
                    "UPDATE portal_complaints SET status = 'resolved', worker_id = :wid, worker_name = :wname, "
                    "resolution_note = :note, updated_at = :u, resolved_at = :r WHERE complaint_id = :cid"
                ),
                {"wid": w_id, "wname": w_name, "note": note, "u": now_wall, "r": now_wall, "cid": complaint_id},
            )
            # Закрываем обращение в основной таблице appeals «Домового»
            aid = int(comp["appeal_id"])
            con.execute(
                text("UPDATE appeals SET closed_at = :c WHERE appeal_id = :aid"),
                {"c": close_sim_ts, "aid": aid},
            )
            iid = comp.get("incident_id")
            if iid is not None:
                open_left = con.execute(
                    text("SELECT COUNT(*) FROM appeals WHERE incident_id = :iid AND closed_at IS NULL"),
                    {"iid": int(iid)},
                ).scalar() or 0
                if open_left == 0:
                    con.execute(
                        text("UPDATE incidents SET closed_at = :c WHERE incident_id = :iid"),
                        {"c": close_sim_ts, "iid": int(iid)},
                    )

        recalculate_house_on_latest_date(comp.get("house_id"), str(comp["topic"]), is_resolved=True)

        # Отправляем письмо жителю с anisim@anisim-site.ru о том, что жалоба исправлена и всё сделано
        mail = send_portal_email(
            to_email=str(comp["user_email"]),
            subject=f"Жалоба №{complaint_id} исправлена — работы по адресу {comp.get('address') or ''} выполнены",
            greeting=f"Здравствуйте, {comp['user_name']}!",
            paragraphs=[
                "Сообщаем вам, что ваша жалоба была рассмотрена работником ЖКХ, все необходимые работы выполнены, проблема устранена.",
                "Статус вашего обращения в системе «Умное ЖКХ — Домовой» переведён в «Исправлена».",
            ],
            details=[
                ("Номер жалобы", f"№ {complaint_id} (обращение #{comp['appeal_id']})"),
                ("Адрес", str(comp.get("address") or comp.get("raw_address") or "—")),
                ("Тема обращения", str(comp.get("topic_name") or comp.get("topic") or "—")),
                ("Ваше обращение", str(comp.get("text") or "")),
                ("Исполнитель (Работник)", w_name),
                ("Отчёт о выполненных работах", note),
                ("Статус", "Исправлена и закрыта"),
            ],
            kind="complaint_resolved",
            user_id=comp.get("user_id"),
            complaint_id=complaint_id,
            appeal_id=int(comp["appeal_id"]),
        )

        updated = q_one("SELECT * FROM portal_complaints WHERE complaint_id = :c", c=complaint_id) or {}
        updated["status_label"] = STATUS_LABELS.get("resolved", "Исправлена")
        updated["email_notification"] = mail
        return J_fn(updated)

    @router.post("/api/worker/complaints/{complaint_id}/reassign")
    def worker_reassign_complaint(
        req: Request,
        complaint_id: int,
        worker_id: int = Body(..., embed=True),
        reason: str = Body("", embed=True),
    ):
        """Админ/администратор переназначает жалобу другому работнику ЖКХ."""
        sess = require_user(req, allowed_roles=("admin", "administrator"))
        comp = q_one("SELECT * FROM portal_complaints WHERE complaint_id = :c", c=complaint_id)
        if not comp:
            raise HTTPException(404, "Жалоба не найдена")
        if comp["status"] == "resolved":
            raise HTTPException(409, "Жалоба уже закрыта, переназначать нечего")
        target = q_one("SELECT * FROM portal_users WHERE user_id = :u AND active = 1 AND role != 'user'", u=worker_id)
        if not target:
            raise HTTPException(422, "Выберите действующего сотрудника (работника ЖКХ или администратора)")
        if int(target["user_id"]) == int(comp.get("worker_id") or 0):
            raise HTTPException(422, "Этот сотрудник уже ведёт эту жалобу")

        now = _now_iso()
        prev_name = str(comp.get("worker_name") or "не назначен")
        t_name = str(target["full_name"])
        ex_sql(
            "UPDATE portal_complaints SET worker_id = :wid, worker_name = :wname, updated_at = :u, "
            "reassign_reason = :r WHERE complaint_id = :cid",
            wid=int(target["user_id"]),
            wname=t_name,
            u=now,
            r=(reason or "").strip()[:2000],
            cid=complaint_id,
        )
        mail = send_portal_email(
            to_email=str(comp["user_email"]),
            subject=f"Жалоба №{complaint_id} передана другому сотруднику ЖКХ",
            greeting=f"Здравствуйте, {comp['user_name']}!",
            paragraphs=[
                f"Ваша жалоба №{complaint_id} передана другому сотруднику ЖКХ.",
                f"Ранее за ней закреплён: {prev_name}. Новый исполнитель: {t_name}.",
            ],
            details=[
                ("Номер жалобы", f"№ {complaint_id} (обращение #{comp['appeal_id']})"),
                ("Адрес", str(comp.get("address") or comp.get("raw_address") or "—")),
                ("Тема", str(comp.get("topic_name") or comp.get("topic") or "—")),
                ("Был исполнитель", prev_name),
                ("Новый исполнитель", t_name),
                ("Причина переназначения", reason or "не указана"),
            ],
            kind="complaint_reassigned",
            user_id=comp.get("user_id"),
            complaint_id=complaint_id,
            appeal_id=int(comp["appeal_id"]),
        )
        updated = q_one("SELECT * FROM portal_complaints WHERE complaint_id = :c", c=complaint_id) or {}
        updated["status_label"] = STATUS_LABELS.get(updated.get("status", "in_progress"), updated.get("status", "in_progress"))
        updated["email_notification"] = mail
        return J_fn(updated)

    # ------------------------------------------------- ПАНЕЛЬ АДМИНИСТРАТОРА
    @router.get("/api/admin/users")
    def admin_list_users(req: Request, role: str = Query("")):
        require_user(req, allowed_roles=("admin",))
        if role and role in ROLES:
            rows = q_dicts("SELECT * FROM portal_users WHERE role = :r ORDER BY user_id DESC", r=role)
        else:
            rows = q_dicts("SELECT * FROM portal_users ORDER BY CASE role WHEN 'admin' THEN 0 WHEN 'administrator' THEN 1 WHEN 'worker' THEN 2 ELSE 3 END, user_id DESC")
        items = []
        for u in rows:
            p = _public_user(u)
            p["active"] = bool(int(u.get("active") or 0))
            p["created_at"] = u.get("created_at")
            items.append(p)
        return J_fn({"items": items})

    @router.post("/api/admin/users")
    def admin_create_user(
        req: Request,
        email: str = Body(...),
        password: str = Body(...),
        full_name: str = Body(...),
        role: str = Body("worker"),
        phone: str = Body(""),
        district: str = Body(""),
        house_id: int | None = Body(None),
    ):
        require_user(req, allowed_roles=("admin",))
        email_clean = (email or "").strip().lower()
        name_clean = (full_name or "").strip()
        if role not in ROLES:
            raise HTTPException(422, "Роль должна быть admin, worker или user")
        if not email_clean or "@" not in email_clean:
            raise HTTPException(422, "Укажите корректный E-mail")
        if len(password or "") < MIN_PASSWORD:
            raise HTTPException(422, f"Пароль должен содержать минимум {MIN_PASSWORD} символов")
        if len(name_clean) < 2:
            raise HTTPException(422, "Укажите ФИО пользователя")
        if q_one("SELECT user_id FROM portal_users WHERE lower(email) = :e", e=email_clean):
            raise HTTPException(422, "Пользователь с таким E-mail уже существует")

        resolved_hid = int(house_id) if (house_id is not None and int(house_id) in houses.index) else None
        addr = str(houses.at[resolved_hid, "address"]) if resolved_hid is not None else None
        now = _now_iso()
        uid = ex_sql(
            "INSERT INTO portal_users (email, password_hash, full_name, role, phone, house_id, address, "
            "apartment, entrance, district, created_at, active) "
            "VALUES (:email, :pw, :name, :role, :phone, :hid, :addr, NULL, NULL, :dist, :c, 1)",
            email=email_clean,
            pw=_hash_password(password),
            name=name_clean,
            role=role,
            phone=(phone or "").strip() or None,
            hid=resolved_hid,
            addr=addr,
            dist=(district or "").strip() or None,
            c=now,
        )
        send_portal_email(
            to_email=email_clean,
            subject=f"Создана учётная запись «{ROLE_LABELS.get(role, role)}» в системе «Домовой»",
            greeting=f"Здравствуйте, {name_clean}!",
            paragraphs=[
                f"Администратор системы «Умное ЖКХ — Домовой» создал для вас учётную запись с правами «{ROLE_LABELS.get(role, role)}».",
            ],
            details=[
                ("Логин (E-mail)", email_clean),
                ("Роль", ROLE_LABELS.get(role, role)),
                ("Район / участок", district or "Весь город"),
            ],
            kind="registration",
            user_id=uid,
        )
        created = q_one("SELECT * FROM portal_users WHERE user_id = :u", u=uid) or {}
        out = _public_user(created)
        out["active"] = True
        out["created_at"] = now
        return J_fn(out)

    @router.post("/api/admin/users/{user_id}/role")
    def admin_update_user_role(
        req: Request,
        user_id: int,
        role: str = Body(..., embed=True),
        active: bool = Body(True, embed=True),
        block_reason: str = Body("", embed=True),
    ):
        sess = require_user(req, allowed_roles=("admin",))
        if role not in ROLES:
            raise HTTPException(422, "Недопустимая роль")
        target = q_one("SELECT * FROM portal_users WHERE user_id = :u", u=user_id)
        if not target:
            raise HTTPException(404, "Пользователь не найден")
        if int(sess["user_id"]) == user_id and (role != "admin" or not active):
            raise HTTPException(422, "Нельзя снять права администратора или заблокировать свою текущую учётной запись")
        reason_clean = (block_reason or "").strip() if not active else None
        if not active and not reason_clean:
            reason_clean = "Нарушение регламента использования портала"
        ex_sql(
            "UPDATE portal_users SET role = :r, active = :a, block_reason = :br WHERE user_id = :u",
            r=role,
            a=1 if active else 0,
            br=reason_clean,
            u=user_id,
        )
        if not active:
            ex_sql("DELETE FROM portal_sessions WHERE user_id = :u", u=user_id)
            send_portal_email(
                to_email=str(target["email"]),
                subject="Учётная запись в системе «Умное ЖКХ — Домовой» заблокирована",
                greeting=f"Здравствуйте, {target['full_name']}!",
                paragraphs=[
                    "Ваша учётная запись на портале «Умное ЖКХ — Домовой» (г. Калининград) была заблокирована администратором.",
                ],
                details=[
                    ("Логин (E-mail)", str(target["email"])),
                    ("Комментарий / причина блокировки", reason_clean or "—"),
                ],
                kind="account_blocked",
                user_id=user_id,
            )
        updated = q_one("SELECT * FROM portal_users WHERE user_id = :u", u=user_id) or {}
        out = _public_user(updated)
        out["active"] = bool(int(updated.get("active") or 0))
        out["created_at"] = updated.get("created_at")
        return J_fn(out)

    @router.post("/api/admin/users/{user_id}/territories")
    def admin_set_territories(req: Request, user_id: int, territories: list[str] = Body(..., embed=True)):
        """Закрепляет за пользователем территории. Пустой список — вся область."""
        require_user(req, allowed_roles=("admin",))
        target = q_one("SELECT * FROM portal_users WHERE user_id = :u", u=user_id)
        if not target:
            raise HTTPException(404, "Пользователь не найден")
        clean = []
        for t in territories:
            t = str(t).strip()
            if t not in known_territories:
                raise HTTPException(422, f"Неизвестная территория: {t[:80]}")
            if t not in clean:
                clean.append(t)
        ex_sql("UPDATE portal_users SET district = :d WHERE user_id = :u", d=";".join(clean) or None, u=user_id)
        updated = q_one("SELECT * FROM portal_users WHERE user_id = :u", u=user_id) or {}
        out = _public_user(updated)
        out["active"] = bool(int(updated.get("active") or 0))
        out["created_at"] = updated.get("created_at")
        return J_fn(out)

    # ------------------------------------------------- ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ
    @router.get("/api/profile")
    def get_profile(req: Request):
        sess = require_user(req)
        u = q_one("SELECT * FROM portal_users WHERE user_id = :u", u=int(sess["user_id"])) or sess
        return J_fn({"user": _public_user(u, view_key=str(sess["view_key"]))})

    @router.post("/api/profile")
    def update_profile(
        req: Request,
        full_name: str = Body(...),
        email: str = Body(...),
        phone: str = Body(""),
        bio: str = Body(""),
        house_id: int | None = Body(None),
        address: str = Body(""),
        entrance: int | None = Body(None),
        apartment: int | None = Body(None),
        district: str = Body(""),
        notify_email: bool = Body(True),
        current_password: str = Body(""),
    ):
        sess = require_user(req)
        uid = int(sess["user_id"])
        name_clean = (full_name or "").strip()[:200]
        email_clean = (email or "").strip().lower()
        if len(name_clean) < 2:
            raise HTTPException(422, "Укажите ваше ФИО или имя (минимум 2 символа)")
        if not email_clean or "@" not in email_clean:
            raise HTTPException(422, "Укажите корректный E-mail")
        conflict = q_one(
            "SELECT user_id FROM portal_users WHERE lower(email) = :e AND user_id != :u",
            e=email_clean,
            u=uid,
        )
        if conflict:
            raise HTTPException(422, "Этот E-mail уже используется другим пользователем")
        if email_clean != str(sess["email"]).lower():
            # почта — это логин и адрес для восстановления пароля: её смена подтверждается паролем
            cur = q_one("SELECT password_hash FROM portal_users WHERE user_id = :u", u=uid)
            if not cur or not _verify_password(current_password or "", str(cur["password_hash"])):
                raise HTTPException(422, "Чтобы сменить электронную почту, введите текущий пароль")

        resolved_hid = int(house_id) if (house_id is not None and int(house_id) in houses.index) else None
        addr_clean = (address or "").strip()
        if resolved_hid is None and addr_clean:
            r = resolver.resolve(addr_clean)
            if r.house_id is not None and int(r.house_id) in houses.index:
                resolved_hid = int(r.house_id)
        if resolved_hid is not None:
            addr_clean = str(houses.at[resolved_hid, "address"])

        ex_sql(
            "UPDATE portal_users SET full_name = :n, email = :e, phone = :p, bio = :b, "
            "house_id = :hid, address = :addr, entrance = :entr, apartment = :apt, "
            "district = :dist, notify_email = :ne WHERE user_id = :u",
            n=name_clean,
            e=email_clean,
            p=(phone or "").strip() or None,
            b=(bio or "").strip() or None,
            hid=resolved_hid,
            addr=addr_clean or None,
            entr=entrance,
            apt=apartment,
            # территорию инспектору и работнику назначает только админ — сам себе её не поменять
            dist=sess.get("district") if sess.get("role") in TERRITORY_ROLES else ((district or "").strip() or None),
            ne=1 if notify_email else 0,
            u=uid,
        )
        updated = q_one("SELECT * FROM portal_users WHERE user_id = :u", u=uid) or sess
        return J_fn({"ok": True, "user": _public_user(updated, view_key=str(sess["view_key"]))})

    @router.post("/api/profile/menu")
    def set_menu_layout(req: Request, layout: str = Body(..., embed=True)):
        """Вид меню (сверху или слева) закрепляется за учётной записью."""
        sess = require_user(req)
        if layout not in ("top", "side"):
            raise HTTPException(422, "Вид меню: top или side")
        ex_sql("UPDATE portal_users SET menu_layout = :m WHERE user_id = :u", m=layout, u=int(sess["user_id"]))
        return J_fn({"ok": True, "menu_layout": layout})

    @router.post("/api/profile/password")
    def update_profile_password(
        req: Request,
        current_password: str = Body(...),
        new_password: str = Body(...),
    ):
        sess = require_user(req)
        uid = int(sess["user_id"])
        u = q_one("SELECT * FROM portal_users WHERE user_id = :u", u=uid)
        if not u or not _verify_password(current_password or "", str(u["password_hash"])):
            raise HTTPException(422, "Текущий пароль указан неверно")
        if len(new_password or "") < MIN_PASSWORD:
            raise HTTPException(422, f"Новый пароль должен содержать не менее {MIN_PASSWORD} символов")
        ex_sql(
            "UPDATE portal_users SET password_hash = :pw WHERE user_id = :u",
            pw=_hash_password(new_password),
            u=uid,
        )
        drop_sessions(uid, keep_token_hash=str(sess["token_hash"]))      # входы на других устройствах завершаются
        return J_fn({"ok": True})

    @router.get("/api/admin/smtp")
    def admin_get_smtp(req: Request):
        require_user(req, allowed_roles=("admin",))
        cfg = get_settings()
        return J_fn({
            "smtp_from": cfg.get("smtp_from", DEFAULT_DOMAIN_EMAIL),
            "smtp_host": cfg.get("smtp_host", "mail.anisim-site.ru"),
            "smtp_port": int(cfg.get("smtp_port") or 465),
            "smtp_user": cfg.get("smtp_user", DEFAULT_DOMAIN_EMAIL),
            "smtp_security": cfg.get("smtp_security", "ssl"),
            "has_password": bool(cfg.get("smtp_password")),
        })

    @router.post("/api/admin/smtp")
    def admin_save_smtp(
        req: Request,
        smtp_from: str = Body(DEFAULT_DOMAIN_EMAIL),
        smtp_host: str = Body("mail.anisim-site.ru"),
        smtp_port: int = Body(465),
        smtp_user: str = Body(DEFAULT_DOMAIN_EMAIL),
        smtp_password: str = Body(""),
        smtp_security: str = Body("ssl"),
    ):
        require_user(req, allowed_roles=("admin",))
        updates = {
            "smtp_from": (smtp_from or DEFAULT_DOMAIN_EMAIL).strip(),
            "smtp_host": (smtp_host or "").strip(),
            "smtp_port": str(int(smtp_port or 465)),
            "smtp_user": (smtp_user or DEFAULT_DOMAIN_EMAIL).strip(),
            "smtp_security": (smtp_security or "ssl").strip().lower(),
        }
        if smtp_password:
            updates["smtp_password"] = smtp_password
        with write_lock, eng.begin() as con:
            for k, v in updates.items():
                con.execute(
                    text("INSERT OR REPLACE INTO portal_settings (key, value) VALUES (:k, :v)"),
                    {"k": k, "v": v},
                )
        return {"ok": True}

    app.include_router(router)
    return {"send_portal_email": send_portal_email}
