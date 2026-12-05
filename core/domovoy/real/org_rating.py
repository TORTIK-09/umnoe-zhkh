"""Областной рейтинг УК по наблюдаемому портфелю домов на дату среза."""
from __future__ import annotations

import json
import sqlite3

import numpy as np
import pandas as pd

from ..config import STATUS_FLAGGED
from .base import SERIAL_PER_YEAR
from .orgs import columns
from .org_details import build_details
from .org_quality import verified_audit
from .complaint_results import complaint_status, evidence_key, reply_context, reviewed_outcomes

GROUPS = (
    (0.4, ("voices_per_house", "repeat_share", "urgent_share")),
    (0.3, ("unfulfilled_share", "broken_share", "risk_share")),
    (0.3, ("orders_per_house", "repeat_orders")),
)
PRIOR_HOUSES = 5
UNKNOWN_CONTEXT = ("no_answer", "planned", "routed", "attachment", "other")
COMPLAINT_COUNTS = ("complaints_total", "complaints_done", "complaints_unfulfilled", "complaints_refused", "complaints_unknown",
                    *("complaints_" + key for key in UNKNOWN_CONTEXT), "complaints_reviewed")
MEASURES = ("houses", "voices_per_house", "repeat_share", "urgent_share", "broken_share", "risk_share",
            "protocols", "protocols_14_1_3", "protocols_14_1_3_part2", "protocols_14_1_3_part3",
            "repeat_orders", "orders_issued", "orders_per_house", "fines", "paid_share", "dismissed_share",
            "unfulfilled_share", *COMPLAINT_COUNTS)


def inspector_orders(db):
    """Use each inspector's recorded outcome and the house's manager on that day."""
    if not {"event_id", "task_id", "day", "actor_id", "source", "kind"} <= columns(db, "t_events"):
        return None
    if not {"task_id", "house_id", "out_of_scope"} <= columns(db, "t_tasks"):
        return None
    return pd.read_sql_query("""
        SELECT e.day AS date, min(h.org_id) AS org_id
        FROM t_events e JOIN t_tasks t USING(task_id)
        JOIN o_house_org h ON h.house_id=t.house_id AND h.confidence>=0.6
            AND h.date_from<=e.day AND (h.date_to IS NULL OR e.day<h.date_to)
        JOIN o_orgs o ON o.org_id=h.org_id AND o.type='uk'
        WHERE e.kind='not_solved' AND e.source='manual' AND e.actor_id IS NOT NULL
          AND t.out_of_scope=0 AND date(e.day)=e.day
        GROUP BY e.event_id HAVING count(DISTINCT h.org_id)=1
    """, db, parse_dates=["date"])


def apply_order_metrics(frame, day, orders):
    if orders is None:
        frame["orders_issued"] = frame["orders_per_house"] = np.nan
        return
    start = day - pd.Timedelta(days=364)
    counts = orders.loc[orders.date.between(start, day), "org_id"].value_counts()
    frame["orders_issued"] = counts.reindex(frame.index, fill_value=0)
    frame["orders_per_house"] = frame.orders_issued / frame.houses.replace(0, np.nan)


