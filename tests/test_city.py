from datetime import date

import pandas as pd
import pytest

from domovoy.config import SimConfig
from domovoy.sim.city import build_city
from domovoy.topics import TOPICS

CFG = SimConfig(seed=5, n_houses=120, days=240)


@pytest.fixture(scope="module")
def city():
    return build_city(CFG)


def test_deterministic(city):
    other = build_city(CFG)
    for name in ("houses", "uks", "heat_nodes", "water_sections", "streets",
                 "districts", "weather", "street_aliases"):
        pd.testing.assert_frame_equal(getattr(city, name), getattr(other, name))
    different = build_city(SimConfig(seed=6, n_houses=120, days=240))
    assert not city.houses["year"].equals(different.houses["year"])


def test_house_count_and_columns(city):
    assert len(city.houses) == CFG.n_houses
    expected = ["house_id", "district", "street", "number", "korpus", "address", "x", "y",
                "w", "h", "year", "series", "floors", "entrances", "apartments", "roof",
                "elevator", "gas", "uk_id", "heat_node", "water_section"]
    assert list(city.houses.columns) == expected
    assert city.houses["house_id"].is_unique


def test_address_unique(city):
    assert city.houses["address"].is_unique
    assert city.houses["district"].nunique() == 8


def test_heat_nodes_have_4_to_10_houses(city):
    sizes = city.houses.groupby("heat_node").size()
    assert sizes.min() >= 4 and sizes.max() <= 10
    assert set(sizes.index) == set(city.heat_nodes["node_id"])


def test_apartments_formula(city):
    h = city.houses
    assert (h["apartments"] == h["entrances"] * h["floors"] * 4).all()


def test_weather_seasons():
    city = build_city(SimConfig(seed=5, n_houses=120, days=540))
    w = city.weather
    assert len(w) == 540
    month = pd.to_datetime(w["date"]).dt.month
    assert w.loc[month.isin([12, 1, 2]), "temp"].mean() < 0
    assert w.loc[month.isin([6, 7, 8]), "temp"].mean() > 10
    assert (w["precip"] >= 0).all()


def test_uks_and_aliases(city):
    assert {"uk_id", "name", "quality"} <= set(city.uks.columns)
    assert city.uks["quality"].between(0.2, 0.95).all()
    assert (city.uks["quality"] < 0.4).any()
    assert set(city.houses["uk_id"]) <= set(city.uks["uk_id"])
    assert len(city.street_aliases) >= 1
    assert set(city.street_aliases["street"]) <= set(city.houses["street"])


def test_new_buildings_exist(city):
    assert (city.houses["year"] >= CFG.start.year - 1).any()


def test_default_size_city():
    city = build_city(SimConfig(seed=11))
    assert len(city.houses) == 1500
    assert city.houses["address"].is_unique
    assert 50 <= city.houses["street"].nunique() <= 70
    sizes = city.houses.groupby("heat_node").size()
    assert sizes.min() >= 4 and sizes.max() <= 10
    assert city.weather["date"].iloc[0] == date(2025, 5, 1)


def test_topics():
    assert len(TOPICS) == 15
    assert sum(1 for t in TOPICS.values() if not t.inspectable) == 3
