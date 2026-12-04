"""Reproduce the sample. From the project root: PYTHONPATH=core .venv/bin/python tests/real/sample_uk_mentions.py"""
import argparse
import collections
import json
import re
import random
import sqlite3
from pathlib import Path

import openpyxl

from domovoy.real import base, orgs, org_quality

SEED = 20261205
ROOT = Path(__file__).resolve().parents[2]


def sample(db_path=ROOT / "data/spec03/uk-rating.sqlite3"):
    db = sqlite3.connect(Path(db_path).resolve().as_uri() + '?mode=ro', uri=True)
    links = {alias: (org_id, name) for alias, org_id, name in db.execute(
        "SELECT a.alias,o.org_id,o.name FROM o_aliases a JOIN o_orgs o USING(org_id) WHERE o.type='uk'")}
    protocol_links = dict(db.execute("SELECT l.protocol_id,o.org_id FROM o_protocol_org l JOIN o_orgs o USING(org_id) WHERE o.type='uk'"))
    digest = org_quality.directory_hash(db)
    db.close()
    r = base.load()
    population = {}
    for a in r.appeals.itertuples():
        names, direct, _ = orgs.answer_mentions(a.answer or "", a.address_raw)
        keys = {orgs.normalize(s) for s in names} | direct
        providers = orgs.service_providers(a.answer or "")
        if providers:
            providers -= {orgs.normalize(m[1]) for m in base.UK_DIRECT.finditer(a.answer or "")}
        for key in (keys - providers) & links.keys():
            population["answer", a.appeal_id, key] = links[key]
    for p in r.protocols.itertuples():
        key = orgs.normalize(p.org_raw)
        if p.protocol_id in protocol_links and key in links and links[key][0] == protocol_links[p.protocol_id]:
            population["protocol", p.protocol_id, key] = links[key]
    review = json.loads(org_quality.REVIEW.read_text(encoding="utf-8"))
    seen = {(src, doc) for src, ids in review.get("development_documents", {}).items() for doc in ids}
    chosen = random.Random(SEED).sample(sorted(key for key in population if key[:2] not in seen), 100)
    return r, digest, population, chosen


def journal_surnames(workbook):
    """Derive the vocabulary in memory. Report counts and never log or persist the words."""
    book = openpyxl.load_workbook(workbook, read_only=True, data_only=True)
    words = set()
    try:
        # The second sheet participates only in this privacy test, never in the published data.
        for sheet, (subject, officer) in zip(book.worksheets[:2], ((7, 8), (6, 7)), strict=True):
            for row in sheet.iter_rows(min_row=3, values_only=True):
                for col in (subject, officer):
                    text = str(row[col] or "")
                    words.update(m[1].casefold() for m in base._OFFICIAL.finditer(text))
                    if person := base.full_person(text):
                        words.add(person[1].casefold())
                    if col == officer:
                        words.update(m[0].casefold() for m in re.finditer(r"\b[А-ЯЁ][а-яё]{2,}\b", text))
    finally:
        book.close()
    return words


def check_publication_privacy(db_path, exports=()):
    from contextlib import closing

    surnames = journal_surnames(base.DATASETS / base.NADZOR_FILE)
    # A surname can also be the literal street name. Recognize only exact addresses from the house catalog.
    _, houses, _, _ = base.load_appeals()
    addresses = dict(zip(houses.house_id, houses.address))
    counts = collections.Counter()
    counts["journal_surnames"] = len(surnames)

    def inspect(value, house=None):
        if not isinstance(value, str) or not surnames.intersection(re.findall(r"[а-яё]+", value.casefold())):
            return
        if house is not None and value == addresses.get(int(house)):
            counts["verified_street_addresses"] += 1
        else:
            counts["unexplained_matches"] += 1

    with closing(sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for table, in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND "
                                 "(name GLOB 'o_*' OR name='r_protocols')"):
            if table == "o_card_houses":
                for house, address in db.execute("SELECT house_id,address FROM o_card_houses"):
                    inspect(address, house)
            else:
                for row in db.execute('SELECT * FROM "' + table.replace('"', '""') + '"'):
                    for value in row:
                        inspect(value)
    for path in map(Path, exports):
        text = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".html":
            payload = re.search(r'<script id="uk-report" type="application/json">(.*?)</script>', text, re.S)
            if not payload:
                raise ValueError("Missing embedded rating data")
            data = json.loads(payload[1])
            for house, address in (data.get("details") or {}).pop("addresses", {}).items():
                inspect(address, house)
            inspect(json.dumps(data, ensure_ascii=False))
            inspect(text[:payload.start()] + text[payload.end():])
        else:
            inspect(text)
    return counts


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=ROOT / "data/spec03/uk-rating.sqlite3")
    parser.add_argument("--check-privacy", action="store_true")
    parser.add_argument("--export", type=Path, action="append", default=[])
    args = parser.parse_args()
    if args.check_privacy:
        counts = check_publication_privacy(args.db, args.export)
        print(dict(counts))
        raise SystemExit(bool(counts["unexplained_matches"]))
    r, digest, population, chosen = sample(args.db)
    print('seed', SEED, 'population', len(population), 'sha256', digest)
    for i, key in enumerate(chosen, start=1):
        print(i, key[0], key[1], population[key][0], sep='\t')
