import hashlib
import json
import sqlite3

from domovoy.real import base, org_quality


def test_audit_requires_same_sources_and_same_directory(tmp_path, monkeypatch):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE o_mention_population (size,sha256);
        INSERT INTO o_mention_population VALUES (1000,'verified sample');
        CREATE TABLE o_orgs (org_id,name,type);
        CREATE TABLE o_aliases (alias,org_id);
        INSERT INTO o_orgs VALUES (1,'УК Тест','uk');
        INSERT INTO o_aliases VALUES ('УК ТЕСТ',1);
    """)
    review = {"total": 100, "correct": 85, "incorrect": 10, "unclear": 5, "population": 1000, "seed": 42,
              "review_note": "Reviewed", "population_sha256": "verified sample",
              "directory_sha256": org_quality.directory_hash(db), "source_sha256": {}}
    for name in (base.APPEALS_FILE, base.NADZOR_FILE):
        file = tmp_path / name
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_bytes(b"fixture")
        review["source_sha256"][name] = hashlib.sha256(b"fixture").hexdigest()
    audit = tmp_path / "review.json"
    audit.write_text(json.dumps(review))
    monkeypatch.setattr(org_quality, "REVIEW", audit)
    assert org_quality.verified_audit(db, tmp_path)["correct"] == 85
    with db:
        db.execute("UPDATE o_orgs SET type='other'")
        assert org_quality.verified_audit(db, tmp_path) is None
        db.execute("UPDATE o_orgs SET type='uk'")
    db.execute("UPDATE o_mention_population SET sha256='different documents'")
    assert org_quality.verified_audit(db, tmp_path) is None
    db.execute("UPDATE o_mention_population SET sha256='verified sample'")
    (tmp_path / base.NADZOR_FILE).write_bytes(b"other")
    assert org_quality.verified_audit(db, tmp_path) is None
    db.close()
