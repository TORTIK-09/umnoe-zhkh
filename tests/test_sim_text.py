import filecmp
import json
import re

import pandas as pd
import pytest

from domovoy.config import SimConfig
from domovoy.sim import phrases
from domovoy.sim.channels import write_dataset
from domovoy.sim.city import build_city
from domovoy.sim.world import simulate
from domovoy.topics import TOPICS

CFG = SimConfig(seed=5, n_houses=120, days=240)
INPUT_FILES = ["portal.csv", "dispatch.csv", "email.jsonl", "social.jsonl", "uk_journal.csv",
               "houses.csv", "uks.csv", "networks.csv", "weather.csv", "street_aliases.csv",
               "uk_history.csv"]
TRUTH_FILES = ["appeals.csv", "defects.json", "events.csv", "scenarios.json"]


@pytest.fixture(scope="module")
def ds(tmp_path_factory):
    out = tmp_path_factory.mktemp("ds")
    city = build_city(CFG)
    world = simulate(city, CFG)
    write_dataset(city, world, CFG, out)
    return city, world, out


def _jsonl(path):
    with open(path, encoding="utf-8") as f:
        return pd.DataFrame([json.loads(line) for line in f])


def _texts(out):
    """source_key -> текст обращения, как он лежит во входных файлах."""
    res = {}
    p = pd.read_csv(out / "input/portal.csv", dtype=str, keep_default_na=False)
    res.update({f"portal:{i}": t for i, t in zip(p["id"], p["text"])})
    d = pd.read_csv(out / "input/dispatch.csv", dtype=str, keep_default_na=False)
    res.update({f"dispatch:{i}": t for i, t in zip(d["ticket"], d["note"])})
    e = _jsonl(out / "input/email.jsonl")
    res.update({f"email:{i}": t for i, t in zip(e["message_id"], e["body"])})
    s = _jsonl(out / "input/social.jsonl")
    res.update({f"social:{i}": t for i, t in zip(s["post_id"], s["text"])})
    u = pd.read_csv(out / "input/uk_journal.csv", dtype=str, keep_default_na=False)
    res.update({f"uk_journal:{i}": t for i, t in zip(u["num"], u["description"])})
    return res


def test_phrase_bank_complete():
    for code, topic in TOPICS.items():
        for sub in topic.subtopics:
            bank = phrases.DESCRIPTIONS[(code, sub)]
            assert len(bank.normal) >= 8, (code, sub)
            assert len(bank.heldout) >= 3, (code, sub)
            assert len(bank.terse) >= 3, (code, sub)
            assert not set(bank.normal) & set(bank.heldout)
    assert len(phrases.DESCRIPTIONS[("new_intercom", "smart_intercom")].normal) >= 8


def test_files_and_columns(ds):
    _, _, out = ds
    for name in INPUT_FILES:
        assert (out / "input" / name).stat().st_size > 0, name
    for name in TRUTH_FILES:
        assert (out / "truth" / name).stat().st_size > 0, name
    cols = {
        "portal.csv": "id,created_at,category,address,apartment,fio,phone,email,text,status,closed_at",
        "dispatch.csv": "ticket,datetime,addr,kv,phone,note,state,closed",
        "uk_journal.csv": "uk_id,num,date,house_id,flat,uk_category,description,opened,closed,result",
        "networks.csv": "house_id,heat_node,water_section",
        "weather.csv": "date,temp,precip",
        "street_aliases.csv": "street,old_name",
        "uks.csv": "uk_id,name",
        "uk_history.csv": "house_id,uk_id,from_date",
    }
    for name, header in cols.items():
        df = pd.read_csv(out / "input" / name, dtype=str)
        assert ",".join(df.columns) == header, name
        assert len(df) > 0, name
    assert list(_jsonl(out / "input/email.jsonl").columns) == ["message_id", "date", "from_name", "from_email", "subject", "body"]
    assert list(_jsonl(out / "input/social.jsonl").columns) == ["post_id", "ts", "handle", "text"]
    truth = pd.read_csv(out / "truth/appeals.csv")
    assert list(truth.columns) == ["source_key", "raw_id", "house_id", "person_id", "event_id", "topic",
                                   "subtopic", "extra_topic", "kind", "heldout", "duplicate_of"]


def test_no_hidden_truth_in_input(ds):
    _, _, out = ds
    forbidden = {"topic", "subtopic", "event_id", "quality", "defect_id", "person_id", "raw_id", "heldout", "kind"}
    for path in (out / "input").iterdir():
        if path.suffix == ".csv":
            columns = set(pd.read_csv(path, nrows=1).columns)
        else:
            columns = set(_jsonl(path).columns)
        assert not columns & forbidden, path.name
    portal = pd.read_csv(out / "input/portal.csv", dtype=str)
    names = {t.name for t in TOPICS.values()}
    assert set(portal["category"].dropna()) <= names


def test_source_keys_cover_all_channels(ds):
    _, world, out = ds
    truth = pd.read_csv(out / "truth/appeals.csv")
    texts = _texts(out)
    assert len(truth) == len(world.raw_appeals) == len(texts)
    assert set(truth["source_key"]) == set(texts)
    assert set(truth["source_key"].str.split(":").str[0]) == {"portal", "dispatch", "email", "social", "uk_journal"}
    assert all(len(t.strip()) > 0 for t in texts.values())


