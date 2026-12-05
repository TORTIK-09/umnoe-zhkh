"""Спека 5, пункт 13: карта области — границы округов, координаты домов, API карты."""
from __future__ import annotations

import json
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from domovoy.real import geomap as G
from tests.test_api import _source
from tests.test_portal import ADMIN, UA, login

INSPECTOR = ("inspektor3@anisim-site.ru", "worker123")
CITIZEN = ("user@anisim-site.ru", "user123")

pytestmark = pytest.mark.skipif(not G.available(), reason="геоданные области не собраны (scripts/build_geo.py)")


# ------------------------------------------------------------------ границы
def test_all_22_municipalities_have_outlines():
    reg = G.regions()
    names = {r["name"] for r in reg["items"]}
    known = {m["name"] for m in json.loads((G.GEO.parent / "municipalities.json").read_text(encoding="utf-8"))["items"]}
    assert len(names) == 22
    assert names == known                      # имена те же, что в данных обращений и в адресах почты
    assert reg["width"] == 1000 and 400 < reg["height"] < 700       # область вытянута с запада на восток
    for r in reg["items"]:
        x0, y0, x1, y1 = r["box"]
        assert 0 <= x0 < x1 <= reg["width"] and 0 <= y0 < y1 <= reg["height"]
        assert r["d"].startswith("M") and r["d"].endswith("Z")
        assert x0 <= r["cx"] <= x1 and y0 <= r["cy"] <= y1


def test_boundaries_file_is_small_enough_for_the_repository():
    assert (G.GEO / "municipalities.geojson").stat().st_size < 250 * 1024


def test_projection_keeps_geography():
    """Калининград западнее Черняховска и южнее Зеленоградска; проекция обратима."""
    pr = G.regions()["projection"]
    kgd, chern, zel = pr.xy(54.71, 20.51), pr.xy(54.63, 21.81), pr.xy(54.96, 20.48)
    assert kgd[0] < chern[0] and zel[1] < kgd[1]
    lat, lon = pr.latlon(*kgd)
    assert abs(lat - 54.71) < 1e-3 and abs(lon - 20.51) < 1e-3


# ------------------------------------------------------------------ ключи адреса
def test_street_and_number_keys():
    assert G.street_key("ул. Александра Невского") == G.street_key("Невского Александра")
    assert G.street_key("Каштановая Аллея") == G.street_key("Каштановая аллея")
    assert G.street_key("1-я Большая Окружная") == G.street_key("Большая Окружная 1-й")
    assert G.number_key("12 Б") == "12б"
    assert G.number_key("12", 1.0) == G.number_key("12 к1") == "12к1"
    assert G.number_parts("13;15") == ["13;15", "13", "15"]
    assert G.number_parts("12-14") == ["12-14", "12", "14"]
    assert G.number_parts("14-3") == ["14-3"]                    # это не диапазон, а корпус или квартира


# ------------------------------------------------------------------ где стоит дом
def test_house_is_found_in_its_municipality():
    lat, lon, kind, place, region = G.locate("Калининград", "Нансена", "73")
    assert kind == "house" and region == "Калининград"
    assert 54.6 < lat < 54.8 and 20.3 < lon < 20.7


def test_abbreviated_street_and_number_range():
    assert G.locate("Калининград", "Невского", "1")[2] == "house"            # «Александра Невского»
    assert G.locate("Калининград", "Мира", "49-51")[2] == "house"            # один дом на два номера


def test_unknown_street_goes_to_region_centre_and_is_marked():
    lat, lon, kind, place, region = G.locate("Калининград", "Такой Улицы Нет", "5")
    assert kind == "region" and region == "Калининград" and kind in G.APPROX
    item = next(r for r in G.regions()["items"] if r["name"] == "Калининград")
    x, y = G.regions()["projection"].xy(lat, lon)
    assert abs(x - item["cx"]) < 0.01 and abs(y - item["cy"]) < 0.01


def test_house_recorded_for_another_municipality_is_found_where_it_stands():
    """Округ в данных — ведомство, принявшее обращение. Точный адрес, который есть только в одном округе
    области, ставим туда, где дом стоит на самом деле."""
    assert G.locate("Зеленоградский округ", "Беланова", "95")[4] == "Калининград"
    assert G.locate("Не указан", "Нансена", "73")[2:] == ("house", "Калининград", "Калининград")
    assert G.locate("Не указан", "Такой Улицы Нет", "5") is None


# ------------------------------------------------------------------ API
HOUSES = [  # (округ, улица, номер) — первые дома учебной базы получают настоящие адреса
    ("Калининград", "Нансена", "73"), ("Калининград", "Мира", "49-51"), ("Калининград", "Такой Улицы Нет", "5"),
    ("Зеленоградский округ", "Беланова", "95"), ("Светлогорский округ", "Такой Улицы Нет", "1"),
]