def _read_inputs(db, orders):
    urgency = "urgency" in columns(db, "q_urgency")
    fields = columns(db, "r_appeals")
    answer = "a.answer" if "answer" in fields else "NULL"
    description = "a.description" if "description" in fields else "NULL"
    a = pd.read_sql_query("SELECT a.appeal_id,a.house_id,a.person_id,a.voice_id,a.group_code,a.date,"
                          f"g.mkd,{answer} AS reply,{description} AS request_text," + ("q.urgency" if urgency else "NULL AS urgency") +
                          " FROM r_appeals a LEFT JOIN r_groups g ON a.group_code=g.code " +
                          ("LEFT JOIN q_urgency q ON q.appeal_id=a.appeal_id" if urgency else ""),
                          db, parse_dates=["date"]).sort_values(["date", "appeal_id"])
    # Считаем статус по ответу только на дату его доступности. В заявлении учитываем
    # лишь явно упомянутый отказ: сама жалоба не доказывает результат будущих работ.
    relations = pd.read_sql_query("SELECT h.* FROM o_house_org h JOIN o_orgs o USING(org_id) "
                                  "WHERE o.type='uk' AND h.confidence >= 0.6", db,
                                  parse_dates=["date_from", "date_to"])
    # Исход нужен только для домов, которые хотя бы на одну дату могут входить в портфель.
    # Полная история обращений остаётся для голосов, серийности и областных счётчиков.
    relevant = a.mkd.eq(1) & a.house_id.isin(relations.house_id)
    review = reviewed_outcomes()
    a["text_status"] = "unknown"
    a["review_status"] = None
    a["review_key"] = None
    a["request_refusal"] = False
    a["reply_context"] = a.loc[relevant, "reply"].map(reply_context)
    pairs = a.loc[relevant, ["request_text", "reply"]]
    if not pairs.empty:
        results = []
        for request, reply in pairs.itertuples(index=False):
            key = evidence_key(request, reply)
            manual = review.get(key)
            early = complaint_status(request, None)
            final = manual if manual is not None else (
                complaint_status(request, reply) if isinstance(reply, str) and reply.strip() else early)
            results.append((final, manual, key if manual is not None else None, early == "refused"))
        a.loc[relevant, ["text_status", "review_status", "review_key", "request_refusal"]] = pd.DataFrame(
            results, index=pairs.index, columns=["text_status", "review_status", "review_key", "request_refusal"])
    a = a.drop(columns=["reply", "request_text"])
    # Первое наблюдаемое достижение порога. Флаг r_persons.serial смотрит на всю историю.
    earlier = a.groupby("person_id").date.shift(SERIAL_PER_YEAR - 1)
    since = a.loc[(a.date - earlier).dt.days.le(365)].groupby("person_id").date.min()
    a["serial_since"] = a.person_id.map(since) if not since.empty else pd.NaT
    a["voice_start"] = a.groupby("voice_id").date.transform("min")
    has_visibility = "visible_from" in columns(db, "o_protocol_visibility")
    visibility = "v.visible_from" if has_visibility else "p.date"
    join_visibility = "LEFT JOIN o_protocol_visibility v USING(protocol_id)" if has_visibility else ""
    p = pd.read_sql_query(f"SELECT l.org_id,p.*,{visibility} AS org_visible_from FROM r_protocols p "
                          f"LEFT JOIN o_protocol_org l USING(protocol_id) {join_visibility}",
                          db, parse_dates=["date", "org_visible_from"])
    for amount in ("fine", "paid"):
        p[amount] = pd.to_numeric(p[amount], errors="coerce")
    last_order = orders.date.max() if orders is not None else pd.NaT
    latest = max((d for d in (a.date.max(), p.date.max(), last_order) if pd.notna(d)), default=pd.NaT)
    ids = pd.Index([r[0] for r in db.execute("SELECT org_id FROM o_orgs WHERE type='uk'")], name="org_id")
    answers = None
    outcome_fields = columns(db, "a_outcomes")
    if {"appeal_id", "outcome", "answer_date", "answer_date_source"} <= outcome_fields:
        all_codes = "outcomes_all" if "outcomes_all" in outcome_fields else "NULL"
        answers = pd.read_sql_query(
            f"SELECT appeal_id,outcome,{all_codes} AS outcomes_all,answer_date,answer_date_source FROM a_outcomes",
            db, parse_dates=["answer_date"])
        answers["structured_refusal"] = answers.outcome.eq("refusal") | answers.outcomes_all.fillna("").astype(str).str.contains(r"\brefusal\b")
    if {"kind", "first_appeal_id", "next_appeal_id"} <= columns(db, "a_cases"):
        if answers is None:
            # a_cases может уже существовать, даже если исходы ещё не импортированы.
            answers = a[["appeal_id"]].assign(outcome=np.where(a.reply_context.eq("no_answer"), "empty", "observed"),
                                              answer_date=pd.NaT, answer_date_source=None, structured_refusal=False)
        failures = pd.read_sql_query(
            "SELECT c.first_appeal_id AS appeal_id,min(b.date) AS failure_seen FROM a_cases c "
            "JOIN r_appeals a ON a.appeal_id=c.first_appeal_id JOIN r_appeals b ON b.appeal_id=c.next_appeal_id "
            "WHERE c.kind IN ('broken_promise','returned') AND b.house_id=a.house_id "
            "AND b.group_code=a.group_code AND b.date>=a.date AND b.appeal_id<>a.appeal_id GROUP BY c.first_appeal_id",
            db, parse_dates=["failure_seen"])
        answers = answers.merge(failures, how="left", on="appeal_id", validate="one_to_one")
    return a, p, relations, ids, latest, answers


