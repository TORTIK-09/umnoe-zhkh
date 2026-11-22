"""Инциденты, уровень причины, признаки, риск, обучение весов — на вручную собранных данных."""
import numpy as np
import pandas as pd

from domovoy import config
from domovoy.incidents.link import link
from domovoy.ingest.load import assign_voices
from domovoy.learn import weights as learn
from domovoy.rank import explain, score
from domovoy.scope.level import incident_stats, network_incidents

from helpers import D0, appeals, background, houses, networks, pair, run_features


def _link(rows):
    return link(assign_voices(appeals(rows)))


# ---------------------------------------------------------------- инциденты
def test_evening_outage_is_one_incident():
    rows = [{"day": 10, "house": 1, "topic": "electric", "person": f"p{i}", "apartment": i + 1} for i in range(30)]
    _, inc = _link(rows)
    assert len(inc) == 1


def test_gap_longer_than_window_splits():
    rows = [{"day": 10, "house": 1, "topic": "electric"}, {"day": 30, "house": 1, "topic": "electric"}]
    _, inc = _link(rows)
    assert len(inc) == 2 and inc["reopened_from"].isna().all()


def test_return_after_closure_is_reopen():
    rows = [{"day": 10, "house": 1, "topic": "roof", "closed": 11}, {"day": 18, "house": 1, "topic": "roof"}]
    _, inc = _link(rows)
    assert len(inc) == 2
    assert inc.iloc[1]["reopened_from"] == inc.iloc[0]["incident_id"]


def test_single_apartment_scope():
    rows = [{"day": 10 + i, "house": 1, "topic": "heating", "person": "a", "apartment": 7} for i in range(3)]
    a, _ = _link(rows)
    a["f_entrance"] = None
    st = incident_stats(a)
    assert st.iloc[0]["scope_local"] == "apartment"


def test_same_person_two_channels_is_one_voice():
    rows = [{"day": 10, "house": 1, "topic": "roof", "person": "a", "apartment": 7},
            {"day": 11, "house": 1, "topic": "roof", "person": "a", "apartment": 7},
            {"day": 11, "house": 1, "topic": "roof", "person": "b", "apartment": 9}]
    a = assign_voices(appeals(rows))
    assert a["voice_id"].nunique() == 2
    assert a["duplicate_of"].notna().sum() == 1


def test_network_incident_is_causal():
    rows = [{"day": 10 + (h > 2), "house": h, "topic": "heating", "person": f"p{h}", "apartment": 3}
            for h in range(1, 6)]
    _, inc = _link(rows)
    nets, links = network_incidents(inc, networks(houses()))
    assert len(nets) == 1
    assert len(nets.iloc[0]["house_ids"]) == 5
    # три дома нужны для обнаружения: первые два — день 10, третий — день 11
    assert nets.iloc[0]["detected_at"].normalize() == D0 + pd.Timedelta(days=11)
    assert (links["known_from"] >= nets.iloc[0]["detected_at"]).all()


# ----------------------------------------------------------------- признаки
def _chronic(house=1, topic="roof", start=40, n=4, step=15):
    return [{"day": start + i * step, "house": house, "topic": topic, "person": f"c{i}", "apartment": 10 + i,
             "entrance": 1 + i % 3} for i in range(n)]


def test_chronic_house_has_high_excess_and_recurrence():
    rows = background(40, 200, "roof") + _chronic()
    feats, *_ = run_features(rows)
    p = pair(feats[100], 1, "roof")
    assert p["excess"] > 0.4
    assert p["recurrence"] >= 0.4


def test_mass_outage_has_low_recurrence():
    rows = background(40, 200, "electric") + [
        {"day": 60, "house": 2, "topic": "electric", "person": f"m{i}", "apartment": i + 1} for i in range(40)]
    feats, *_ = run_features(rows)
    p = pair(feats[70], 2, "electric")
    assert p["recurrence"] == 0.0
    assert p["n_inc90"] == 1


def test_serial_complainer_is_discounted():
    rows = background(40, 200, "elevator") + [
        {"day": 30 + i * 4, "house": 3, "topic": "elevator", "person": "serial", "apartment": 5} for i in range(30)]
    feats, *_ = run_features(rows)
    p = pair(feats[150], 3, "elevator")
    assert p["single_source"]
    assert p["breadth"] < 0.1
    assert p["excess"] < 0.5


