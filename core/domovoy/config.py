"""Все окна, пороги и стартовые веса — в одном файле."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

CITY_NAME = "Новоречинск"


@dataclass(frozen=True)
class SimConfig:
    seed: int
    n_houses: int = 1500
    days: int = 540
    start: date = date(2025, 5, 1)


# --- Сведение -----------------------------------------------------------
ADDR_CONFIDENT = 0.75          # ниже — в очередь неуверенных, в риск не идёт
VOICE_WINDOW_DAYS = 3          # один человек, один дом, одна проблема в разных каналах
VOICE_TEXT_SIM = 0.5

# --- Текст --------------------------------------------------------------
CLASSIFIER_PERIOD_MONTHS = 1   # обучение вперёд по месяцам
UNCERTAIN_CONF = 0.45
SECOND_TOPIC_CONF = 0.35
NOVELTY_MIN_CLUSTER = 15

# --- Инциденты ----------------------------------------------------------
INCIDENT_WINDOW_DAYS = {
    "heating": 4, "hot_water": 4, "cold_water": 4, "electric": 4, "gas": 4,
    "elevator": 5, "sewer": 7, "pests": 14, "entrance": 14, "yard": 7,
    "roof": 10, "facade": 21,
}
INCIDENT_WINDOW_DEFAULT = 7
REOPEN_WINDOW_DAYS = 21
NETWORK_WINDOW_DAYS = 2
NETWORK_MIN_HOUSES = 3
NETWORK_MIN_SHARE = 0.4
NETWORK_KIND = {"heating": "heat", "hot_water": "heat", "cold_water": "water"}

# --- Признаки -----------------------------------------------------------
FEATURES = ["excess", "breadth", "recurrence", "reopen", "duration", "trend",
            "severity", "escalation", "precursor"]
FEATURE_LABELS = {
    "excess": "Превышение нормы",
    "breadth": "Охват квартир и подъездов",
    "recurrence": "Повторяемость",
    "reopen": "Возвраты после закрытия",
    "duration": "Длительность",
    "trend": "Ускорение",
    "severity": "Тяжесть",
    "escalation": "Эскалация жителей",
    "precursor": "Предвестники",
}
WINDOW_SHORT = 90
WINDOW_LONG = 365
EXCESS_RATIO = 2.0             # «дом хуже нормы вдвое»
SCOPE_WEIGHT = {"network": 0.15, "apartment": 0.25, "entrance": 1.0, "house": 1.0}
PERSON_INCIDENT_COOLDOWN = 30  # один заявитель — не больше 1 инцидента на тему за N дней
TOPIC_SEVERITY = {
    "gas": 1.0, "facade": 0.85, "electric": 0.8, "roof": 0.7, "sewer": 0.7,
    "heating": 0.65, "elevator": 0.6, "cold_water": 0.5, "hot_water": 0.45,
    "pests": 0.4, "entrance": 0.25, "yard": 0.25,
}
PRECURSOR_WINDOW_DAYS = 60
PRECURSOR_MIN_LIFT = 2.0
PRECURSOR_MIN_SUPPORT = 15

# --- Риск ---------------------------------------------------------------
START_WEIGHTS = {
    "excess": 2.4, "breadth": 1.2, "recurrence": 2.2, "reopen": 1.6,
    "duration": 0.8, "trend": 0.8, "severity": 1.0, "escalation": 0.7,
    "precursor": 1.0,
}
BIAS = -5.0
STATUS_BOUNDS = [(0.20, "норма"), (0.45, "наблюдение"), (0.70, "риск"), (1.01, "системная")]
STATUS_FLAGGED = ("риск", "системная")
TOP_K = 20
LEARN_LAMBDA = 2.0
LEARN_MIN_MARKS = 10

# --- Проверка качества --------------------------------------------------
BASELINE_WINDOW = 30
BASELINE_THRESHOLD = 10
TUNE_SEEDS = (1, 2)
REPORT_SEEDS = (12, 13, 14)
DEMO_SEED = 11


def status_of(p: float) -> str:
    for bound, name in STATUS_BOUNDS:
        if p < bound:
            return name
    return STATUS_BOUNDS[-1][1]