def _complaints(result, sub, answers, day, latest):
    observed = sub[["appeal_id", "org_id", "date", "text_status", "request_refusal", "review_status", "reply_context"]].copy()
    visible = pd.Series(day == latest, index=observed.index)
    if answers is not None:
        observed = observed.merge(answers, on="appeal_id", how="left", validate="one_to_one")
        dated = observed.answer_date_source.eq("text") & observed.answer_date.ge(observed.date)
        visible = (dated & observed.answer_date.le(day)) | (~dated & (day == latest))
    status = observed.text_status.where(visible, "unknown")
    reviewed = visible & observed.review_status.notna()
    status.loc[reviewed] = observed.loc[reviewed, "review_status"]
    result["complaints_reviewed"] = reviewed.groupby(observed.org_id).sum().reindex(result.index, fill_value=0)
    basis = pd.Series("rules", index=observed.index).mask(reviewed, "review")
    refusal = (~visible & observed.request_refusal) | status.eq("refused")
    if answers is not None:
        refusal |= visible & ~reviewed & observed.structured_refusal.eq(True)
        status.loc[visible & ~reviewed & observed.outcome.eq("done") & status.eq("unknown")] = "done"
        if "failure_seen" in observed:
            eligible_cases = visible & observed.outcome.notna() & observed.outcome.ne("empty") & ~refusal
            failed = observed.failure_seen.le(day)
            status.loc[eligible_cases & failed] = "unfulfilled"
            basis.loc[eligible_cases & failed] = "repeat"
            result["broken_share"] = failed[eligible_cases].groupby(observed.org_id[eligible_cases]).mean()
    status.loc[refusal] = "refused"
    result["complaints_total"] = observed.groupby("org_id").size().reindex(result.index, fill_value=0)
    for code in ("done", "unfulfilled", "refused", "unknown"):
        counts = status.eq(code).groupby(observed.org_id).sum()
        result["complaints_" + code] = counts.reindex(result.index, fill_value=0)
    if day == latest:
        unknown = observed[status.eq("unknown")]
        for reason in UNKNOWN_CONTEXT:
            counts = unknown.reply_context.eq(reason).groupby(unknown.org_id).sum()
            result["complaints_" + reason] = counts.reindex(result.index, fill_value=0)
    resolved = result.complaints_done + result.complaints_unfulfilled
    result["unfulfilled_share"] = result.complaints_unfulfilled / resolved.replace(0, np.nan)
    shown = reviewed | status.ne("unknown")
    return zip(observed.appeal_id[shown], status[shown], basis[shown])


