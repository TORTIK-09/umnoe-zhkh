"""Объяснение риска: вклады признаков, причины словами, план проверок."""
from __future__ import annotations

import pandas as pd

from .. import config
from ..topics import TOPIC_NAMES

SCOPE_NAMES = {"apartment": "квартира", "entrance": "подъезд", "house": "дом", "network": "сеть"}


def _plural(n: float, one: str, few: str, many: str) -> str:
    n = int(round(n))
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {one}"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} {few}"
    return f"{n} {many}"


def _text(feature: str, r: dict) -> str:
    g = lambda k: float(r.get(k) or 0)
    if feature == "excess":
        e = g("expected90")
        norm = "менее 0,1" if e < 0.1 else f"{e:.1f}".replace(".", ",")
        if g("n_inc90") >= 1:
            s = f"{_plural(g('n_inc90'), 'инцидент', 'инцидента', 'инцидентов')} за 90 дней при норме {norm} для такого дома"
        else:
            s = (f"{_plural(g('n_inc365'), 'инцидент', 'инцидента', 'инцидентов')} за год — "
                 "заметно больше, чем у похожих домов")
        if g("uk_factor") >= 1.3:
            s += " (уже с поправкой на то, что у этой управляющей компании хуже по всем домам)"
        return s
    if feature == "breadth":
        s = f"жалуются из {_plural(g('apartments90'), 'квартиры', 'квартир', 'квартир')}"
        if g("entrances90") >= 2:
            s += f", {_plural(g('entrances90'), 'подъезд', 'подъезда', 'подъездов')}"
        return s
    if feature == "recurrence":
        m = int(g("months6"))
        return (f"инциденты повторяются: {int(g('n_inc365'))} за год, "
                f"в {m} из последних 6 месяцев")
    if feature == "reopen":
        return f"{_plural(g('n_reopen'), 'возврат', 'возврата', 'возвратов')} после закрытия за полгода"
    if feature == "duration":
        return f"проблема не решается {_plural(g('open_days'), 'день', 'дня', 'дней')}"
    if feature == "trend":
        return "обращения учащаются в последние 30 дней"
    if feature == "severity":
        return "тема с высокой ценой ошибки" + (", жители сообщают об опасности" if g("severity") > 0.75 else "")
    if feature == "escalation":
        return "жители пишут повторно и готовы жаловаться выше"
    if feature == "precursor":
        return "в доме уже были события, после которых такая проблема приходит чаще обычного"
    return ""


def contributions(row: dict, weights: dict[str, float]) -> list[dict]:
    out = []
    for f in config.FEATURES:
        v = float(row.get(f) or 0.0)
        out.append({"feature": f, "label": config.FEATURE_LABELS[f], "value": round(v, 3),
                    "text": _text(f, row), "contribution": round(weights[f] * v, 3)})
    return sorted(out, key=lambda c: -c["contribution"])


def reasons(row: dict, weights: dict[str, float]) -> list[str]:
    name = TOPIC_NAMES.get(row.get("topic"), "")
    out: list[str] = []
    if row.get("scope") == "network":
        out.append(f"{name}: похоже на аварию на общей сети — затронуты соседние дома, причина не в доме")
    if row.get("single_source"):
        out.append(f"{name}: большинство обращений от одного заявителя — учтено с понижением")
    for c in contributions(row, weights):
        if c["contribution"] <= 0.05 or len(out) >= 3:
            break
        out.append(f"{name}: {c['text']}")
    return out[:3]


def short_reason(row: dict, weights: dict[str, float]) -> str:
    r = reasons(row, weights)
    return r[0] if r else "Обращений по дому в пределах нормы"


def plan(ranking: pd.DataFrame, visits: int) -> list[dict]:
    """ranking: строки домов с district и rank. Возвращает группы по районам."""
    top = ranking.sort_values("rank").head(max(0, int(visits)))
    groups = []
    for district, g in top.groupby("district", sort=False):
        groups.append({"district": district, "items": g.to_dict("records")})
    groups.sort(key=lambda x: -len(x["items"]))
    return groups