@pytest.fixture
def real(tmp_path, monkeypatch):
    """Учебная база, переделанная в «настоящую»: округа области и несколько настоящих адресов."""
    src = _source()
    if src is None:
        pytest.skip("нет собранной базы data/apitest или data/test")
    shutil.copy(src / "domovoy.db", tmp_path / "domovoy.db")
    con = sqlite3.connect(tmp_path / "domovoy.db")
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('kind', '\"real\"')")
    con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('has_map', 'false')")
    ids = [r[0] for r in con.execute("SELECT house_id FROM houses ORDER BY house_id")]
    con.execute("UPDATE houses SET district = 'Гусевский округ', street = 'Такой Улицы Нет'")
    for hid, (mun, street, number) in zip(ids, HOUSES):
        con.execute("UPDATE houses SET district = ?, street = ?, number = ?, korpus = NULL WHERE house_id = ?",
                    (mun, street, number, hid))
    con.commit()
    con.close()
    monkeypatch.setenv("DOMOVOY_DEMO", "1")
    for k in ("DOMOVOY_ADMIN_EMAIL", "DOMOVOY_ADMIN_PASSWORD", "SMTP_PASSWORD", "SMTP_HOST", "DOMOVOY_ALLOWED_HOSTS"):
        monkeypatch.delenv(k, raising=False)
    return TestClient(create_app(tmp_path), headers=UA), ids


def test_meta_says_region_map(real):
    c, _ = real
    meta = c.get("/api/meta", headers=login(c, ADMIN)).json()
    assert meta["map_kind"] == "region" and meta["has_map"] is True


def test_regions_api(real):
    c, ids = real
    r = c.get("/api/real/map/regions", headers=login(c, ADMIN))
    assert r.status_code == 200, r.text
    d = r.json()
    assert len(d["regions"]) == 22 and "OpenStreetMap" in d["attribution"]
    assert d["home"] == []                                       # администратор видит всю область
    by = {x["name"]: x for x in d["regions"]}
    assert by["Калининград"]["houses"] == 4                      # три своих и дом, записанный за Зеленоградским округом
    assert by["Зеленоградский округ"]["houses"] == 0
    assert by["Гусевский округ"]["houses"] == len(ids) - len(HOUSES)
    assert all({"d", "cx", "cy", "box", "open_tasks", "risk_houses"} <= set(x) for x in d["regions"])
    cov = d["coverage"]
    assert cov["houses"] == cov["placed"] == len(ids) and cov["exact"] == 3
    assert cov["region"] == len(ids) - 3


def test_houses_api_marks_approximate_positions(real):
    c, ids = real
    h = login(c, ADMIN)
    r = c.get("/api/real/map/houses", params={"region": "Калининград"}, headers=h)
    assert r.status_code == 200, r.text
    hs = {x["house_id"]: x for x in r.json()["houses"]}
    assert set(hs) == set(ids[:4])
    exact, approx, moved = hs[ids[0]], hs[ids[2]], hs[ids[3]]
    assert exact["kind"] == "house" and "note" not in exact
    assert approx["kind"] == "region" and "приблизительное" in approx["note"]
    assert moved["kind"] == "house" and "Зеленоградский округ" in moved["note"]
    box = next(x for x in c.get("/api/real/map/regions", headers=h).json()["regions"] if x["name"] == "Калининград")["box"]
    for x in hs.values():
        assert box[0] - 1 <= x["x"] <= box[2] + 1 and box[1] - 1 <= x["y"] <= box[3] + 1
    assert (approx["x"], approx["y"]) != (exact["x"], exact["y"])
    assert len(c.get("/api/real/map/houses", headers=h).json()["houses"]) == len(ids)
    assert c.get("/api/real/map/houses", params={"region": "Нет такого"}, headers=h).status_code == 404


def test_inspector_opens_on_own_municipalities_and_citizen_is_refused(real):
    c, _ = real
    d = c.get("/api/real/map/regions", headers=login(c, INSPECTOR)).json()
    assert d["home"] == ["Зеленоградский округ", "Светлогорский округ"]
    assert c.get("/api/real/map/houses", params={"region": "Калининград"}, headers=login(c, INSPECTOR)).status_code == 200
    assert c.get("/api/real/map/regions", headers=login(c, CITIZEN)).status_code == 403
    assert c.get("/api/real/map/regions").status_code == 401


def test_new_house_gets_coordinates_without_restart(real, tmp_path):
    c, ids = real
    h = login(c, ADMIN)
    assert c.get("/api/real/map/regions", headers=h).json()["coverage"]["houses"] == len(ids)
    con = sqlite3.connect(tmp_path / "domovoy.db")
    con.execute("INSERT INTO houses (house_id, district, street, number, address) VALUES (?, 'Калининград', 'Невского', '1', 'ул. Невского, д. 1')",
                (max(ids) + 1,))
    con.commit()
    con.close()
    cov = c.get("/api/real/map/regions", headers=h).json()["coverage"]
    assert cov["houses"] == cov["placed"] == len(ids) + 1 and cov["exact"] == 4


def test_fictional_city_keeps_scheme_map(tmp_path, monkeypatch):
    src = _source()
    if src is None:
        pytest.skip("нет собранной базы data/apitest или data/test")
    shutil.copy(src / "domovoy.db", tmp_path / "domovoy.db")
    monkeypatch.setenv("DOMOVOY_DEMO", "1")
    c = TestClient(create_app(tmp_path), headers=UA)
    h = login(c, ADMIN)
    assert c.get("/api/meta", headers=h).json()["map_kind"] == "scheme"
    assert c.get("/api/real/map/regions", headers=h).status_code == 404
    assert c.get("/api/map/static", headers=h).status_code == 200
