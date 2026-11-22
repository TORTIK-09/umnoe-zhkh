import pandas as pd
import pytest

from domovoy.ingest.address import AddressResolver


@pytest.fixture(scope="module")
def resolver():
    houses = pd.DataFrame([
        (1, "Ленина", "5", "2"), (2, "Ленина", "5", "1"), (3, "Ленина", "7", None),
        (4, "Садовая", "12", None), (5, "Красных Партизан", "3", None),
        (6, "Мира", "25", None), (7, "8 Марта", "10", None), (8, "Садовая", "14а", None),
    ], columns=["house_id", "street", "number", "korpus"])
    aliases = pd.DataFrame([("Садовая", "Коммунистическая")], columns=["street", "old_name"])
    return AddressResolver(houses, aliases)


@pytest.mark.parametrize("text", [
    "ул. Ленина д.5 к.2", "Ленина 5/2", "Ленина, пятый дом, 2 корпус", "ленена 5к2",
    "г. Новоречинск, улица Ленина, дом 5, корпус 2, кв. 17", "УЛ ЛЕНИНА 5 КОРП 2",
])
def test_variants_same_house(resolver, text):
    r = resolver.resolve(text)
    assert r.house_id == 1
    assert r.confidence >= 0.75


def test_apartment(resolver):
    assert resolver.resolve("улица Ленина, дом 5, корпус 2, кв. 17").apartment == 17


def test_old_street_name(resolver):
    assert resolver.resolve("Коммунистическая 12").house_id == 4


def test_inflected_and_letter(resolver):
    assert resolver.resolve("на Садовой 14а").house_id == 8
    assert resolver.resolve("ул Красных Партизан 3").house_id == 5
    assert resolver.resolve("8 Марта, 10").house_id == 7
    assert resolver.resolve("дом 25 по улице Мира").house_id == 6


def test_no_house_number(resolver):
    r = resolver.resolve("улица Ленина")
    assert r.house_id is None and r.confidence < 0.5


def test_ambiguous_korpus(resolver):
    r = resolver.resolve("Ленина 5")
    assert r.house_id is None and r.confidence < 0.5


def test_nonexistent_house(resolver):
    r = resolver.resolve("Ленина 99")
    assert r.house_id is None and r.confidence < 0.5


@pytest.mark.parametrize("text", ["", "   ", "!!!", None, "где-то в центре"])
def test_garbage(resolver, text):
    r = resolver.resolve(text)
    assert r.house_id is None


def test_free_text(resolver):
    body = ("Здравствуйте! Пишу вам уже второй раз. У нас на Садовой 12 третий день нет "
            "отопления, во всём мире такого нет. Квартира 45.")
    r = resolver.resolve(body, True)
    assert r.house_id == 4


def test_free_text_no_false_street(resolver):
    r = resolver.resolve("Во всём мире такого нет, 5 дней сидим без воды", True)
    assert r.house_id is None
