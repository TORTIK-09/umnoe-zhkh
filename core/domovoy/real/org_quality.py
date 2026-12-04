"""Проверка применимости ручной оценки к текущим исходникам и справочнику."""
import hashlib
import json
from pathlib import Path

from . import base

REVIEW = Path(__file__).with_name("uk_mentions_review.json")


def rows_hash(rows):
    digest = hashlib.sha256()
    for row in rows:
        digest.update((json.dumps(list(row), ensure_ascii=False, separators=(",", ":")) + "\n").encode())
    return digest.hexdigest()


def directory_hash(db):
    return rows_hash(db.execute("SELECT a.alias,o.org_id,o.name,o.type FROM o_aliases a JOIN o_orgs o USING(org_id) "
                                "ORDER BY a.alias"))


def verified_audit(db, datasets):
    if datasets is None or not REVIEW.exists():
        return None
    review = json.loads(REVIEW.read_text(encoding="utf-8"))
    if directory_hash(db) != review["directory_sha256"]:
        return None
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='o_mention_population'").fetchone():
        return None
    population = db.execute("SELECT size, sha256 FROM o_mention_population").fetchone()
    if not population or tuple(population) != (review["population"], review.get("population_sha256")):
        return None
    for name in (base.APPEALS_FILE, base.NADZOR_FILE):
        path = Path(datasets) / name
        if not path.is_file():
            return None
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != review["source_sha256"][name]:
                return None
    return {key: review[key] for key in ("total", "correct", "incorrect", "unclear", "population", "seed", "review_note")}