def _snapshot(db, inputs, day, orders):
    a, p, relations, ids, latest, answers = inputs
    start = day - pd.Timedelta(days=364)
    active = relations[(relations.date_from <= day) & (relations.date_to.isna() | (relations.date_to > day))]
    owner = active.set_index("house_id").org_id
    visible_protocols = p.date.le(day) & p.org_visible_from.le(day)
    seen = p.loc[visible_protocols, "org_id"].dropna()
    known = ids if day == latest else ids.intersection(pd.Index(active.org_id).union(seen.unique()))
    result = pd.DataFrame(index=known, columns=MEASURES, dtype=float)
    result["houses"] = active.groupby("org_id").size().reindex(known, fill_value=0)
    houses = result.houses.replace(0, np.nan)
    sub = a[a.date.between(start, day) & a.mkd.eq(1) & a.house_id.isin(owner.index)].copy()
    sub["org_id"] = sub.house_id.map(owner)
    voices = sub[sub.voice_start >= start].copy()
    voices["weight"] = np.where(voices.serial_since <= day, .25, 1.)
    voices["urgent"] = voices.urgency.isin(["emergency", "threat"])
    votes = voices.groupby(["org_id", "house_id", "group_code", "voice_id"]).agg(
        weight=("weight", "first"), urgent=("urgent", "max"), classified=("urgency", "count")).reset_index()
    result["voices_per_house"] = votes.groupby("org_id").weight.sum().reindex(known, fill_value=0) / houses
    pairs = votes.groupby(["org_id", "house_id", "group_code"]).weight.sum()
    result["repeat_share"] = pairs.ge(3).groupby(level="org_id").mean()
    classified = votes[votes.classified > 0]
    result["urgent_share"] = (classified.weight * classified.urgent).groupby(classified.org_id).sum() / (
        classified.groupby("org_id").weight.sum())
    details = _complaints(result, sub, answers, day, latest)
    if "status_l" in columns(db, "house_daily"):
        daily = pd.read_sql_query("SELECT house_id,status_l FROM house_daily WHERE date=?",
                                  db, params=[day.date().isoformat()])
        if not daily.empty:
            # При разреженной записи отсутствующие строки относятся к домам с низким риском.
            risky = daily[daily.status_l.isin(STATUS_FLAGGED)].house_id.map(owner).value_counts()
            result["risk_share"] = risky.reindex(known, fill_value=0) / houses

    window = p[p.date.between(start, day) & visible_protocols & p.org_id.isin(known)].copy()
    article = window.article.fillna("")
    for field, selected in {
        "protocols": window,
        "protocols_14_1_3": window[article.str.fullmatch(r"14\.1\.3(?: ч\.\d+)?")],
        "protocols_14_1_3_part2": window[article == "14.1.3 ч.2"],
        "protocols_14_1_3_part3": window[article == "14.1.3 ч.3"],
        "repeat_orders": window[article == "19.5 ч.24"],
    }.items():
        result[field] = selected.groupby("org_id").size().reindex(known, fill_value=0)
    apply_order_metrics(result, day, orders)
    if day == latest:
        # По журналу без суммы оплаты нельзя заключить, что компания заплатила ноль.
        by_org = window.groupby("org_id")
        result["fines"] = by_org.fine.sum(min_count=1).reindex(known)
        has_unresolved = window.decision.isin(["нет решения", "штраф", "иное"]).groupby(window.org_id).any()
        no_fines = result.fines.isna() & ~has_unresolved.reindex(known, fill_value=False)
        result.loc[no_fines, "fines"] = 0
        fined = window[window.fine.gt(0)]
        payments = fined.groupby("org_id").paid
        paid = payments.sum(min_count=1).where(payments.count() == payments.size())
        contradictory = fined.paid.gt(fined.fine) | fined.paid.lt(0)
        disputed = contradictory.groupby(fined.org_id).any()
        result["paid_share"] = (paid / result.fines.replace(0, np.nan)).mask(disputed.reindex(known, fill_value=False))
        result["dismissed_share"] = window.decision.isin(["прекращено", "возвращено"]).groupby(window.org_id).mean()
    return result, details


