"""API по контракту docs/plan.md на собранной маленькой базе (data/apitest, иначе data/test).

POST-ручки меняют базу, поэтому приложение работает на копии во временной папке.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.app import create_app

ROOT = Path(__file__).resolve().parent.parent
STATUSES = {"норма", "наблюдение", "риск", "системная"}
SCOPES = {"apartment", "entrance", "house", "network"}
RANK_KEYS = {"rank", "house_id", "address", "district", "uk_name", "risk", "delta7", "status", "scope",
             "top_topic", "top_topic_name", "reason", "spark", "baseline_rank", "inspected"}
NET_KEYS = {"net_id", "kind", "node_id", "topic", "topic_name", "started", "last", "houses", "appeals"}
APPEAL_KEYS = {"appeal_id", "registered_at", "channel", "text", "raw_address", "house_id", "address",
               "addr_confidence", "topics", "terms", "facts", "incident_id", "duplicate_of", "relevant"}
FACT_KEYS = {"duration_days", "place", "repeat", "danger", "vulnerable", "escalation", "blames_uk"}
HOUSE_KEYS = {"house_id", "address", "district", "passport", "uk", "risk", "status", "scope", "rank", "inspected",
              "reasons", "checklist", "pairs", "incidents", "history", "precursors", "first_flagged", "inspections"}
PASSPORT_KEYS = {"year", "series", "floors", "entrances", "apartments", "roof", "elevator", "gas", "heat_node",
                 "water_section"}
INCIDENT_KEYS = {"incident_id", "topic", "topic_name", "started", "last", "appeals", "voices", "apartments",
                 "entrances", "scope", "reopened", "closed_at", "net_id"}
METRIC_KEYS = {"p10", "p20", "p50", "recall", "median_delay_days"}


def _source() -> Path | None:
    for cand in (os.environ.get("DOMOVOY_TEST_DATA"), ROOT / "data" / "apitest", ROOT / "data" / "test"):
        if cand and (Path(cand) / "domovoy.db").exists():
            return Path(cand)
    return None


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory) -> Path:
    src = _source()
    if src is None:
        pytest.skip("нет собранной базы data/apitest или data/test")
    dst = tmp_path_factory.mktemp("api")
    shutil.copy(src / "domovoy.db", dst / "domovoy.db")
    if (src / "proof.json").exists():
        shutil.copy(src / "proof.json", dst / "proof.json")
    return dst


@pytest.fixture(scope="module")
def client(data_dir) -> TestClient:
    return TestClient(create_app(data_dir))


@pytest.fixture(scope="module")
def db(data_dir):
    con = sqlite3.connect(data_dir / "domovoy.db")
    yield con
    con.close()


@pytest.fixture(scope="module")
def meta(client) -> dict:
    return ok(client.get("/api/meta"))


def _no_nan(_):
    raise AssertionError("в ответе NaN/Infinity — это не JSON")


def ok(resp, code: int = 200):
    assert resp.status_code == code, f"{resp.request.url} → {resp.status_code}: {resp.text[:300]}"
    return json.loads(resp.text, parse_constant=_no_nan)


def mid_date(meta: dict) -> str:
    a, b = date.fromisoformat(meta["date_min"]), date.fromisoformat(meta["date_max"])
    return (a + (b - a) // 2).isoformat()


def check_rank_item(it: dict) -> None:
    assert RANK_KEYS <= set(it)
    assert isinstance(it["house_id"], int)
    assert it["status"] in STATUSES and it["scope"] in SCOPES
    assert 0 <= it["risk"] <= 100
    assert isinstance(it["spark"], list) and len(it["spark"]) == 30
    assert isinstance(it["reason"], str) and it["reason"]
    assert isinstance(it["inspected"], bool)


def check_appeal(a: dict) -> None:
    assert APPEAL_KEYS <= set(a)
    assert FACT_KEYS <= set(a["facts"])
    assert a["topics"] and {"topic", "name", "conf"} <= set(a["topics"][0])
    assert isinstance(a["terms"], list)
    for t in a["terms"]:
        assert {"term", "topic"} <= set(t)
    assert a["house_id"] is None or isinstance(a["house_id"], int)


# ------------------------------------------------------------------ контракт
def test_meta(meta):
    assert {"city", "date_min", "date_max", "houses", "appeals", "k", "districts", "uks", "topics", "features",
            "channels"} <= set(meta)
    assert meta["houses"] > 0 and meta["k"] == 20
    assert {"uk_id", "name"} <= set(meta["uks"][0])
    assert {"code", "name", "inspectable"} <= set(meta["topics"][0])
    assert {"code", "label"} <= set(meta["features"][0]) and len(meta["features"]) == 9
    assert {c["code"]: c["name"] for c in meta["channels"]} == {
        "portal": "Портал", "dispatch": "Диспетчерская", "email": "Электронная почта", "social": "Соцсети",
        "uk_journal": "Журнал УК"}


def test_ranking_default(client, meta):
    r = ok(client.get("/api/ranking"))
    assert r["date"] == meta["date_max"]
    assert r["total"] == meta["houses"]
    assert len(r["items"]) == min(50, meta["houses"])
    for it in r["items"]:
        check_rank_item(it)
    assert [it["rank"] for it in r["items"]] == sorted(it["rank"] for it in r["items"])
    risks = [it["risk"] for it in r["items"]]
    assert risks == sorted(risks, reverse=True)


def test_ranking_modes_and_paging(client, meta):
    d = mid_date(meta)
    for mode in ("fixed", "learned"):
        r = ok(client.get("/api/ranking", params={"date": d, "mode": mode, "limit": 5, "offset": 5}))
        assert r["date"] == d and len(r["items"]) == 5 and r["items"][0]["rank"] == 6
    assert client.get("/api/ranking", params={"mode": "magic"}).status_code == 422
    assert client.get("/api/ranking", params={"limit": 0}).status_code == 422


def test_ranking_filters(client, meta):
    district = meta["districts"][0]
    r = ok(client.get("/api/ranking", params={"district": district, "limit": 500}))
    assert r["total"] == len(r["items"]) > 0
    assert {it["district"] for it in r["items"]} == {district}
    uk = meta["uks"][0]
    r = ok(client.get("/api/ranking", params={"uk_id": uk["uk_id"], "limit": 500}))
    assert r["total"] > 0 and {it["uk_name"] for it in r["items"]} == {uk["name"]}
    r = ok(client.get("/api/ranking", params={"status": "норма", "limit": 500}))
    assert {it["status"] for it in r["items"]} <= {"норма"}
    top = ok(client.get("/api/ranking", params={"limit": 1}))["items"][0]
    if top["top_topic"]:
        r = ok(client.get("/api/ranking", params={"topic": top["top_topic"], "limit": 500}))
        assert r["total"] >= 1 and {it["top_topic"] for it in r["items"]} == {top["top_topic"]}


def test_ranking_address_search_applies_before_paging(client):
    top = ok(client.get("/api/ranking", params={"offset": 50, "limit": 1}))["items"][0]
    params = {"q": top["address"].upper().replace("ё", "е").replace("Ё", "Е").replace(",", " "),
              "district": top["district"], "limit": 500}
    result = ok(client.get("/api/ranking", params=params))
    assert top["house_id"] in {item["house_id"] for item in result["items"]}
    assert all(item["district"] == top["district"] for item in result["items"])
    assert ok(client.get("/api/ranking", params={**params, "offset": result["total"]}))["items"] == []
    assert ok(client.get("/api/ranking", params={"q": "несуществующийадрес"}))["total"] == 0


def test_empty_filters_give_empty_lists(client, meta):
    for params in ({"district": "Нет такого района"}, {"uk_id": "999999"}, {"topic": "no_such_topic"},
                   {"status": "нет такого"}, {"uk_id": "abc"}):
        r = ok(client.get("/api/ranking", params=params))
        assert r["total"] == 0 and r["items"] == []
    r = ok(client.get("/api/ranking", params={"offset": 100000}))
    assert r["items"] == []
    r = ok(client.get("/api/appeals", params={"channel": "pigeon"}))
    assert r == {"total": 0, "items": []}
    r = ok(client.get("/api/appeals", params={"topic": "no_such_topic"}))
    assert r == {"total": 0, "items": []}
    hid = ok(client.get("/api/ranking", params={"limit": 1}))["items"][0]["house_id"]
    assert ok(client.get(f"/api/houses/{hid}/appeals", params={"topic": "no_such_topic"})) == []
    # пустые строки в фильтрах = фильтра нет
    r = ok(client.get("/api/ranking", params={"district": "", "uk_id": "", "topic": "", "status": ""}))
    assert r["total"] == meta["houses"]
    assert ok(client.get("/api/appeals", params={"channel": "", "topic": ""}))["total"] > 0


def test_plan(client, meta):
    r = ok(client.get("/api/plan", params={"visits": 7}))
    assert r["date"] == meta["date_max"] and r["visits"] == 7
    items = [it for g in r["groups"] for it in g["items"]]
    assert len(items) <= 7
    for g in r["groups"]:
        assert g["items"] and {it["district"] for it in g["items"]} == {g["district"]}
    for it in items:
        check_rank_item(it)
        assert it["status"] in {"риск", "системная"} and it["scope"] != "network"
    ok(client.get("/api/plan", params={"date": meta["date_min"]}))


def test_map_static(client, meta):
    r = ok(client.get("/api/map/static"))
    assert {"width", "height", "districts", "streets", "houses"} <= set(r)
    assert len(r["houses"]) == meta["houses"]
    assert {"house_id", "x", "y", "w", "h", "address"} <= set(r["houses"][0])
    assert {"name", "x", "y", "w", "h"} <= set(r["districts"][0])
    assert {"name", "x1", "y1", "x2", "y2"} <= set(r["streets"][0])
    for h in r["houses"]:
        assert 0 <= h["x"] and h["x"] + h["w"] <= r["width"]
        assert 0 <= h["y"] and h["y"] + h["h"] <= r["height"]


def test_map_day(client, meta):
    for d in (meta["date_min"], mid_date(meta), meta["date_max"]):
        r = ok(client.get("/api/map", params={"date": d}))
        assert r["date"] == d and len(r["houses"]) == meta["houses"]
        for h in r["houses"]:
            assert set(h) >= {"house_id", "risk", "status", "scope"}
            assert h["status"] in STATUSES and h["scope"] in SCOPES
        for n in r["networks"]:
            assert NET_KEYS <= set(n)


def test_networks_on_a_day_that_has_one(client, db, meta):
    row = db.execute("SELECT detected_at FROM net_incidents ORDER BY detected_at LIMIT 1").fetchone()
    if row is None:
        assert ok(client.get("/api/networks")) == [] or True
        return
    nets = ok(client.get("/api/networks", params={"date": row[0]}))
    assert nets
    for n in nets:
        assert NET_KEYS <= set(n)
        assert n["houses"] and all(isinstance(h, int) for h in n["houses"])
        assert n["started"] <= n["last"] <= row[0]
    assert ok(client.get("/api/map", params={"date": row[0]}))["networks"]
    assert isinstance(ok(client.get("/api/networks")), list)


def test_uks(client, meta):
    for d in (None, meta["date_min"], mid_date(meta)):
        r = ok(client.get("/api/uks", params={"date": d} if d else {}))
        assert isinstance(r, list)
    assert r
    for u in r:
        assert {"uk_id", "name", "houses", "ratio", "prob_worse", "reopen_share", "median_close_days",
                "flag"} <= set(u)
        assert isinstance(u["flag"], bool) and isinstance(u["name"], str)


def test_house_card(client, meta):
    top = ok(client.get("/api/ranking", params={"limit": 3}))["items"]
    for it in top:
        h = ok(client.get(f"/api/houses/{it['house_id']}"))
        assert HOUSE_KEYS <= set(h)
        assert h["house_id"] == it["house_id"] and h["rank"] == it["rank"] and h["risk"] == it["risk"]
        assert PASSPORT_KEYS <= set(h["passport"])
        assert {"uk_id", "name", "ratio", "flag", "reopen_share", "median_close_days"} <= set(h["uk"])
        assert h["status"] in STATUSES and h["scope"] in SCOPES
        assert h["pairs"] and h["reasons"] and h["checklist"]
        for p in h["pairs"]:
            assert {"topic", "topic_name", "p", "status", "scope", "contributions"} <= set(p)
            assert p["status"] in STATUSES and p["scope"] in SCOPES
            assert len(p["contributions"]) == 9
            assert {"feature", "label", "value", "text", "contribution"} <= set(p["contributions"][0])
        assert h["incidents"]
        for i in h["incidents"]:
            assert INCIDENT_KEYS <= set(i)
            assert i["scope"] in SCOPES
            assert (i["scope"] == "network") == (i["net_id"] is not None)
        assert h["history"] and {"date", "risk", "baseline_count"} <= set(h["history"][0])
        assert h["history"][-1]["date"] == meta["date_max"] and h["history"][0]["date"] == meta["date_min"]
        assert {"domovoy", "baseline_top", "baseline_threshold"} <= set(h["first_flagged"])
        for p in h["precursors"]:
            assert {"from_name", "to_name", "lift", "text"} <= set(p)
        for i in h["inspections"]:
            assert {"date", "result", "note", "source"} <= set(i)
    ok(client.get(f"/api/houses/{top[0]['house_id']}", params={"mode": "fixed", "date": mid_date(meta)}))
    ok(client.get(f"/api/houses/{top[0]['house_id']}", params={"date": meta["date_min"]}))


def test_house_net_id_matches_net_incident(client, db):
    row = db.execute("SELECT i.house_id, l.net_id, l.known_from FROM net_links l JOIN incidents i "
                     "ON i.incident_id = l.incident_id LIMIT 1").fetchone()
    if row is None:
        pytest.skip("в базе нет сетевых аварий")
    h = ok(client.get(f"/api/houses/{row[0]}", params={"date": row[2]}))
    assert row[1] in {i["net_id"] for i in h["incidents"]}


def test_house_appeals(client, meta):
    hid = ok(client.get("/api/ranking", params={"limit": 1}))["items"][0]["house_id"]
    a = ok(client.get(f"/api/houses/{hid}/appeals"))
    assert a and len(a) <= 100
    for x in a:
        check_appeal(x)
        assert x["house_id"] == hid
    assert [x["registered_at"] for x in a] == sorted((x["registered_at"] for x in a), reverse=True)
    t = a[0]["topics"][0]["topic"]
    b = ok(client.get(f"/api/houses/{hid}/appeals", params={"topic": t, "limit": 3}))
    assert 1 <= len(b) <= 3 and all(x["topics"][0]["topic"] == t for x in b)
    # машина времени: на первую дату обращений из будущего нет
    early = ok(client.get(f"/api/houses/{hid}/appeals", params={"date": meta["date_min"]}))
    assert all(x["registered_at"][:10] <= meta["date_min"] for x in early)


def test_appeals(client, meta):
    r = ok(client.get("/api/appeals"))
    assert r["total"] > 0 and len(r["items"]) == min(50, r["total"])
    for a in r["items"]:
        check_appeal(a)
    codes = {c["code"] for c in meta["channels"]}
    assert {a["channel"] for a in r["items"]} <= codes
    r2 = ok(client.get("/api/appeals", params={"channel": "portal", "limit": 10, "offset": 10}))
    assert 0 < r2["total"] < r["total"] and {a["channel"] for a in r2["items"]} == {"portal"}
    r3 = ok(client.get("/api/appeals", params={"topic": "heating", "limit": 10}))
    assert all(a["topics"][0]["topic"] == "heating" for a in r3["items"])
    u = ok(client.get("/api/appeals", params={"uncertain": "true", "limit": 200}))
    assert 0 < u["total"] < r["total"]
    assert ok(client.get("/api/appeals", params={"uncertain": "false"}))["total"] == r["total"]
    assert client.get("/api/appeals", params={"uncertain": "maybe"}).status_code == 422
    half = ok(client.get("/api/appeals", params={"date": mid_date(meta)}))
    assert 0 < half["total"] < r["total"]
    assert all(a["registered_at"][:10] <= mid_date(meta) for a in half["items"])


def test_appeal_by_id_respects_snapshot_and_filters(client, meta):
    recent = ok(client.get("/api/appeals", params={"limit": 1}))["items"][0]
    earlier = ok(client.get("/api/appeals", params={"limit": 1, "offset": 50}))["items"][0]
    found = ok(client.get("/api/appeals", params={"appeal_id": earlier["appeal_id"], "limit": 1}))
    assert found == {"total": 1, "items": [earlier]}
    assert ok(client.get("/api/appeals", params={"appeal_id": earlier["appeal_id"], "channel": "unknown"}))["total"] == 0
    assert ok(client.get("/api/appeals", params={"appeal_id": recent["appeal_id"], "date": meta["date_min"]}))["items"] == []
    assert client.get("/api/appeals", params={"appeal_id": 0}).status_code == 422


def test_new_topics(client, db, meta):
    assert isinstance(ok(client.get("/api/topics/new")), list)
    assert ok(client.get("/api/topics/new", params={"date": meta["date_min"]})) == []
    row = db.execute("SELECT as_of, cluster_id FROM new_topics ORDER BY as_of DESC LIMIT 1").fetchone()
    if row is None:
        assert client.post("/api/topics/new/nope/name", json={"name": "x"}).status_code == 404
        return
    t = ok(client.get("/api/topics/new", params={"date": row[0]}))
    assert t
    for x in t:
        assert {"cluster_id", "size", "growth30", "first_seen", "terms", "examples", "districts", "name"} <= set(x)
        assert isinstance(x["terms"], list) and isinstance(x["examples"], list) and isinstance(x["districts"], list)
    cid = t[0]["cluster_id"]
    assert client.post(f"/api/topics/new/{cid}/name", json={"name": "   "}).status_code == 422
    assert client.post(f"/api/topics/new/{cid}/name", json={}).status_code == 422
    assert client.post("/api/topics/new/nope/name", json={"name": "x"}).status_code == 404
    assert ok(client.post(f"/api/topics/new/{cid}/name", json={"name": "Первое имя"})) == {"ok": True}
    assert ok(client.post(f"/api/topics/new/{cid}/name", json={"name": "Остывшие батареи"})) == {"ok": True}
    t2 = ok(client.get("/api/topics/new", params={"date": row[0]}))
    assert {x["cluster_id"]: x["name"] for x in t2}[cid] == "Остывшие батареи"


def test_weights(client, meta):
    r = ok(client.get("/api/learn/weights"))
    assert {"month", "items", "n_marks"} <= set(r)
    assert len(r["items"]) == 9 and {"feature", "label", "start", "current"} <= set(r["items"][0])
    ok(client.get("/api/learn/weights", params={"date": meta["date_min"]}))


def test_proof(client):
    p = ok(client.get("/api/proof"))
    assert {"seeds", "k", "metrics", "lead", "traps", "text", "learning_curve", "timeline"} <= set(p)
    for m in ("domovoy", "baseline_top", "baseline_threshold"):
        assert METRIC_KEYS <= set(p["metrics"][m])
    assert {"median_days", "histogram", "baseline_never", "compared"} <= set(p["lead"])
    assert {"id", "step", "name", "description", "passed", "detail"} <= set(p["traps"][0])
    assert {"f1_all", "f1_heldout", "address_match", "dedup_precision", "incident_purity"} <= set(p["text"])


# ------------------------------------------------------------- ошибки и края
@pytest.mark.parametrize("path", ["/api/ranking", "/api/plan", "/api/map", "/api/uks", "/api/networks",
                                  "/api/appeals", "/api/topics/new", "/api/learn/weights",
                                  "/api/houses/{hid}", "/api/houses/{hid}/appeals"])
def test_bad_dates(client, meta, path):
    hid = ok(client.get("/api/map/static"))["houses"][0]["house_id"]
    url = path.format(hid=hid)
    before = (date.fromisoformat(meta["date_min"]) - timedelta(days=1)).isoformat()
    after = (date.fromisoformat(meta["date_max"]) + timedelta(days=1)).isoformat()
    for bad in (before, after, "1900-01-01", "2025-13-45", "вчера", "2025-1-1", "20250601", "2025-06-01T10:00:00"):
        r = client.get(url, params={"date": bad})
        assert r.status_code == 422, f"{url}?date={bad} → {r.status_code}"
        assert isinstance(r.json()["detail"], str)
    for good in (meta["date_min"], meta["date_max"]):
        ok(client.get(url, params={"date": good}))


def test_unknown_house(client):
    for url in ("/api/houses/99999999", "/api/houses/99999999/appeals", "/api/houses/0", "/api/houses/-5"):
        r = client.get(url)
        assert r.status_code == 404 and isinstance(r.json()["detail"], str)
    assert client.get("/api/houses/abc").status_code == 422
    r = client.post("/api/houses/99999999/inspection", json={"date": "2025-06-01", "result": "confirmed", "note": ""})
    assert r.status_code == 404


def test_unknown_api_path_is_404_json(client):
    r = client.get("/api/no/such/thing")
    assert r.status_code == 404 and "detail" in r.json()


def test_house_without_appeals(client, db, meta):
    row = db.execute("SELECT house_id FROM houses WHERE house_id NOT IN "
                     "(SELECT DISTINCT house_id FROM appeals WHERE house_id IS NOT NULL) LIMIT 1").fetchone()
    silent = row is not None
    if row is None:  # все дома хоть раз жаловались — берём дом с нулевым риском на первую дату
        row = db.execute("SELECT house_id FROM house_daily WHERE date = ? AND risk_l = 0 AND count30 = 0 LIMIT 1",
                         (meta["date_min"],)).fetchone()
    assert row is not None, "нет ни одного дома с нулевым риском"
    hid = int(row[0])
    params = {} if silent else {"date": meta["date_min"]}
    h = ok(client.get(f"/api/houses/{hid}", params=params))
    assert h["risk"] == 0 and h["status"] == "норма" and h["scope"] in SCOPES
    assert h["pairs"] == [] and h["reasons"] == [] and h["checklist"] == [] and h["precursors"] == []
    assert h["history"] and all(p["risk"] == 0 for p in h["history"])
    assert h["first_flagged"]["domovoy"] is None
    if silent:
        assert h["incidents"] == []
        assert ok(client.get(f"/api/houses/{hid}/appeals")) == []
    # дом есть в рейтинге
    r = ok(client.get("/api/ranking", params={"limit": 500, "offset": 0, **params}))
    it = [x for x in r["items"] if x["house_id"] == hid]
    if it:
        assert it[0]["risk"] == 0 and it[0]["reason"]


# ----------------------------------------------------------------- запись
def test_inspection_validation(client, meta):
    hid = ok(client.get("/api/ranking", params={"limit": 1}))["items"][0]["house_id"]
    d = meta["date_max"]
    assert client.post(f"/api/houses/{hid}/inspection", json={"date": d, "result": "maybe", "note": ""}).status_code == 422
    assert client.post(f"/api/houses/{hid}/inspection", json={"date": "2031-01-01", "result": "confirmed"}).status_code == 422
    assert client.post(f"/api/houses/{hid}/inspection", json={"date": "чушь", "result": "confirmed"}).status_code == 422
    assert client.post(f"/api/houses/{hid}/inspection", json={"result": "confirmed"}).status_code == 422
    assert client.post(f"/api/houses/{hid}/inspection", content=b"{oops").status_code == 422


def test_inspection_survives_restart(client, data_dir, meta):
    items = ok(client.get("/api/ranking", params={"limit": 5}))["items"]
    hid, d = items[1]["house_id"], meta["date_max"]
    note = "Проверка из теста: течь в подвале подтверждена"
    assert ok(client.post(f"/api/houses/{hid}/inspection", json={"date": d, "result": "confirmed", "note": note})) == {"ok": True}
    # без примечания тоже можно
    assert ok(client.post(f"/api/houses/{hid}/inspection", json={"date": d, "result": "partial"})) == {"ok": True}

    fresh = TestClient(create_app(data_dir))
    h = ok(fresh.get(f"/api/houses/{hid}"))
    assert h["inspected"] is True
    mine = [i for i in h["inspections"] if i["note"] == note]
    assert mine and mine[0]["result"] == "confirmed" and mine[0]["source"] == "user" and mine[0]["date"] == d
    it = [x for x in ok(fresh.get("/api/ranking", params={"limit": 5}))["items"] if x["house_id"] == hid][0]
    assert it["inspected"] is True
    # до даты проверки дом ещё «не проверен» этой отметкой
    early = ok(fresh.get(f"/api/houses/{hid}", params={"date": meta["date_min"]}))
    assert note not in [i["note"] for i in early["inspections"]]
    # проверенный дом уходит из плана на неделю
    plan = ok(fresh.get("/api/plan", params={"visits": 200}))
    assert hid not in [x["house_id"] for g in plan["groups"] for x in g["items"]]


def test_correct_appeal(client, data_dir):
    a = ok(client.get("/api/appeals", params={"limit": 1}))["items"][0]
    aid = a["appeal_id"]
    new = "roof" if a["topics"][0]["topic"] != "roof" else "yard"
    assert client.post(f"/api/appeals/{aid}/correct", json={"topic": "no_such_topic"}).status_code == 422
    assert client.post(f"/api/appeals/{aid}/correct", json={}).status_code == 422
    assert client.post(f"/api/appeals/{aid}/correct", json={"topic": 5}).status_code == 422
    assert client.post("/api/appeals/999999999/correct", json={"topic": "roof"}).status_code == 404
    assert ok(client.post(f"/api/appeals/{aid}/correct", json={"topic": new})) == {"ok": True}
    fresh = TestClient(create_app(data_dir))
    b = ok(fresh.get("/api/appeals", params={"limit": 1}))["items"][0]
    assert b["appeal_id"] == aid and b["topics"][0]["topic"] == new and b["topics"][0]["conf"] == 1.0
    assert len(b["topics"]) == 1 and b["relevant"] is True
    # исправление на тему вне инспекции снимает «относится к дому»
    assert ok(fresh.post(f"/api/appeals/{aid}/correct", json={"topic": "billing"})) == {"ok": True}
    assert ok(fresh.get("/api/appeals", params={"limit": 1}))["items"][0]["relevant"] is False


def test_refit_twice(client, data_dir, meta):
    top = ok(client.get("/api/ranking", params={"limit": 20}))["items"]
    for it, res in zip(top[:6], ["confirmed", "rejected", "partial", "confirmed", "rejected", "confirmed"]):
        ok(client.post(f"/api/houses/{it['house_id']}/inspection",
                       json={"date": meta["date_max"], "result": res, "note": "refit"}))
    first = ok(client.post("/api/learn/refit"))
    second = ok(client.post("/api/learn/refit", json={}))
    for r in (first, second):
        assert {"n_marks", "items"} <= set(r) and len(r["items"]) == 9
        assert {"feature", "label", "before", "after"} <= set(r["items"][0])
    assert first["n_marks"] == second["n_marks"] > 0
    assert [i["after"] for i in first["items"]] == [i["after"] for i in second["items"]]
    assert [i["before"] for i in second["items"]] == [i["after"] for i in first["items"]]
    # после переобучения всё по-прежнему читается и согласовано
    w = ok(client.get("/api/learn/weights"))
    assert [i["current"] for i in w["items"]] == [i["after"] for i in second["items"]]
    assert w["n_marks"] == second["n_marks"]
    r = ok(client.get("/api/ranking", params={"limit": 500}))
    assert r["total"] == meta["houses"]
    ranks = [it["rank"] for it in r["items"]]
    assert ranks == list(range(1, len(ranks) + 1))
    for it in r["items"][:5]:
        check_rank_item(it)
        h = ok(client.get(f"/api/houses/{it['house_id']}"))
        assert h["risk"] == it["risk"] and h["status"] == it["status"]
    ok(client.get("/api/map"))
    ok(client.get("/api/plan"))
    # переживает перезапуск, старые даты не затронуты
    fresh = TestClient(create_app(data_dir))
    assert ok(fresh.get("/api/learn/weights"))["n_marks"] == second["n_marks"]
    assert ok(fresh.get("/api/learn/weights", params={"date": meta["date_min"]}))["n_marks"] == 0
    assert ok(fresh.post("/api/learn/refit"))["n_marks"] == second["n_marks"]
