import pytest

from domovoy.nlp.classify import analyze
from domovoy.nlp.facts import extract


def test_heating_with_facts():
    r = analyze("Третий день нет отопления, в квартире ребёнок")
    assert r["topic"] == "heating"
    assert r["f_duration"] == 3
    assert r["f_vulnerable"]


def test_gas_danger():
    r = analyze("Пахнет газом в подъезде")
    assert r["topic"] == "gas"
    assert r["f_danger"]


def test_two_topics():
    r = analyze("Течёт крыша и не работает лифт")
    assert {r["topic"], r["topic2"]} == {"roof", "elevator"}


def test_neighbors_not_relevant():
    r = analyze("Соседи сверху сверлят ночью")
    assert r["topic"] == "neighbors"
    assert not r["relevant"]


def test_repeat_and_escalation():
    f = extract("Уже в третий раз пишу, буду жаловаться в прокуратуру")
    assert f.repeat and f.escalation


def test_caps_and_stretched_letters():
    assert analyze("оТОПЛЕНИЯ нееет!!!")["topic"] == "heating"


def test_typo():
    assert analyze("в квартире холодные батереи, отоплния нет")["topic"] == "heating"


@pytest.mark.parametrize("text", ["", "!!!", "http://x", "аааа", None])
def test_garbage_does_not_crash(text):
    r = analyze(text)
    assert r["topic"] == "other"
    assert r["uncertain"]


@pytest.mark.parametrize("text,topic", [
    ("с потолка капает после дождя, живём на последнем этаже", "roof"),
    ("в подвале стоит вода с фекалиями, вонь на весь подъезд", "sewer"),
    ("лифт опять застрял с людьми", "elevator"),
    ("искрит щиток на этаже, пахнет гарью", "electric"),
    ("нет горячей воды вторую неделю", "hot_water"),
    ("очень слабый напор холодной воды", "cold_water"),
    ("крысы бегают у мусорных баков", "pests"),
    ("на фасаде трещина, растёт с каждым месяцем", "facade"),
    ("не вывозят мусор, контейнеры переполнены", "yard"),
    ("в подъезде грязь, не убирают месяц", "entrance"),
    ("пришла квитанция с непонятным начислением", "billing"),
    ("Спасибо мастеру, быстро починили кран", "other"),
])
def test_topics(text, topic):
    assert analyze(text)["topic"] == topic


def test_thanks_in_advance_is_not_thanks():
    assert analyze("Нет отопления. Заранее спасибо за помощь")["topic"] == "heating"


def test_facts_place_and_blame():
    f = extract("В 3 подъезде на 5 этаже темно, управляющая компания не реагирует уже неделю")
    assert f.entrance == 3
    assert "этаж 5" in f.place
    assert f.blames_uk
    assert f.duration_days == 7