def metric_places(frame, weights, *, legacy=False):
    """Места после сглаживания и средние, использованные для расчёта на этой дате."""
    ranked = frame[frame.houses >= 5]
    places = pd.DataFrame(index=ranked.index)
    priors = {}
    for metric in weights:
        observed = frame[frame[metric].notna() & frame.houses.gt(0)]
        prior = np.average(observed[metric], weights=observed.houses)
        priors[metric] = float(prior)
        if legacy:
            # При чтении ранее сохранённого рейтинга воспроизводим его баллы.
            smooth = (ranked[metric].fillna(prior)*ranked.houses + prior*PRIOR_HOUSES) / (ranked.houses + PRIOR_HOUSES)
        else:
            # При отсутствии наблюдений поправка строго нулевая при любом размере УК.
            offset = (ranked[metric] - prior).fillna(0.)
            smooth = (prior + offset * ranked.houses / (ranked.houses + PRIOR_HOUSES)).round(12)
        places[metric] = smooth.rank(method="average")
    return places, priors


def rank_companies(frame):
    eligible = frame.houses >= 5
    ranked = frame[eligible]
    group_metrics = [(w, [m for m in metrics if m in ranked and ranked[m].notna().any()]) for w, metrics in GROUPS]
    total = sum(w for w, metrics in group_metrics if metrics)
    weights = {m: w / total / len(metrics) for w, metrics in group_metrics for m in metrics}
    places, _ = metric_places(frame, weights)
    score = sum((places[m] * w for m, w in weights.items()), start=pd.Series(0., index=ranked.index))
    frame["score"] = score.round(8)
    frame["rank"] = frame.score.rank(method="min")
    frame["ranked"] = eligible.astype(int)
    frame["weights"] = json.dumps(weights, sort_keys=True)
    return weights


def _validation(db, inputs):
    # Замораживаем портфели и состав групп на конец первого полугодия.
    cutoff = pd.Timestamp("2026-06-30")
    a, p, relations, _, latest, _ = inputs
    if pd.isna(latest) or latest <= cutoff:
        return None
    active = relations[(relations.date_from <= cutoff) &
                       (relations.date_to.isna() | relations.date_to.gt(cutoff))]
    houses = active.groupby("org_id").size()
    houses = houses[houses >= 5]
    start = pd.Timestamp("2026-01-01")
    votes = a[a.voice_start.between(start, cutoff) & a.date.le(cutoff) & a.mkd.eq(1) & a.house_id.notna()].drop_duplicates("voice_id")
    votes = votes.merge(active[["house_id", "org_id"]], on="house_id")
    votes["weight"] = np.where(votes.serial_since <= cutoff, .25, 1.)
    rates = votes.groupby("org_id").weight.sum().reindex(houses.index, fill_value=0) / houses
    if len(rates) < 4:
        return {"companies": len(rates), "comparable": False}
    q1, q3 = rates.quantile([.25, .75])
    if q1 == q3:
        return {"companies": len(rates), "comparable": False}
    end = min(latest, pd.Timestamp("2026-12-31"))
    after = p[p.date.gt(cutoff) & p.date.le(end) & p.org_visible_from.le(end)]
    proof = {"companies": len(rates), "comparable": True, "end": str(end.date()),
             "last_protocol": str(after.date.max().date()) if not after.empty else None}
    for label, bucket in (("few_complaints", rates[rates <= q1]), ("many_complaints", rates[rates >= q3])):
        n = int(after.org_id.isin(bucket.index).sum())
        h = int(houses[bucket.index].sum())
        proof[label] = {"companies": len(bucket), "houses": h, "protocols": n, "protocols_per_house": n / h}
    return proof


