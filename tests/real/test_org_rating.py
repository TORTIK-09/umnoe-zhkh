import json
import sqlite3

import pytest

from domovoy.real.org_rating import build_rating


@pytest.fixture
def db():
    con = sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE r_appeals (appeal_id INTEGER PRIMARY KEY,house_id,person_id,voice_id,group_code,date);
        CREATE TABLE r_groups (code,mkd);
        INSERT INTO r_groups VALUES ('roof',1),('utility',0);
        CREATE TABLE o_orgs (org_id,type);
        INSERT INTO o_orgs VALUES (1,'uk'),(2,'uk'),(3,'uk'),(4,'resource');
        CREATE TABLE o_house_org (house_id,org_id,date_from,date_to,confidence);
        CREATE TABLE o_protocol_org (protocol_id,org_id);
        CREATE TABLE r_protocols (protocol_id,date,article,fine,paid,decision);
        INSERT INTO o_protocol_org VALUES (1,1),(2,1),(3,2);
        INSERT INTO r_protocols VALUES
          (1,'2026-01-01','14.1.3 ч.3',100,50,'штраф'),
          (2,'2026-02-01','14.1.3 ч.2',NULL,NULL,'возвращено'),
          (3,'2026-01-01','19.5 ч.24',NULL,NULL,'нет решения');
        INSERT INTO r_appeals VALUES (1,1,3,1,'roof','2026-01-02'),(2,1,3,1,'roof','2026-01-05'),
                                     (3,1,4,2,'roof','2026-01-06'),(4,1,5,3,'roof','2026-01-07'),
                                     (5,1,6,4,'utility','2026-01-08'),(6,5,7,5,'roof','2026-03-10');
    """)
    con.executemany("INSERT INTO o_house_org VALUES (?,?, '2025-01-01',NULL,1)",
                    [(i, 1 if i <= 5 else 2) for i in range(1, 12)])
    con.execute("UPDATE o_house_org SET date_to='2026-03-01' WHERE house_id=1")
    con.execute("INSERT INTO o_house_org VALUES (1,2,'2026-03-01',NULL,1)")
    con.execute("INSERT INTO o_house_org VALUES (12,3,'2025-01-01',NULL,0.3)")
    yield con
    con.close()


def test_rank_transfers_house_voices_but_not_protocols(db):
    proof = build_rating(db)
    assert build_rating(db) == proof
    feb = db.execute("SELECT houses,voices_per_house,repeat_share,ranked,protocols_14_1_3,"
                     "protocols_14_1_3_part3,fines,risk_share,weights FROM o_rating "
                     "WHERE date='2026-02-01' AND org_id=1").fetchone()
    assert feb[:8] == (5, .6, 1, 1, 2, 1, None, None)
    assert sum(json.loads(feb[-1]).values()) == pytest.approx(1)
    march = db.execute("SELECT houses,rank,protocols_14_1_3,fines,paid_share FROM o_rating "
                       "WHERE date='2026-03-10' AND org_id=1").fetchone()
    assert march == (4, None, 2, 100, .5)
    assert db.execute("SELECT voices_per_house,repeat_orders FROM o_rating WHERE date='2026-03-10' "
                      "AND org_id=2").fetchone() == (3/7, 1)
    assert not db.execute("SELECT 1 FROM o_rating WHERE org_id=4").fetchone()


def inspector_history(db):
    db.executescript("""
        CREATE TABLE t_tasks (task_id INTEGER PRIMARY KEY,house_id,out_of_scope,status);
        CREATE TABLE t_events (event_id INTEGER PRIMARY KEY, task_id,day,at,source,actor_id,kind);
        INSERT INTO t_tasks VALUES (1,1,0,'done'),(2,12,0,'in_work'),(3,1,1,'in_work'),(4,NULL,0,'in_work');
    """)


def test_orders_follow_company_on_inspector_mark_date(db):
    inspector_history(db)
    db.executescript("""
        INSERT INTO t_events VALUES
          (1,1,'2025-03-10','2026-12-05','manual',1,'not_solved'),
          (2,1,'2025-03-11','2026-12-05','manual',1,'not_solved'),
          (3,1,'2026-02-28','2026-12-05','manual',1,'not_solved'),
          (4,1,'2026-03-01','2026-12-05','manual',1,'not_solved'),
          (5,1,'2026-03-09','2026-12-05','manual',1,'done'),
          (6,1,'2026-03-09','2026-12-05','manual',1,'reply'),
          (7,1,'2026-03-09','2026-12-05','system',NULL,'not_solved'),
          (8,2,'2026-03-09','2026-12-05','manual',1,'not_solved'),
          (9,3,'2026-03-09','2026-12-05','manual',1,'not_solved'),
          (10,4,'2026-03-09','2026-12-05','manual',1,'not_solved');
    """)
    proof = build_rating(db)
    counts = "SELECT orders_issued,orders_per_house,protocols FROM o_rating WHERE date=? AND org_id=?"
    assert db.execute(counts, ('2026-02-01', 1)).fetchone() == (2, 2/5, 2)
    assert db.execute(counts, ('2026-02-01', 2)).fetchone() == (0, 0, 1)
    assert db.execute(counts, ('2026-03-01', 2)).fetchone() == (1, 1/7, 1)
    assert db.execute(counts, ('2026-03-10', 1)).fetchone() == (2, 2/4, 2)
    assert db.execute(counts, ('2026-03-10', 2)).fetchone() == (1, 1/7, 1)
    weights = proof['snapshots']['2026-02-01']['weights']
    assert weights['orders_per_house'] == pytest.approx(weights['repeat_orders'])
    assert 'protocols_per_house' not in weights


def test_report_reads_new_inspector_marks_without_rebuilding_rating(db):
    from domovoy.real.org_report import report_data

    db.execute("ALTER TABLE o_orgs ADD name TEXT")
    db.execute("UPDATE o_orgs SET name='Организация ' || org_id")
    build_rating(db)
    old = report_data(db)["snapshots"][-1]
    assert all(c["values"]["orders_issued"] is None for c in old["companies"])
    assert 'orders_per_house' not in old['weights']

    inspector_history(db)
    db.execute("INSERT INTO t_events VALUES (1,1,'2026-03-10','2026-12-05','manual',1,'not_solved')")
    snapshots = report_data(db)["snapshots"]
    early = next(c for c in snapshots[1]["companies"] if c["id"] == "2")
    last = snapshots[-1]
    company = next(c for c in last["companies"] if c["id"] == "2")
    assert early["values"]["orders_issued"] == 0
    assert company["values"]["orders_issued"] == 1
    assert company["values"]["orders_per_house"] == pytest.approx(1/7)
    assert 'orders_per_house' in last['weights']
    assert company['score'] == pytest.approx(sum(last['weights'][key] * place for key, place in company['places'].items()))


def test_legacy_rating_uses_current_order_weights_with_attached_city(db, tmp_path):
    from domovoy.real.org_report import report_data

    db.execute("ALTER TABLE o_orgs ADD name TEXT")
    db.execute("UPDATE o_orgs SET name='Организация ' || org_id")
    build_rating(db)
    db.execute("ALTER TABLE o_rating DROP COLUMN orders_issued")
    db.execute("ALTER TABLE o_rating DROP COLUMN orders_per_house")
    db.execute("ALTER TABLE o_rating ADD COLUMN protocols_per_house REAL DEFAULT 10")
    last = report_data(db)["snapshots"][-1]
    assert 'orders_per_house' not in last["weights"]
    assert all(c["values"]["orders_issued"] is None for c in last["companies"])

    city = tmp_path / 'city.db'
    with sqlite3.connect(city) as source:
        inspector_history(source)
        source.execute("INSERT INTO t_events VALUES (1,1,'2026-03-10','2026-12-05','manual',1,'not_solved')")
    db.execute("ATTACH DATABASE ? AS city", [city.as_posix()])
    last = report_data(db)["snapshots"][-1]
    assert 'orders_per_house' in last["weights"] and 'protocols_per_house' not in last["weights"]
    company = next(c for c in last["companies"] if c["id"] == "2")
    assert company["values"]["orders_issued"] == 1
    assert company["values"]["orders_per_house"] == pytest.approx(1/7)


def test_rating_build_includes_an_inspection_after_the_last_historical_appeal(db):
    inspector_history(db)
    db.execute("INSERT INTO t_events VALUES (1,1,'2026-03-25','2026-12-05','manual',1,'not_solved')")
    assert list(build_rating(db)["snapshots"])[-1] == '2026-03-25'
    assert db.execute("SELECT orders_issued FROM o_rating WHERE date='2026-03-25' AND org_id=2").fetchone() == (1,)


def test_optional_metrics_use_only_observable_events(db):
    db.executescript("""
        CREATE TABLE q_urgency (appeal_id,urgency);
        INSERT INTO q_urgency VALUES (1,'routine'),(2,'emergency'),(3,'threat'),(4,'routine');
        CREATE TABLE house_daily (house_id,date,status_l);
        INSERT INTO house_daily VALUES (1,'2026-02-01','риск');
        CREATE TABLE a_cases (first_appeal_id,next_appeal_id,kind);
        INSERT INTO r_appeals (appeal_id,house_id,person_id,voice_id,group_code,date) VALUES (9,1,13,9,'roof','2026-03-10');
        INSERT INTO a_cases VALUES (1,9,'returned');
        CREATE TABLE a_outcomes (appeal_id,outcome,answer_date,answer_date_source);
        INSERT INTO a_outcomes VALUES (1,'done','2026-01-20','text'),(2,'done','2026-02-05','estimate');
    """)
    build_rating(db)
    feb = db.execute("SELECT urgent_share,risk_share,broken_share,weights FROM o_rating "
                     "WHERE date='2026-02-01' AND org_id=1").fetchone()
    assert feb[:3] == pytest.approx((2/3, .2, 0))
    assert json.loads(feb[-1])["broken_share"] == pytest.approx(.10)
    assert db.execute("SELECT broken_share FROM o_rating WHERE date='2026-03-10' AND org_id=2").fetchone() == (.5,)


def test_serial_votes_do_not_use_later_appeals(db):
    db.executemany("INSERT INTO r_appeals VALUES (?,5,3,?,'utility','2026-02-20')",
                   [(100+i,100+i) for i in range(18)])
    build_rating(db)
    feb = db.execute("SELECT voices_per_house FROM o_rating WHERE date='2026-02-01' AND org_id=1").fetchone()
    march = db.execute("SELECT voices_per_house FROM o_rating WHERE date='2026-03-01' AND org_id=2").fetchone()
    assert feb == (.6,)
    assert march == (2.25/7,)


def test_report_reconciles_every_rank_and_keeps_unranked_without_contributions(db):
    from domovoy.real.org_report import report_data

    db.execute("ALTER TABLE o_orgs ADD name TEXT")
    db.execute("UPDATE o_orgs SET name='Название ' || org_id")
    proof = build_rating(db)
    report = report_data(db)
    assert [s["date"] for s in report["snapshots"]] == list(proof["snapshots"])
    for snapshot in report["snapshots"]:
        for company in snapshot["companies"]:
            if company["rank"] is None:
                assert company["places"] == {} and company["score"] is None
            else:
                total = sum(place * snapshot["weights"][metric] for metric, place in company["places"].items())
                assert total == pytest.approx(company["score"])


def test_status_counts_and_refusals_do_not_penalize_company(db):
    db.execute("ALTER TABLE r_appeals ADD answer")
    db.execute("ALTER TABLE r_appeals ADD description")
    db.executemany("UPDATE r_appeals SET answer=? WHERE appeal_id=?", [
        ("Ремонт выполнен.",1), ("Работы не выполнены.",2),
        ("Работы не выполнены. Заявитель отказался предоставить доступ.",3),
        ("Управляющая компания отказала в проведении ремонта. Работы не выполнены.",4)])
    db.execute("INSERT INTO r_appeals VALUES (7,1,9,7,'roof','2026-03-10','Работы будут выполнены.',NULL)")
    db.execute("INSERT INTO r_appeals VALUES (8,1,11,8,'roof','2026-03-10','Работы не выполнены.','Получен отказ от УК.')")
    build_rating(db)
    counts = "complaints_total,complaints_done,complaints_unfulfilled,complaints_refused,complaints_unknown,unfulfilled_share"
    assert db.execute(f"SELECT {counts} FROM o_rating WHERE org_id=2 AND date='2026-03-10'").fetchone() == (6,1,1,3,1,.5)
    assert db.execute(f"SELECT {counts} FROM o_rating WHERE org_id=1 AND date='2026-02-01'").fetchone() == (4,0,0,0,4,None)


@pytest.mark.parametrize("reply,expected", [
    ("Работы не выполнены. Получен отказ.", "refused"),
    ("Работы не выполнены. Отказ от заявителя.", "refused"),
    ("УК не отказала в проведении работ. Работы выполнены.", "done"),
    ("Если работы не выполнены, обратитесь в инспекцию.", "unknown"),
    ("Работы будут выполнены до конца месяца.", "unknown"),
    ("Может быть отказано в оказании услуги.", "unknown"),
    ("Работы выполнены не были.", "unfulfilled"),
    ("Работы не выполнены. Протечки устранены.", "unknown"),
])
def test_text_evidence_for_outcomes(reply, expected):
    from domovoy.real.complaint_results import answer_status
    assert answer_status(reply) == expected


def test_structured_refusal_beats_broken_promise_and_secondary_outcome(db):
    db.executescript("""
        CREATE TABLE a_cases (first_appeal_id,next_appeal_id,kind);
        INSERT INTO r_appeals (appeal_id,house_id,person_id,voice_id,group_code,date) VALUES (9,1,13,9,'roof','2026-03-10');
        INSERT INTO a_cases VALUES (1,9,'returned');
        CREATE TABLE a_outcomes (appeal_id,outcome,outcomes_all,answer_date,answer_date_source);
        INSERT INTO a_outcomes VALUES (1,'done','["done","refusal"]','2026-03-01','text');
    """)
    build_rating(db)
    assert db.execute("SELECT complaints_refused,complaints_unfulfilled,broken_share,unfulfilled_share FROM o_rating "
                      "WHERE date='2026-03-10' AND org_id=2").fetchone() == (1,0,None,None)
    assert db.execute("SELECT complaints_refused FROM o_rating WHERE date='2026-02-01' AND org_id=1").fetchone() == (0,)


@pytest.mark.parametrize("reply,expected", [
    ("Опасная труба была демонтирована.", "done"),
    ("Подвальные помещения очищены и продезинфицированы.", "done"),
    ("Лифт МКД работает в штатном режиме.", "done"),
    ("До конца месяца труба будет демонтирована.", "unknown"),
    ("Труба не была демонтирована.", "unfulfilled"),
    ("Кровля отремонтирована частично. Оставшаяся часть работ будет выполнена позднее.", "unknown"),
    ("Вопрос до настоящего времени не разрешён.", "unfulfilled"),
    ("Вопрос по ремонту направлен в УК для рассмотрения.", "unknown"),
    ("Убрали по графику? Лифт будет работать в штатном режиме.", "unknown"),
])
def test_reviewed_language(reply, expected):
    from domovoy.real.complaint_results import answer_status
    assert answer_status(reply) == expected


def test_manual_evidence_only_applies_to_matching_pair_and_visible_reply(db, monkeypatch):
    from domovoy.real import org_rating
    from domovoy.real.complaint_results import evidence_key
    db.execute("ALTER TABLE r_appeals ADD answer")
    db.execute("ALTER TABLE r_appeals ADD description")
    db.execute("UPDATE r_appeals SET answer='Ответ в тексте', description='Что с трубой?' WHERE appeal_id IN (1,2)")
    db.execute("UPDATE r_appeals SET description='Что с крышей?' WHERE appeal_id=2")
    monkeypatch.setattr(org_rating, "reviewed_outcomes", lambda: {evidence_key("Что с трубой?", "Ответ в тексте"): "done"})
    build_rating(db)
    fields = "complaints_done,complaints_unknown,complaints_no_answer"
    assert db.execute(f"SELECT {fields} FROM o_rating WHERE date='2026-03-10' AND org_id=2").fetchone() == (1,3,2)
    assert db.execute(f"SELECT {fields} FROM o_rating WHERE date='2026-02-01' AND org_id=1").fetchone() == (0,4,None)


def test_unknown_reply_context_is_separate_from_execution_status():
    from domovoy.real.complaint_results import reply_context
    assert reply_context(" ") == "no_answer"
    assert reply_context("Во вложении направляем ответ.") == "attachment"
    assert reply_context("Ваше обращение направлено в администрацию.") == "routed"
    assert reply_context("Ваше обращение направлено в УК. Будет проведена проверка.") == "planned"
    assert reply_context("Рекомендуем направлять обращения через приложение.") == "other"


def test_small_company_with_one_voice_does_not_finish_last(db):
    # Three portfolios with different scrutiny. One voice in five houses is modest.
    db.execute("INSERT INTO o_house_org VALUES (20,3,'2025-01-01',NULL,1)")
    db.executemany("INSERT INTO o_house_org VALUES (?,3,'2025-01-01',NULL,1)", [(i,) for i in range(21,25)])
    db.execute("INSERT INTO r_appeals VALUES (20,20,20,20,'roof','2026-01-20')")
    build_rating(db)
    rank, size = db.execute("SELECT rank,houses FROM o_rating WHERE date='2026-02-01' AND org_id=3").fetchone()
    last, = db.execute("SELECT max(rank) FROM o_rating WHERE date='2026-02-01'").fetchone()
    assert size == 5 and 1 <= rank < last


def test_manual_conclusion_beats_machine_interpretation_of_same_reply(db, monkeypatch):
    from domovoy.real import org_rating
    from domovoy.real.complaint_results import evidence_key
    db.executescript("""
        ALTER TABLE r_appeals ADD answer;
        ALTER TABLE r_appeals ADD description;
        UPDATE r_appeals SET answer='Ремонт крыши выполнен.', description='Нужна копия договора.' WHERE appeal_id=1;
        CREATE TABLE a_outcomes (appeal_id,outcome,answer_date,answer_date_source);
        INSERT INTO a_outcomes VALUES (1,'done','2026-02-01','text');
    """)
    monkeypatch.setattr(org_rating, "reviewed_outcomes", lambda: {
        evidence_key('Нужна копия договора.', 'Ремонт крыши выполнен.'): 'unknown'})
    build_rating(db)
    assert db.execute("SELECT complaints_done FROM o_rating WHERE org_id=1 AND date='2026-02-01'").fetchone() == (0,)


def test_unknown_payment_is_not_zero(db):
    db.execute("UPDATE r_protocols SET paid=NULL WHERE protocol_id=1")
    build_rating(db)
    assert db.execute("SELECT fines,paid_share FROM o_rating WHERE org_id=1 AND date='2026-03-10'").fetchone() == (100,None)
    db.execute("UPDATE r_protocols SET paid=0 WHERE protocol_id=1")
    build_rating(db)
    assert db.execute("SELECT paid_share FROM o_rating WHERE org_id=1 AND date='2026-03-10'").fetchone() == (0,)


def test_cases_work_with_raw_answers_and_ignore_another_house(db):
    db.execute("ALTER TABLE r_appeals ADD answer")
    db.execute("UPDATE r_appeals SET answer='Ожидайте следующего ответа.' WHERE appeal_id IN (1,2)")
    db.executescript("""
        CREATE TABLE a_cases (first_appeal_id,next_appeal_id,kind);
        INSERT INTO a_cases VALUES (1,3,'broken_promise'),(2,6,'returned');
    """)
    build_rating(db)
    sql = "SELECT complaints_unfulfilled,broken_share FROM o_rating WHERE date=? AND org_id=?"
    assert db.execute(sql, ('2026-02-01',1)).fetchone() == (0,None)
    assert db.execute(sql, ('2026-03-10',2)).fetchone() == (1,.5)


def test_html_export_cannot_overwrite_database(tmp_path):
    from domovoy.real.org_report import export
    path = tmp_path / "source.sqlite3"
    path.write_bytes(b"untouched")
    with pytest.raises(ValueError):
        export(path, path)
    assert path.read_bytes() == b"untouched"


def test_unknown_company_rates_receive_exactly_the_same_place():
    import pandas as pd
    from domovoy.real.org_rating import metric_places
    frame = pd.DataFrame({"houses":[6, 9, 17, 26, 34, 79, 10, 13],
                          "unfulfilled_share":[None]*6 + [1/11, 0.21]})
    places, _ = metric_places(frame, {"unfulfilled_share":.3})
    assert places.loc[:5, "unfulfilled_share"].nunique() == 1


def test_conflicting_payment_keeps_fine_and_suppresses_percentage(db):
    db.execute("UPDATE r_protocols SET paid=200 WHERE protocol_id=1")
    build_rating(db)
    assert db.execute("SELECT fines,paid_share FROM o_rating WHERE org_id=1 AND date='2026-03-10'").fetchone() == (100,None)


def test_protocol_cannot_affect_company_before_its_type_is_known(db):
    db.execute("CREATE TABLE o_protocol_visibility (protocol_id PRIMARY KEY, visible_from)")
    db.executemany("INSERT INTO o_protocol_visibility VALUES (?,?)",
                   [(1,'2026-03-10'),(2,'2026-02-01'),(3,'2026-01-01')])
    build_rating(db)
    sql = "SELECT protocols FROM o_rating WHERE org_id=1 AND date=?"
    assert db.execute(sql, ('2026-02-01',)).fetchone() == (1,)
    assert db.execute(sql, ('2026-03-10',)).fetchone() == (2,)


def test_card_outcomes_reconcile_and_show_manual_review_only_when_visible(db, monkeypatch):
    from domovoy.real import org_rating
    from domovoy.real.complaint_results import evidence_key
    db.executescript("""
        ALTER TABLE r_appeals ADD answer;
        ALTER TABLE r_appeals ADD description;
        UPDATE r_appeals SET description='Что с трубой?',answer='Работы завершены.' WHERE appeal_id=1;
    """)
    monkeypatch.setattr(org_rating, "reviewed_outcomes", lambda: {
        evidence_key('Что с трубой?', 'Работы завершены.'): 'unknown'})
    build_rating(db)
    assert db.execute("SELECT date,status,basis FROM o_card_results WHERE appeal_id=1").fetchall() == [
        ('2026-03-10','unknown','review')]
    assert db.execute("SELECT sum(complaints_reviewed) FROM o_rating").fetchone() == (1,)
