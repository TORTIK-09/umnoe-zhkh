import pandas as pd
import pytest

from domovoy.config import SimConfig
from domovoy.sim.city import build_city
from domovoy.sim.world import SCENARIO_KINDS, simulate

CFG = SimConfig(seed=5, n_houses=120, days=240)


@pytest.fixture(scope="module")
def city():
    return build_city(CFG)


@pytest.fixture(scope="module")
def world(city):
    return simulate(city, CFG)


def test_tables_and_columns(world):
    assert {"defect_id", "house_id", "kind", "level", "onset", "fixed_at", "stages"} <= set(world.defects.columns)
    assert {"event_id", "house_id", "topic", "subtopic", "start", "source", "defect_id", "net_id",
            "fixed_properly", "closed_at"} <= set(world.events.columns)
    assert {"raw_id", "event_id", "person_id", "house_id", "apartment", "entrance", "topic", "subtopic",
            "extra_topic", "registered_at", "event_date", "channel", "kind", "duplicate_of",
            "closed_at"} <= set(world.raw_appeals.columns)
    assert {"person_id", "house_id", "apartment", "fio", "phone", "email", "handle", "style",
            "verbosity"} <= set(world.people.columns)
    assert {"scenario_id", "step", "kind", "house_id", "node_id", "start", "end", "params"} <= set(world.scenarios.columns)
    assert world.raw_appeals["raw_id"].is_unique
    assert world.raw_appeals["registered_at"].is_monotonic_increasing
    assert set(world.raw_appeals["kind"]) <= {"problem", "thanks", "question", "neighbors", "collective", "duplicate"}
    assert set(world.events["source"]) <= {"defect", "background", "outage", "network", "warranty", "serial", "new_topic"}
    assert set(world.raw_appeals["channel"]) == {"portal", "dispatch", "email", "social", "uk_journal"}


def test_all_scenario_kinds_present(world):
    kinds = set(world.scenarios["kind"])
    assert kinds == set(SCENARIO_KINDS)
    assert world.scenarios["step"].between(1, 8).all()
    assert set(world.scenarios["step"]) == set(range(1, 9))


def test_defect_kinds(world):
    assert set(world.defects["kind"]) == {"roof_chain", "heating_riser", "sewer_basement", "elevator_wear",
                                          "wiring", "water_pressure", "structural"}
    assert set(world.defects["level"]) <= {"house", "entrance"}
    assert world.defects["house_id"].is_unique


def test_mass_outage_house_has_no_defect(world):
    sc = world.scenarios[world.scenarios["kind"] == "mass_outage"]
    assert len(sc) >= 1
    defect_houses = set(world.defects["house_id"])
    for row in sc.itertuples():
        assert row.house_id not in defect_houses
        ev = world.events[(world.events["house_id"] == row.house_id) & (world.events["source"] == "outage")]
        n = world.raw_appeals["event_id"].isin(ev["event_id"]).sum()
        assert 20 <= n <= 75  # 20–60 обращений + дубли в других каналах


def test_serial_complainer(world):
    sc = world.scenarios[world.scenarios["kind"] == "serial_complainer"]
    assert len(sc) >= 1
    for row in sc.itertuples():
        pid = row.params["person_id"]
        assert (world.raw_appeals["person_id"] == pid).sum() >= 25


def test_network_failure_hits_node(world, city):
    sc = world.scenarios[world.scenarios["kind"] == "network_failure"]
    assert len(sc) >= 1
    ev = world.events[world.events["source"] == "network"]
    assert ev["net_id"].notna().all()
    col = {"heat": "heat_node", "water": "water_section"}
    for row in sc.itertuples():
        e = ev[ev["net_id"] == row.params["net_id"]]
        assert e["house_id"].nunique() >= 4
        nodes = city.houses.set_index("house_id").loc[e["house_id"], col[row.params["net_kind"]]]
        assert nodes.nunique() == 1 and nodes.iloc[0] == row.node_id
        assert (e["start"].max() - e["start"].min()) <= pd.Timedelta(days=2)
        per_house = world.raw_appeals[world.raw_appeals["event_id"].isin(e["event_id"])].groupby("house_id").size()
        assert per_house.min() >= 3


def test_no_events_after_fix(world):
    fixed = world.defects[world.defects["fixed_at"].notna()]
    assert len(fixed) >= 1
    for d in fixed.itertuples():
        ev = world.events[world.events["defect_id"] == d.defect_id]
        assert len(ev) >= 1
        assert (ev["start"].dt.date <= d.fixed_at).all()


def test_volume_proportion(world):
    # 60–100 тыс. при 1500 домах и 540 днях -> та же плотность на «дом-день» в малом городе
    density = len(world.raw_appeals) / (CFG.n_houses * CFG.days)
    assert 60000 / (1500 * 540) <= density <= 100000 / (1500 * 540)


def test_volume_not_trivially_separable(world, city):
    counts = world.raw_appeals.groupby("house_id").size()
    counts = counts.reindex(city.houses["house_id"], fill_value=0)
    defect_houses = set(world.defects["house_id"])
    top = counts.sort_values(ascending=False).head(len(defect_houses)).index
    share = len(set(top) & defect_houses) / len(defect_houses)
    assert share < 0.7  # топ по объёму не совпадает с дефектными домами


def test_duplicates_and_extras(world):
    ra = world.raw_appeals
    dup = ra[ra["kind"] == "duplicate"]
    assert len(dup) > 0 and dup["duplicate_of"].notna().all()
    orig = ra.set_index("raw_id").loc[dup["duplicate_of"].astype(int)]
    assert (orig["person_id"].to_numpy() == dup["person_id"].to_numpy()).all()
    assert (orig["channel"].to_numpy() != dup["channel"].to_numpy()).all()
    assert ra["extra_topic"].notna().sum() > 0
    assert (ra["topic"] == "new_intercom").sum() >= 15
    assert (ra.loc[ra["kind"] == "collective"].groupby("event_id").size() >= 5).all()


def test_new_topic_only_in_two_districts_and_late(world, city):
    ra = world.raw_appeals[world.raw_appeals["topic"] == "new_intercom"]
    districts = city.houses.set_index("house_id").loc[ra["house_id"], "district"].unique()
    assert len(districts) <= 2
    start = pd.Timestamp(CFG.start) + pd.Timedelta(days=int(CFG.days * 0.6))
    assert ra["registered_at"].min() >= start


def test_bad_uk_formal_closures(world, city):
    ev = world.events.merge(city.houses[["house_id", "uk_id"]], on="house_id")
    ev = ev.merge(city.uks[["uk_id", "quality"]], on="uk_id")
    ev = ev[ev["source"].isin(["background", "defect"])]
    bad = ev[ev["quality"] < 0.4]["fixed_properly"].mean()
    good = ev[ev["quality"] >= 0.6]["fixed_properly"].mean()
    assert bad < 0.55 and good > 0.8


def test_deterministic(world, city):
    other = simulate(build_city(CFG), CFG)
    pd.testing.assert_frame_equal(world.raw_appeals, other.raw_appeals)
    pd.testing.assert_frame_equal(world.events, other.events)
    pd.testing.assert_frame_equal(world.people, other.people)
    assert world.scenarios.to_dict("records") == other.scenarios.to_dict("records")