def test_portal_category_wrong_about_quarter(ds):
    _, _, out = ds
    truth = pd.read_csv(out / "truth/appeals.csv")
    portal = pd.read_csv(out / "input/portal.csv", dtype=str)
    portal["source_key"] = "portal:" + portal["id"]
    m = portal.merge(truth, on="source_key")
    m = m[m["topic"].isin(TOPICS)]
    right = m["category"] == m["topic"].map(lambda c: TOPICS[c].name)
    assert 0.65 <= right.mean() <= 0.85


def test_typo_share(ds):
    _, world, out = ds
    meta = json.loads((out / "truth/meta.json").read_text(encoding="utf-8"))
    assert 0.10 <= meta["typo_share"] <= 0.40


def test_house_number_in_structured_addresses(ds):
    _, _, out = ds
    portal = pd.read_csv(out / "input/portal.csv", dtype=str, keep_default_na=False)
    dispatch = pd.read_csv(out / "input/dispatch.csv", dtype=str, keep_default_na=False)
    for col in (portal["address"], dispatch["addr"]):
        share = col.str.contains(r"\d|дом").mean()
        assert 0.90 <= share < 1.0  # и адреса без дома тоже есть


def test_heldout_only_in_last_quarter(ds):
    _, world, out = ds
    truth = pd.read_csv(out / "truth/appeals.csv")
    reg = world.raw_appeals.set_index("raw_id")["registered_at"]
    cutoff = pd.Timestamp(CFG.start) + pd.Timedelta(days=CFG.days * 0.75)
    held = truth[truth["heldout"]]
    assert len(held) > 50
    assert (reg.loc[held["raw_id"]] >= cutoff).all()
    # отложенные формулировки буквально не встречаются в ранних текстах
    texts = _texts(out)
    early = truth[reg.loc[truth["raw_id"]].to_numpy() < cutoff]
    blob = "\n".join(texts[k] for k in early["source_key"]).lower().replace("ё", "е")
    for bank in phrases.DESCRIPTIONS.values():
        for phrase in bank.heldout:
            assert phrase.lower().replace("ё", "е") not in blob, phrase


def test_old_street_name_used(ds):
    city, _, out = ds
    alias = city.street_aliases.iloc[0]
    portal = pd.read_csv(out / "input/portal.csv", dtype=str, keep_default_na=False)
    street_rows = portal[portal["address"].str.lower().str.contains(alias["street"].lower()[:5])
                         | portal["address"].str.lower().str.contains(alias["old_name"].lower()[:5])]
    old = portal["address"].str.lower().str.contains(alias["old_name"].lower()[:5])
    assert old.sum() >= 1
    assert 0.1 <= old.sum() / len(street_rows) <= 0.5


def test_date_formats(ds):
    _, _, out = ds
    portal = pd.read_csv(out / "input/portal.csv", dtype=str, keep_default_na=False)
    assert portal["created_at"].str.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$").all()
    dispatch = pd.read_csv(out / "input/dispatch.csv", dtype=str, keep_default_na=False)
    assert dispatch["datetime"].str.match(r"^\d\d\.\d\d\.\d{4} \d\d:\d\d$").all()
    assert dispatch.loc[dispatch["closed"] != "", "closed"].str.match(r"^\d\d\.\d\d\.\d{4} \d\d:\d\d$").all()
    uk = pd.read_csv(out / "input/uk_journal.csv", dtype=str, keep_default_na=False)
    assert uk["date"].str.match(r"^\d{4}-\d\d-\d\d$").all()
    social = _jsonl(out / "input/social.jsonl")
    assert pd.api.types.is_integer_dtype(social["ts"])
    email = _jsonl(out / "input/email.jsonl")
    assert email["date"].str.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$").all()


def test_text_variety_and_facts(ds):
    _, _, out = ds
    texts = list(_texts(out).values())
    assert len(set(texts)) / len(texts) > 0.85
    blob = "\n".join(texts).lower()
    for marker in ["третий день", "подъезд", "этаж", "прокуратур", "ребён", "повторн", "гвс", "кв"]:
        assert marker in blob, marker
    assert sum(1 for t in texts if t.isupper() and len(t) > 20) > 5
    assert sum(1 for t in texts if re.search(r"[а-я]", t) and t == t.lower()) > 50


def test_collective_letters_are_copies(ds):
    _, world, out = ds
    truth = pd.read_csv(out / "truth/appeals.csv")
    texts = _texts(out)
    coll = truth[(truth["kind"] == "collective") & truth["source_key"].str.startswith("portal:")]
    assert len(coll) >= 2
    for _, grp in coll.groupby("event_id"):
        if len(grp) >= 2:
            assert len({texts[k] for k in grp["source_key"]}) == 1


def test_truth_json(ds):
    _, world, out = ds
    scenarios = json.loads((out / "truth/scenarios.json").read_text(encoding="utf-8"))
    assert {"scenario_id", "step", "kind", "house_id", "node_id", "start", "end", "params"} <= set(scenarios[0])
    assert len(scenarios) == len(world.scenarios)
    defects = json.loads((out / "truth/defects.json").read_text(encoding="utf-8"))
    assert {"defect_id", "house_id", "kind", "level", "onset", "fixed_at", "stages"} <= set(defects[0])
    assert re.match(r"^\d{4}-\d\d-\d\d$", defects[0]["onset"])


def test_dataset_deterministic(ds, tmp_path):
    _, _, out = ds
    city = build_city(CFG)
    write_dataset(city, simulate(city, CFG), CFG, tmp_path)
    for sub, names in (("input", INPUT_FILES), ("truth", TRUTH_FILES)):
        match, mismatch, errors = filecmp.cmpfiles(out / sub, tmp_path / sub, names, shallow=False)
        assert not mismatch and not errors, (mismatch, errors)