def build_rating(db: sqlite3.Connection, directory_stats=None, datasets=None):
    orders = inspector_orders(db)
    inputs = _read_inputs(db, orders)
    latest = inputs[4]
    days = pd.date_range("2026-01-01", latest, freq="MS").union([latest]) if pd.notna(latest) else []
    rows = []
    outcome_details = []
    proof = {"ranking_version": 2, "window_days": 365, "prior_houses": PRIOR_HOUSES, "snapshots": {}, "holdout": _validation(db, inputs)}
    if directory_stats is not None:
        proof["directory"] = directory_stats
        total_houses = (db.execute("SELECT COUNT(DISTINCT house_id) FROM r_houses").fetchone()[0]
                        if "house_id" in columns(db, "r_houses") else inputs[0].house_id.nunique())
        proof["quality"] = {
            "date": str(latest.date()) if pd.notna(latest) else None,
            "houses": int(total_houses),
            "linked": db.execute("SELECT COUNT(DISTINCT house_id) FROM o_house_org WHERE date_to IS NULL").fetchone()[0],
            "reliable": db.execute("SELECT COUNT(DISTINCT house_id) FROM o_house_org "
                                   "WHERE date_to IS NULL AND confidence>=0.6").fetchone()[0],
            "disputed": directory_stats["conflict_houses"], "audit": verified_audit(db, datasets),
            "mentionsLinked": directory_stats.get("mentions_linked"), "mentionsTotal": directory_stats.get("mentions_total"),
            "sampleHouses": directory_stats.get("agreement_sample_size"), "sampleAgree": directory_stats.get("agreement_sample_matches"),
            "holdout": proof["holdout"],
        }
    for day in days:
        frame, details = _snapshot(db, inputs, day, orders)
        weights = rank_companies(frame)
        key = str(day.date())
        outcome_details.extend((key, int(uid), status, basis) for uid, status, basis in details)
        intake = inputs[0]
        window = intake.date.between(day - pd.Timedelta(days=364), day)
        proof["snapshots"][key] = {"ranked": int(frame.ranked.sum()), "weights": weights,
                                   "received": int(window.sum()), "since_start": int(intake.date.le(day).sum()),
                                   "assigned": int(frame.complaints_total.sum())}
        frame.insert(0, "date", key)
        rows.extend(frame.reset_index().itertuples(index=False, name=None))
    counts = {"houses", "protocols", "protocols_14_1_3", "protocols_14_1_3_part2",
              "protocols_14_1_3_part3", "repeat_orders", "orders_issued", *COMPLAINT_COUNTS}
    fields = ", ".join(f"{m} {'INTEGER' if m in counts else 'REAL'}" for m in MEASURES)
    db.execute("SAVEPOINT rating")
    try:
        db.execute(f"CREATE TABLE IF NOT EXISTS o_rating (org_id INTEGER,date TEXT,{fields},score REAL,"
                   "rank INTEGER,ranked INTEGER,weights TEXT,PRIMARY KEY(date,org_id))")
        db.execute("CREATE TABLE IF NOT EXISTS o_proof (report TEXT NOT NULL)")
        existing = columns(db, "o_rating")
        for metric in MEASURES:
            if metric not in existing:
                kind = "INTEGER" if metric in counts else "REAL"
                db.execute(f"ALTER TABLE o_rating ADD COLUMN {metric} {kind}")
        db.execute("DELETE FROM o_rating")
        db.execute("DELETE FROM o_proof")
        if rows:
            sql = ",".join("?" for _ in rows[0])
            names = ",".join(("org_id", "date", *MEASURES, "score", "rank", "ranked", "weights"))
            db.executemany(f"INSERT INTO o_rating ({names}) VALUES ({sql})", rows)
        db.execute("INSERT INTO o_proof VALUES (?)", [json.dumps(proof, ensure_ascii=False)])
        build_details(db, inputs[0], inputs[2], days)
        db.executemany("INSERT INTO o_card_results VALUES (?,?,?,?)", outcome_details)
        db.execute("RELEASE rating")
    except Exception:
        db.execute("ROLLBACK TO rating")
        db.execute("RELEASE rating")
        raise
    return proof