def test_big_and_small_house_same_share():
    h = houses(apartments={1: 400, 2: 40})
    rows = background(40, 200, "sewer")
    # одинаковая доля: 1 инцидент на 40 квартир
    for i in range(10):
        rows.append({"day": 50 + i * 3, "house": 1, "topic": "sewer", "person": f"b{i}", "apartment": i * 30 + 1,
                     "closed": 50 + i * 3})
    rows.append({"day": 60, "house": 2, "topic": "sewer", "person": "s", "apartment": 3})
    feats, *_ = run_features(rows, h)
    big, small = pair(feats[90], 1, "sewer"), pair(feats[90], 2, "sewer")
    assert big["expected90"] > small["expected90"] * 5


def test_network_failure_does_not_raise_houses():
    rows = background(40, 200, "heating")
    for h in range(1, 7):
        for i in range(8):
            rows.append({"day": 80 + i % 2, "house": h, "topic": "heating", "person": f"n{h}_{i}",
                         "apartment": i + 1, "entrance": 1 + i % 4})
    feats, _, _, nets = run_features(rows)
    assert len(nets) == 1
    p = pair(feats[85], 1, "heating")
    assert p["scope"] == "network"
    assert p["excess"] < 0.3 and p["breadth"] == 0.0


def test_house_without_appeals_has_no_pairs_and_zero_risk():
    feats, *_ = run_features(background(40, 200, "roof") + _chronic())
    f = feats[100]
    assert pair(f, 999, "roof") is None
    f = f.assign(p=score.pair_prob(f, config.START_WEIGHTS))
    hr = score.house_risk(f, np.array(list(range(1, 41)) + [999]))
    row = hr[hr["house_id"] == 999].iloc[0]
    assert row["risk"] == 0.0 and row["status"] == "норма"


def test_features_do_not_depend_on_future():
    rows = background(40, 200, "roof") + _chronic()
    full, *_ = run_features(rows)
    cut, *_ = run_features([r for r in rows if r["day"] <= 80])
    a = full[80].sort_values(["house_id", "topic"]).reset_index(drop=True)
    b = cut[80].sort_values(["house_id", "topic"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b)


def test_chronic_outranks_mass_outage():
    rows = background(40, 200, "roof") + background(40, 200, "electric", seed=1) + _chronic() + [
        {"day": 95, "house": 2, "topic": "electric", "person": f"m{i}", "apartment": i + 1} for i in range(40)]
    feats, *_ = run_features(rows)
    f = feats[100]
    f = f.assign(p=score.pair_prob(f, config.START_WEIGHTS))
    hr = score.house_risk(f, np.arange(1, 41)).set_index("house_id")
    assert hr.loc[1, "rank"] < hr.loc[2, "rank"]
    assert hr.loc[1, "status"] != "норма"


# --------------------------------------------------------------------- риск
def test_contributions_sum_to_logit():
    row = {f: 0.5 for f in config.FEATURES}
    row.update(topic="roof", n_inc90=4, expected90=0.6, n_inc365=5)
    c = explain.contributions(row, config.START_WEIGHTS)
    z = config.BIAS + sum(x["contribution"] for x in c)
    p = float(score.pair_prob(pd.DataFrame([row]), config.START_WEIGHTS)[0])
    assert abs(1 / (1 + np.exp(-z)) - p) < 1e-3
    assert any("4" in r for r in explain.reasons(row, config.START_WEIGHTS))


def _marks(n, rng, signal="reopen"):
    X = rng.random((n, len(config.FEATURES)))
    df = pd.DataFrame(X, columns=config.FEATURES)
    df["y"] = (df[signal] > 0.5).astype(float)
    return df


def test_few_marks_do_not_change_weights():
    w, b = learn.fit(_marks(5, np.random.default_rng(0)))
    assert w == config.START_WEIGHTS and b == config.BIAS


def test_many_marks_move_the_right_weight():
    w, _ = learn.fit(_marks(400, np.random.default_rng(0)))
    delta = {f: w[f] - config.START_WEIGHTS[f] for f in config.FEATURES}
    assert delta["reopen"] > 0.5
    assert delta["reopen"] == max(delta.values())


def test_plan_returns_requested_number():
    df = pd.DataFrame({"house_id": range(1, 51), "rank": range(1, 51),
                       "district": ["А" if i % 2 else "Б" for i in range(50)]})
    groups = explain.plan(df, 20)
    assert sum(len(g["items"]) for g in groups) == 20
