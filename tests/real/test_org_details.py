import json
import sqlite3
from collections import Counter
from datetime import date, timedelta

import pytest

from domovoy.real.org_rating import build_rating
from domovoy.real.org_report import report_data


@pytest.fixture
def directory():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE r_appeals(appeal_id INTEGER PRIMARY KEY,house_id,person_id,voice_id,group_code,date,answer);
        CREATE TABLE r_groups(code,name,mkd);
        INSERT INTO r_groups VALUES ('roof','Кровля',1),('common','Уборка',1),('utility','Сети',0);
        CREATE TABLE o_orgs(org_id,type,name);
        INSERT INTO o_orgs VALUES (1,'uk','Первая'),(2,'uk','Вторая'),(3,'resource','Сети');
        CREATE TABLE o_house_org(house_id,org_id,date_from,date_to,confidence);
        CREATE TABLE r_houses(house_id,address);
        CREATE TABLE o_protocol_org(protocol_id,org_id);
        INSERT INTO o_protocol_org VALUES (1,1),(2,3);
        CREATE TABLE r_protocols(protocol_id,date,article,fine,paid,decision,org_raw);
        INSERT INTO r_protocols VALUES
          (1,'2026-01-03','19.5 ч.24',1000,400,'штраф','secret-protocol'),
          (2,'2026-01-07','19.5 ч.24',20,10,'штраф','secret-resource');
        INSERT INTO r_appeals VALUES
          (1,1,1,1,'roof','2026-01-04','secret-answer'),
          (2,1,2,2,'roof','2026-03-03',NULL),
          (3,1,3,3,'common','2026-04-04',NULL),
          (4,1,4,4,'utility','2026-05-17',NULL),
          (5,7,5,5,'roof','2026-03-01',NULL);
        CREATE TABLE house_daily(house_id,date,status_l);
        INSERT INTO house_daily VALUES (1,'2026-03-01','наблюдение'),(1,'2026-04-01','риск');
    """)
    db.executemany("INSERT INTO r_houses VALUES (?,?)", [(i, f"ул. Полевая, д. {i}") for i in range(1,13)])
    db.executemany("INSERT INTO o_house_org VALUES (?,?, '2025-01-01',NULL,1)",
                   [(i, 1 if i <= 6 else 2) for i in range(1,13)])
    db.execute("UPDATE o_house_org SET date_to='2026-04-01' WHERE house_id=1")
    db.execute("INSERT INTO o_house_org VALUES (1,2,'2026-04-01',NULL,1)")
    try:
        yield db
    finally:
        db.close()


def test_detail_projection_reconciles_portfolios_and_topics_on_every_date(directory):
    build_rating(directory)
    report = report_data(directory)
    d = report["details"]
    assert d["addresses"][1] == "ул. Полевая, д. 1"
    assert d["cases"] is None
    assert d["risk"] == {"2026-03-01": {1: "наблюдение"}, "2026-04-01": {1: "риск"}}
    assert d["protocols"] == {"1": [[1,"2026-01-03","19.5 ч.24","штраф",1000,400,"2026-01-03"]]}
    assert len(d["addresses"]) == 12
    assert "secret-" not in json.dumps(report)
    for s in report["snapshots"]:
        day = s["date"]
        for c in s["companies"]:
            houses = [h for h, begin, end in d["periods"][c["id"]] if begin <= day and (not end or day < end)]
            topics = d["topics"].get(day, {}).get(c["id"], {})
            assert len(houses) == c["values"]["houses"]
            assert sum(topics.values()) == c["values"]["complaints_total"]
            assert "utility" not in topics
            observed = d["risk"].get(day)
            if observed is None:
                assert c["values"]["risk_share"] is None
            else:
                flagged = sum(observed.get(h) in {"риск","системная"} for h in houses)
                assert c["values"]["risk_share"] == pytest.approx(flagged / len(houses))
    assert d["topics"]["2026-03-01"]["1"] == {"roof": 1}
    assert d["topics"]["2026-04-01"]["2"] == {"roof": 3}
    assert d["topics"]["2026-05-17"]["2"] == {"roof": 3, "common": 1}
    build_rating(directory)
    assert report_data(directory)["details"] == d


def test_case_needs_repeat_and_observable_answer(directory):
    directory.executescript("""
        CREATE TABLE a_cases(first_appeal_id,next_appeal_id,kind,evidence);
        CREATE TABLE a_outcomes(appeal_id,outcome,answer_date,answer_date_source);
        INSERT INTO a_cases VALUES (1,2,'returned','secret-quote'),(2,6,'broken_promise','secret-next'),
                                   (2,3,'returned','secret-wrong-topic');
        INSERT INTO r_appeals VALUES (6,1,6,6,'roof','2026-04-02',NULL);
        INSERT INTO a_outcomes VALUES (1,'done','2026-03-10','text'),(2,'promise','2026-03-15','estimate');
    """)
    build_rating(directory)
    cases = report_data(directory)["details"]["cases"]["1"]
    assert cases == [
        ["broken_promise","roof",2,6,"2026-03-03","2026-04-02","2026-05-17"],
        ["returned","roof",1,2,"2026-01-04","2026-03-03","2026-03-10"],
    ]


def test_reference_rank_uses_calendar_month_and_requires_both_places(directory):
    build_rating(directory)
    snapshots = {s["date"]: s for s in report_data(directory)["snapshots"]}
    assert snapshots["2026-03-01"]["referenceDate"] is None
    last = snapshots["2026-05-17"]
    assert last["referenceDate"] == "2026-02-01"
    old = {c["id"]: c["rank"] for c in snapshots[last["referenceDate"]]["companies"]}
    for c in last["companies"]:
        assert c["rankChange"] == old[c["id"]] - c["rank"]
    directory.execute("UPDATE o_house_org SET confidence=0.3 WHERE org_id=1 AND house_id IN (2,3)")
    build_rating(directory)
    card = next(c for c in report_data(directory)["snapshots"][-1]["companies"] if c["id"] == "1")
    assert card["rank"] is None and card["rankChange"] is None


def test_read_old_export_without_card_tables(directory):
    build_rating(directory)
    directory.execute("DROP TABLE o_card_sources")
    report = report_data(directory)
    assert report["details"] is None and report["snapshots"]


def test_appeal_references_match_window_and_portfolio_without_snapshot_copies(directory):
    directory.executescript("""
        INSERT INTO r_appeals VALUES (6,1,6,6,'roof','2025-01-01',NULL),
                                     (7,1,7,7,'roof','2025-01-02',NULL),
                                     (8,13,8,8,'roof','2026-03-01',NULL);
        INSERT INTO o_house_org VALUES (13,1,'2025-01-01',NULL,0.3);
        ALTER TABLE r_appeals ADD src_row INTEGER;
        UPDATE r_appeals SET src_row=1000+appeal_id;
    """)
    build_rating(directory)
    report = report_data(directory)
    data = report["details"]
    references = [row for rows in data["appeals"].values() for row in rows]
    assert sorted(row[1] for row in references) == [1,2,3,5,7]
    assert all(row[3] == 1000+row[1] for row in references)
    for snapshot in report["snapshots"]:
        day = snapshot["date"]
        start = (date.fromisoformat(day) - timedelta(days=364)).isoformat()
        for company in snapshot["companies"]:
            oid = company["id"]
            matching = Counter(group for h, begin, end in data["periods"].get(oid, [])
                               if begin <= day and (end is None or day < end)
                               for group, _, created, _ in data["appeals"].get(str(h), [])
                               if start <= created <= day)
            assert dict(matching) == data["topics"].get(day, {}).get(oid, {})
            assert matching.total() == company["values"]["complaints_total"]


def test_old_detail_export_retains_topics_when_references_are_missing(directory):
    build_rating(directory)
    assert all(row[3] is None for rows in report_data(directory)["details"]["appeals"].values() for row in rows)
    directory.execute("DROP TABLE o_card_appeals")
    data = report_data(directory)["details"]
    assert data["appeals"] is None
    assert data["topics"]["2026-05-17"]["2"] == {"roof": 3, "common": 1}
