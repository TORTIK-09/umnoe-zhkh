"""Новые темы: слова, которых не знает словарь и которые внезапно стали частыми.

Ruling: вместо кластеризации «неуверенных» обращений ищутся всплески лексики —
новая проблема часто попадает в существующую тему («домофон» → «подъезд») и
неуверенной не выглядит, а всплеск незнакомых слов виден всегда.
"""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import pandas as pd

from .. import config
from . import lexicon

WINDOW_DAYS = 60
MIN_RATIO = 6.0
MIN_LEN = 5
_STOP = set("""
здравствовать добрый день вечер утро уважаемый прошу просить пожалуйста спасибо заранее
который весь этот такой очень уже ещё еще только можно нужно надо когда быть мочь наш свой
дом квартира подъезд этаж улица адрес житель жилец человек управляющий компания заявка
обращение жалоба принять мера срочно сегодня вчера неделя месяц день сутки время год
""".split())


@dataclass
class Cluster:
    cluster_id: str
    appeal_ids: list[int]
    terms: list[str]
    first_seen: pd.Timestamp
    growth30: int = 0
    examples: list[str] = field(default_factory=list)


def discover(appeals: pd.DataFrame, as_of, stop_lemmas: set[str] | None = None) -> list[Cluster]:
    """appeals: appeal_id, registered_at, lemma_text, text. Только строки не позже as_of."""
    as_of = pd.Timestamp(as_of)
    a = appeals[appeals["registered_at"] <= as_of]
    if a.empty:
        return []
    stop = _STOP | set(stop_lemmas or ()) | set(lexicon.VOCAB)
    recent_from = as_of - pd.Timedelta(days=WINDOW_DAYS)
    old = a[a["registered_at"] <= recent_from]
    new = a[a["registered_at"] > recent_from]
    if len(old) < 500 or len(new) < config.NOVELTY_MIN_CLUSTER:
        return []

    def doc_freq(texts) -> Counter:
        c: Counter = Counter()
        for t in texts:
            c.update({w for w in t.split() if len(w) >= MIN_LEN and not w.isdigit() and w not in stop})
        return c

    df_old, df_new = doc_freq(old["lemma_text"]), doc_freq(new["lemma_text"])
    n_old, n_new = len(old), len(new)
    burst: dict[str, float] = {}
    for w, c in df_new.items():
        if c < config.NOVELTY_MIN_CLUSTER:
            continue
        ratio = (c / n_new) / ((df_old.get(w, 0) + 1.0) / n_old)
        if ratio >= MIN_RATIO:
            burst[w] = ratio
    if not burst:
        return []
    # обращения с ≥2 всплесковыми словами; слова, встречающиеся вместе, образуют тему
    docs: list[tuple[int, set[str]]] = []
    for aid, t in zip(new["appeal_id"], new["lemma_text"]):
        ws = {w for w in t.split() if w in burst}
        if len(ws) >= 2:
            docs.append((int(aid), ws))
    parent = {w: w for w in burst}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    co: Counter = Counter()
    for _, ws in docs:
        ws = sorted(ws)
        for i in range(len(ws)):
            for j in range(i + 1, len(ws)):
                co[(ws[i], ws[j])] += 1
    for (x, y), c in co.items():
        if c >= max(5, config.NOVELTY_MIN_CLUSTER // 3):
            parent[find(x)] = find(y)
    groups: dict[str, list[int]] = defaultdict(list)
    group_terms: dict[str, Counter] = defaultdict(Counter)
    for aid, ws in docs:
        roots = Counter(find(w) for w in ws)
        root, n = roots.most_common(1)[0]
        if n >= 2:
            groups[root].append(aid)
            group_terms[root].update(w for w in ws if find(w) == root)
    by_id = a.set_index("appeal_id")
    out: list[Cluster] = []
    for root, ids in groups.items():
        if len(ids) < config.NOVELTY_MIN_CLUSTER:
            continue
        terms = [w for w, _ in group_terms[root].most_common(8)]
        rows = by_id.loc[ids]
        cid = hashlib.md5(" ".join(sorted(terms[:3])).encode("utf-8")).hexdigest()[:10]
        out.append(Cluster(
            cluster_id=cid, appeal_ids=ids, terms=terms, first_seen=rows["registered_at"].min(),
            growth30=int((rows["registered_at"] > as_of - pd.Timedelta(days=30)).sum()),
            examples=[str(t)[:300] for t in rows["text"].head(5)],
        ))
    return sorted(out, key=lambda c: -len(c.appeal_ids))
