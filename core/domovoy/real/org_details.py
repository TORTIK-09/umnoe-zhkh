"""Small, text-free source projections for the standalone company cards."""
import csv
from collections import defaultdict
from pathlib import Path

import pandas as pd

from .orgs import columns


def build_details(db, appeals, relations, days):
    """Refresh inside the rating transaction, with the same eligible houses and dates."""
    schemas = {
        "o_card_reviews": "appeal_id INTEGER PRIMARY KEY, reason TEXT",
        "o_card_results": "date TEXT, appeal_id INTEGER, status TEXT, basis TEXT, PRIMARY KEY(date,appeal_id)",
        "o_card_sources": "cases INTEGER",
        "o_card_houses": "house_id INTEGER PRIMARY KEY, address TEXT",
        "o_card_risk": "date TEXT, house_id INTEGER, status TEXT, PRIMARY KEY(date,house_id)",
        "o_card_groups": "code TEXT PRIMARY KEY, name TEXT",
        "o_card_topics": "date TEXT, org_id INTEGER, group_code TEXT, complaints INTEGER, PRIMARY KEY(date,org_id,group_code)",
        "o_card_appeals": "appeal_id INTEGER PRIMARY KEY, house_id INTEGER, group_code TEXT, date TEXT, src_row INTEGER",
        "o_card_protocols": "protocol_id INTEGER PRIMARY KEY, org_id INTEGER, date TEXT, article TEXT, decision TEXT, fine REAL, paid REAL",
        "o_card_cases": "house_id INTEGER, kind TEXT, group_code TEXT, first_id INTEGER, next_id INTEGER, first_day TEXT, next_day TEXT, visible_from TEXT",
    }
    for table, fields in schemas.items():
        db.execute(f"CREATE TABLE IF NOT EXISTS {table} ({fields})")
        db.execute(f"DELETE FROM {table}")

    if {"house_id", "address"} <= columns(db, "r_houses"):
        db.execute("""
            INSERT INTO o_card_houses SELECT house_id,address FROM r_houses
            WHERE house_id IN (SELECT house_id FROM o_house_org WHERE confidence>=0.6)
        """)
    names = "name" if "name" in columns(db, "r_groups") else "code"
    db.execute(f"INSERT INTO o_card_groups SELECT code,{names} FROM r_groups WHERE mkd=1")
    if "visible_from" not in columns(db, "o_card_protocols"):
        db.execute("ALTER TABLE o_card_protocols ADD visible_from TEXT")
    dated_org = "visible_from" in columns(db, "o_protocol_visibility")
    db.execute(f"""
        INSERT INTO o_card_protocols
        SELECT p.protocol_id,l.org_id,date(p.date),p.article,p.decision,p.fine,p.paid,
               {"v.visible_from" if dated_org else "date(p.date)"}
        FROM r_protocols p JOIN o_protocol_org l USING(protocol_id) JOIN o_orgs o USING(org_id)
        {"JOIN o_protocol_visibility v USING(protocol_id)" if dated_org else ""}
        WHERE o.type='uk'
    """)

    risk = {"house_id", "status_l", "date"} <= columns(db, "house_daily")
    relevant = appeals.loc[appeals.mkd.eq(1) & appeals.house_id.notna(), ["appeal_id", "date", "group_code", "house_id"]]
    counted_ids = set()
    for day in days:
        date_key = str(day.date())
        owners = relations[(relations.date_from <= day) & (relations.date_to.isna() | (relations.date_to > day))]
        window = relevant[relevant.date.between(day - pd.Timedelta(days=364), day)]
        assigned = window.merge(owners[["house_id", "org_id"]], on="house_id")
        counted_ids.update(assigned.appeal_id)
        counts = assigned.groupby(["org_id", "group_code"]).size()
        db.executemany("INSERT INTO o_card_topics VALUES (?,?,?,?)", (
            (date_key, int(org), code, int(count)) for (org, code), count in counts.items()))
        if risk:
            db.execute("""
                INSERT INTO o_card_risk SELECT d.date,d.house_id,d.status_l FROM house_daily d
                JOIN o_house_org h ON h.house_id=d.house_id
                    AND h.confidence>=0.6 AND h.date_from<=d.date AND (h.date_to IS NULL OR h.date_to>d.date)
                WHERE d.date=? AND d.status_l IS NOT NULL
            """, [date_key])

    src_row = "CAST(src_row AS INTEGER)" if "src_row" in columns(db, "r_appeals") else "NULL"
    records = db.execute(f"SELECT appeal_id,house_id,group_code,date(date),{src_row} FROM r_appeals")
    db.executemany("INSERT INTO o_card_appeals VALUES (?,?,?,?,?)", (row for row in records if row[0] in counted_ids))

    # Publish only the short audit note whose exact source pair matched during scoring.
    with Path(__file__).with_name("complaint_review.csv").open(encoding="utf-8") as file:
        reasons = {row["sha256"]: row["reason"] for row in csv.DictReader(file)}
    reviewed = appeals.loc[appeals.appeal_id.isin(counted_ids) & appeals.review_key.notna(), ["appeal_id", "review_key"]]
    db.executemany("INSERT INTO o_card_reviews VALUES (?,?)", (
        (int(uid), reasons[key]) for uid, key in reviewed.itertuples(index=False) if key in reasons))

    has_cases = {"first_appeal_id", "next_appeal_id", "kind"} <= columns(db, "a_cases")
    db.execute("INSERT INTO o_card_sources VALUES (?)", [int(has_cases)])
    if not has_cases or not len(days):
        return
    dated = {"appeal_id", "answer_date", "answer_date_source"} <= columns(db, "a_outcomes")
    # An estimated answer date cannot prove the answer was already visible in a past snapshot.
    answer_seen = ("CASE WHEN o.answer_date_source='text' AND date(o.answer_date)>=date(a.date) THEN date(o.answer_date) ELSE ? END"
                   if dated else "?")
    last = str(days[-1].date())
    db.execute(f"""
        INSERT INTO o_card_cases
        SELECT DISTINCT a.house_id,c.kind,a.group_code,a.appeal_id,b.appeal_id,date(a.date),date(b.date),
               max(date(a.date),date(b.date),{answer_seen})
        FROM a_cases c JOIN r_appeals a ON a.appeal_id=c.first_appeal_id
        JOIN r_appeals b ON b.appeal_id=c.next_appeal_id
        JOIN r_groups g ON g.code=a.group_code AND g.mkd=1
        {"LEFT JOIN a_outcomes o ON o.appeal_id=a.appeal_id" if dated else ""}
        WHERE c.kind IN ('broken_promise','returned')
          AND a.house_id=b.house_id AND a.group_code=b.group_code AND b.date>=a.date AND b.appeal_id<>a.appeal_id
          AND a.house_id IN (SELECT house_id FROM o_house_org WHERE confidence>=0.6)
    """, [last])


