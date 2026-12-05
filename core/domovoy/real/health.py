"""Технические проблемы, о которых надо сказать администратору тостом.

Одно место собирает то, что мешает системе работать правильно: нескачанный календарь года
(сроки без переносов), недоступная нейросеть, когда она включена, нехватка места на диске.
Всё, что нашлось, попадает в один тост в правом нижнем углу: не исчезает сам, закрывается
только кнопкой. После закрытия та же проблема не всплывает снова — до новой причины.

Спека 5, пункт 1: docs/specs/05-dorabotki.md.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
from pathlib import Path

_lock = threading.Lock()
_DISMISSED: set[str] = set()          # причины, закрытые крестиком в этой сессии сервера


def dismiss(key: str) -> None:
    with _lock:
        _DISMISSED.add(key)


def _disk_alerts(min_free_gb: float = 1.0) -> list[dict]:
    """Мало места там, где лежат база и файлы заявок: запись может не получиться."""
    out = []
    roots = []
    env_dir = os.environ.get("DOMOVOY_DATA")
    if env_dir:
        roots.append(Path(env_dir))
    roots.append(Path(__file__).resolve().parents[3] / "data")
    for root in roots:
        try:
            if not root.is_dir():
                continue
            free = shutil.disk_usage(root).free / 1024 ** 3
        except OSError:
            continue
        if free < min_free_gb:
            out.append({"kind": "disk", "key": f"disk:{root}", "title": "Техническая проблема",
                        "text": (f"На диске мало места ({free:.1f} ГБ) в папке {root.name}: "
                                 "система может не сохранить новые данные. "
                                 "Свяжитесь с техническим специалистом для выяснения обстоятельства."),
                        "can_close": True})
    return out


def _ai_alerts() -> list[dict]:
    """Нейросеть включена, но не отвечает. Выключена — это не проблема: система работает без неё."""
    from domovoy.ai import client as AI                    # noqa: PLC0415 — лишний импорт не нужен
    cfg = AI.settings()
    if cfg["mode"] == "off":
        return []
    url = cfg.get("active_url") or cfg.get("url")
    try:
        st = AI.status()
    except Exception:                                     # noqa: BLE001 — проверка не должна ронять страницу
        st = {"ok": False, "error": "не удалось проверить связь"}
    if st.get("ok"):
        return []
    return [{"kind": "ai", "key": "ai", "title": "Техническая проблема",
             "text": (f"Нейросеть не отвечает ({url or 'адрес не задан'}): {st.get('error') or 'причина неизвестна'}. "
                      "Система продолжает работать на правилах. "
                      "Свяжитесь с техническим специалистом для выяснения обстоятельства."),
             "can_close": True}]


def _calendar_alerts() -> list[dict]:
    """Год без переносов: сроки считаются только по статье 112 ТК."""
    from domovoy.real import holidays as H                # noqa: PLC0415
    st = H.load_state()
    out = []
    if st.get("alerted"):
        year = st.get("probing") or st.get("last_year")
        out.append({"kind": "calendar", "key": f"calendar:{year}", "title": "Техническая проблема",
                    "text": (f"Не удалось получить производственный календарь"
                             f"{f' на {year} год' if year else ''}: сроки считаются только по статье 112 ТК, "
                             "без переносов выходных. Свяжитесь с техническим специалистом "
                             "для выяснения обстоятельства."),
                    "can_close": True})
    for y in H.status()["incomplete_years"]:
        out.append({"kind": "calendar_incomplete", "key": f"calendar_incomplete:{y}",
                    "title": "Календарь неполный",
                    "text": (f"На {y} год известны только праздники статьи 112 ТК, без переносов выходных: "
                             "сроки заявок считаются приблизительно. Обновите календарь в "
                             "«Настройки системы → Календарь»."),
                    "can_close": True})
    return out


def collect(today=None) -> list[dict]:
    """Все проблемы, которые стоит показать. Закрытые крестиком не всплывают снова."""
    out: list[dict] = []
    for getter in (_calendar_alerts, _ai_alerts, _disk_alerts):
        try:
            out += getter()
        except Exception:                                 # noqa: BLE001 — один сбой собра не должен прятать остальное
            continue
    return [a for a in out if a["key"] not in _DISMISSED]


def as_json(today=None) -> dict:
    items = collect(today)
    return {"items": items, "count": len(items)}