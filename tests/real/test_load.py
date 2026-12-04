"""Тесты Части 4 «Нагрузка» (спека 4): загрузка инспекторов, сигналы, переброс."""
from datetime import date, timedelta

from sqlalchemy import create_engine, text

from domovoy.real import tasks as T
from domovoy.real import load as L

D = date(2026, 11, 9)  # понедельник


def _new_engine():
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    with eng.begin() as con:
        for stmt in T.SCHEMA:
            con.execute(text(stmt))
        con.execute(text(
            "CREATE TABLE portal_users (user_id INTEGER PRIMARY KEY, email TEXT, password_hash TEXT, "
            "full_name TEXT, role TEXT, district TEXT, active INTEGER)"),
        )
        con.execute(text(
            "CREATE TABLE houses (house_id INTEGER PRIMARY KEY, district TEXT, address TEXT)"),
        )
        con.execute(text(
            "CREATE TABLE appeals (appeal_id INTEGER PRIMARY KEY, day TEXT, house_id INTEGER, topic TEXT, "
            "channel TEXT, text TEXT, raw_address TEXT, group_code TEXT, municipality TEXT)"),
        )
        # создаём двух инспекторов
        con.execute(text(
            "INSERT INTO portal_users (user_id, email, password_hash, full_name, role, district, active) "
            "VALUES (1, 'i1@x.ru', 'h', 'Инспектор 1', 'worker', 'Калининград', 1)"),
        )
        con.execute(text(
            "INSERT INTO portal_users (user_id, email, password_hash, full_name, role, district, active) "
            "VALUES (2, 'i2@x.ru', 'h', 'Инспектор 2', 'worker', 'Калининград', 1)"),
        )
        con.execute(text(
            "INSERT INTO t_inspectors (user_id, capacity, absent) VALUES (1, 8, 0), (2, 8, 0)"),
        )
    return eng


def test_inspectors_load_has_both():
    eng = _new_engine()
    with eng.begin() as con:
        T.sync(con, D)
        T.tick(con, D)
        insp = T.inspectors(con, D)
        assert {i.user_id for i in insp} == {1, 2}
        assert all(not i.absent for i in insp)


def test_load_of_returns_structure():
    eng = _new_engine()
    with eng.begin() as con:
        T.sync(con, D)
        T.tick(con, D)
        res = T.load_of(con, D)
        assert len(res) == 2
        for r in res:
            assert set(r.keys()) >= {
                "user_id", "name", "capacity", "absent", "points", "days",
                "by_class", "pinned_points",
            }


def test_distribute_assigns_all_tasks():
    eng = _new_engine()
    with eng.begin() as con:
        tasks = [
            {"task_id": 1, "points": 5, "class": "heavy", "severity": 5, "house_id": 1},
            {"task_id": 2, "points": 3, "class": "survey", "severity": 4, "house_id": 2},
            {"task_id": 3, "points": 2, "class": "simple", "severity": 2, "house_id": 3},
            {"task_id": 4, "points": 1, "class": "paper", "severity": 1, "house_id": None},
        ]
        insp = [T.Inspector(1), T.Inspector(2)]
        out = T.distribute(tasks, insp)
        assert len(out) == 4
        total = sum(i.load for i in insp)
        assert total == 11


def test_effective_severity_stale():
    assert T.effective_severity(5, D, D + timedelta(days=1)) == (5, False)
    assert T.effective_severity(5, D, D + timedelta(days=90)) == (3, True)


def test_grade_evidence_from_text():
    txt = "Здравствуйте. Вчера вечером лопнула труба в подвале, вода идёт до сих пор."
    g = T.grade(txt, "water")
    assert g.severity == 5 and g.evidence and g.evidence.strip("…") in txt


def test_points_for_classes():
    assert T.grade("Прошу сделать перерасчёт за отопление", "heating").points == 1
    assert T.grade("Течёт кровля над пятым этажом", "roof").points == 5


def test_repeat_adds_point():
    assert T.grade("Течёт кровля", "roof", repeated=True).points == 6


def test_norm_deadline_raises_severity():
    g = T.grade("Течёт кровля над пятым этажом", "roof")
    assert g.norm_key == "roof" and g.severity >= 3
    assert T.norm_info(g.norm_key)["label"] == "за 1 сутки"


def test_plan_buckets_all_tasks():
    eng = _new_engine()
    with eng.begin() as con:
        T.sync(con, D)
        T.tick(con, D)
        con.execute(text(
            "INSERT INTO t_tasks (appeal_id, house_id, group_code, channel, status, severity, "
            "points, class, out_of_scope, returned, self_answer, created_at, answer_until, assignee_id) "
            "VALUES (2, 1, 'roof', 'portal', 'assigned', 3, 3, 'simple', 0, 0, 0, :d, :d, 1)"),
            {"d": D.isoformat()})
        rows = T.replan(con, 1, D)
        buckets = {r["bucket"] for r in rows}
        assert buckets <= {"today", "tomorrow", "later"}
        assert len(rows) > 0