def _group_rows(db, sql):
    result = defaultdict(list)
    for key, *record in db.execute(sql):
        result[str(key)].append(record)
    return dict(result)


def read_details(db):
    """Return one copy per address, protocol and case across the report's snapshots."""
    if not columns(db, "o_card_sources"):
        return None
    topics = defaultdict(dict)
    for day, org, code, count in db.execute("SELECT date,org_id,group_code,complaints FROM o_card_topics"):
        topics[day].setdefault(str(org), {})[code] = count
    risk = defaultdict(dict)
    for day, house, status in db.execute("SELECT date,house_id,status FROM o_card_risk"):
        risk[day][house] = status
    results = None
    if columns(db, "o_card_results"):
        results = defaultdict(dict)
        for day, uid, status, basis in db.execute("SELECT date,appeal_id,status,basis FROM o_card_results"):
            results[day][uid] = [status, basis]
    protocol_visibility = "visible_from" if "visible_from" in columns(db, "o_card_protocols") else "date"
    return dict(
        addresses=dict(db.execute("SELECT house_id,address FROM o_card_houses")),
        periods=_group_rows(db, "SELECT org_id,house_id,date_from,date_to FROM o_house_org "
                                "WHERE confidence>=0.6 ORDER BY house_id,date_from"),
        risk=dict(risk), results=results,
        riskDates=[day for day, in db.execute("SELECT DISTINCT date FROM o_rating WHERE risk_share IS NOT NULL ORDER BY date")]
                  if "risk_share" in columns(db, "o_rating") else None,
        reviews=(dict(db.execute("SELECT appeal_id,reason FROM o_card_reviews")) if columns(db, "o_card_reviews") else None),
        groups=dict(db.execute("SELECT code,name FROM o_card_groups")), topics=dict(topics),
        appeals=(_group_rows(db, "SELECT house_id,group_code,appeal_id,date,src_row FROM o_card_appeals ORDER BY date DESC,appeal_id")
                 if columns(db, "o_card_appeals") else None),
        protocols=_group_rows(db, f"SELECT org_id,protocol_id,date,article,decision,fine,paid,{protocol_visibility} FROM o_card_protocols "
                                  "ORDER BY date DESC,protocol_id"),
        cases=(_group_rows(db, "SELECT house_id,kind,group_code,first_id,next_id,first_day,next_day,visible_from "
                               "FROM o_card_cases ORDER BY next_day DESC,first_id,next_id")
               if db.execute("SELECT cases FROM o_card_sources").fetchone()[0] else None),
    )