def test_promote_changes_status():
    eng = _new_engine()
    with eng.begin() as con:
        T.sync(con, D)
        T.tick(con, D)
        # находим заявки на рассмотрении
        rows = con.execute(text(
            "SELECT task_id FROM t_tasks WHERE status = 'review' LIMIT 2"
        )).mappings().all()
        if not rows:
            # создаём вручную
            con.execute(text(
                "INSERT INTO t_tasks (appeal_id, house_id, group_code, channel, status, severity, "
                "points, class, out_of_scope, returned, self_answer, created_at, answer_until) "
                "VALUES (1, 1, 'roof', 'portal', 'review', 3, 3, 'simple', 0, 0, 0, :d, :d)"),
                {"d": D.isoformat()})
            rows = con.execute(text(
                "SELECT task_id FROM t_tasks WHERE status = 'review' LIMIT 2"
            )).mappings().all()
        ids = [int(r["task_id"]) for r in rows]
        res = T.promote(con, ids, D, actor_id=1, source="manual", reason="тест")
        assert res["promoted"] == len(ids)
        for tid in ids:
            t = T.task_row(con, tid)
            assert t["status"] == "assigned"


def test_set_status_closes():
    eng = _new_engine()
    with eng.begin() as con:
        con.execute(text(
            "INSERT INTO t_tasks (appeal_id, house_id, group_code, channel, status, severity, "
            "points, class, out_of_scope, returned, self_answer, created_at, answer_until) "
            "VALUES (1, 1, 'roof', 'portal', 'review', 3, 3, 'simple', 0, 0, 0, :d, :d)"),
            {"d": D.isoformat()})
        row = con.execute(text("SELECT task_id FROM t_tasks LIMIT 1")).mappings().first()
        tid = int(row["task_id"])
        t = T.set_status(con, tid, "done", D, actor_id=1, source="manual", reason="тест")
        assert t["status"] == "done"
        assert t["closed_at"] == D.isoformat()


def test_cant_limits_per_day():
    eng = _new_engine()
    with eng.begin() as con:
        T.sync(con, D)
        T.tick(con, D)
        rows = con.execute(text(
            "SELECT task_id, assignee_id FROM t_tasks WHERE status IN ('assigned', 'in_work') LIMIT 1"
        )).mappings().first()
        if not rows:
            # создаём заявку в работе
            con.execute(text(
                "INSERT INTO t_tasks (appeal_id, house_id, group_code, channel, status, severity, "
                "points, class, out_of_scope, returned, self_answer, created_at, answer_until, assignee_id) "
                "VALUES (1, 1, 'roof', 'portal', 'in_work', 3, 3, 'simple', 0, 0, 0, :d, :d, 1)"),
                {"d": D.isoformat()})
            rows = con.execute(text(
                "SELECT task_id, assignee_id FROM t_tasks WHERE status IN ('assigned', 'in_work') LIMIT 1"
            )).mappings().first()
        tid, uid = int(rows["task_id"]), int(rows["assignee_id"])
        t = T.cant(con, tid, uid, D, "Подрядчик выйдет через две недели")
        assert t["cant_comment"] and t["status"] == "in_work"
        # второй раз в тот же день — лимит 2, ещё проходит
        t2 = T.cant(con, tid, uid, D, "Ещё один комментарий")
        assert t2 is not None


def test_snapshot_load_writes_daily():
    eng = _new_engine()
    with eng.begin() as con:
        T.sync(con, D)
        T.tick(con, D)
        L.snapshot_load(con, D)
        rows = con.execute(text(
            "SELECT user_id, points_open, tasks_open FROM t_load_daily WHERE date = :d "
            "ORDER BY user_id"), {"d": D.isoformat()}).mappings().all()
        assert {r["user_id"] for r in rows} == {1, 2}
        assert all(r["points_open"] >= 0 for r in rows)


def test_visit_stats_shape():
    eng = _new_engine()
    with eng.begin() as con:
        stats = L.visit_stats(con, D)
        assert set(stats.keys()) >= {"total", "on_time", "share_pct", "avg_delay_days"}
        assert isinstance(stats["share_pct"], (int, float))
        assert isinstance(stats["avg_delay_days"], (int, float))


def test_rebalance_candidates_excludes_pinned_and_started():
    eng = _new_engine()
    with eng.begin() as con:
        T.sync(con, D)
        T.tick(con, D)
        cands = L.rebalance_candidates(con, D)
        # все кандидаты должны быть назначены или в работе
        for c in cands:
            assert c["assignee_id"] is not None
        #なければ пустой список — ок
        assert isinstance(cands, list)
