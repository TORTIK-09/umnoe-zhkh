"""Понимание обращения: словарь + обучаемый линейный классификатор.

Классификатор обучается «вперёд»: обращения каждого квартала размечает модель,
обученная только на более ранних данных. Первый квартал — один словарь.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.sparse import hstack
from sklearn.feature_extraction.text import HashingVectorizer, TfidfVectorizer
from sklearn.linear_model import SGDClassifier

from .. import config
from ..topics import TOPICS, TOPIC_NAMES
from . import facts as facts_mod
from . import lexicon
from . import normalize as nz

CLASSES = list(TOPICS)
_CLS_IDX = {c: i for i, c in enumerate(CLASSES)}
_NAME_TO_CODE = {v.lower(): k for k, v in TOPIC_NAMES.items()}
MAX_TRAIN = 45_000


@dataclass
class Parsed:
    hits: list
    scores: dict
    lemma_text: str
    clean_text: str
    pairs: list
    facts: facts_mod.Facts


def parse(text: str) -> Parsed:
    text = text if isinstance(text, str) else ""
    sents = lexicon.sentences(text)
    hits = lexicon.match_sentences(sents)
    pairs = [p for s in sents for p in s]
    return Parsed(
        hits=hits,
        scores=lexicon.scores(hits),
        lemma_text=" ".join(l for _, l in pairs),
        clean_text=nz.clean(text),
        pairs=pairs,
        facts=facts_mod.extract(text),
    )


def _lex_vector(scores: dict) -> np.ndarray:
    v = np.zeros(len(CLASSES))
    for t, s in scores.items():
        v[_CLS_IDX[t]] = s
    return v


def _lex_top(scores: dict) -> tuple[str | None, float, float]:
    if not scores:
        return None, 0.0, 0.0
    items = sorted(scores.items(), key=lambda kv: -kv[1])
    s1 = items[0][1]
    s2 = items[1][1] if len(items) > 1 else 0.0
    return items[0][0], s1, s1 / (s1 + s2 + 1.0)


def analyze(text: str) -> dict:
    """Разбор одного текста только словарём (без обученной модели и контекста)."""
    return _decide(parse(text), None)[0]


def _own_evidence(p: Parsed, model_p: np.ndarray | None) -> tuple[np.ndarray, bool]:
    """Вероятности тем по самому тексту. Второе значение — есть ли вообще опора."""
    lex = _lex_vector(p.scores)
    lex_topic, s1, lex_conf = _lex_top(p.scores)
    has_lex = lex.sum() > 0
    if model_p is not None and has_lex:
        return 0.55 * model_p + 0.45 * (lex / lex.sum()), True
    if model_p is not None:
        ok = model_p.max() >= config.UNCERTAIN_CONF and CLASSES[int(model_p.argmax())] != "other"
        return model_p.copy(), bool(ok)
    if has_lex:
        # только словарь: уверенность — отрыв лидера от второго
        prob = np.full(len(CLASSES), (1 - lex_conf) / (len(CLASSES) - 1))
        prob[_CLS_IDX[lex_topic]] = lex_conf if s1 >= 2.0 else min(lex_conf, 0.4)
        return prob, True
    prob = np.full(len(CLASSES), 0.8 / (len(CLASSES) - 1))
    prob[_CLS_IDX["other"]] = 0.2
    return prob, False


def _decide(p: Parsed, model_p: np.ndarray | None, model_terms: list[str] | None = None,
            category: str | None = None, ctx: dict[str, int] | None = None) -> tuple[dict, float]:
    """Возвращает (разбор, уверенность по самому тексту без контекста дома)."""
    prob, grounded = _own_evidence(p, model_p)
    if category:                       # категория, выбранная жителем на портале: шумная подсказка
        a = 0.3 if grounded else 0.6
        one = np.zeros(len(CLASSES))
        one[_CLS_IDX[category]] = 1.0
        prob = (1 - a) * prob + a * one
        grounded = True
    own_conf = float(prob.max()) if grounded else 0.0
    own_topic = CLASSES[int(prob.argmax())]
    if ctx:                            # что в этом доме сообщали в последние дни
        n = sum(ctx.values())
        a = min(0.35, 0.12 * n) if grounded and own_topic != "other" else min(0.6, 0.25 * n)
        cd = np.zeros(len(CLASSES))
        for t, c in ctx.items():
            cd[_CLS_IDX[t]] = c / n
        prob = (1 - a) * prob + a * cd
    prob = prob / prob.sum()
    order = np.argsort(-prob)
    topic = CLASSES[order[0]]
    conf = float(prob[order[0]])
    topic2, conf2 = None, 0.0
    cands = sorted(((s, t) for t, s in p.scores.items() if t != topic), reverse=True)
    for s, t in cands:
        if s >= 3.0 and lexicon.best_subtopic(p.hits, t) and TOPICS[t].inspectable:
            topic2, conf2 = t, float(max(prob[_CLS_IDX[t]], config.SECOND_TOPIC_CONF))
            break
    chosen = {topic, topic2}
    terms: list[tuple[str, str]] = []
    seen = set()
    for h in sorted(p.hits, key=lambda h: -h.weight):
        if h.topic in chosen:
            for w in h.term.split():
                if len(w) > 2 and w not in seen:
                    seen.add(w)
                    terms.append((w, h.topic))
    for w in model_terms or []:
        if w not in seen and len(w) > 2:
            seen.add(w)
            terms.append((w, topic))
    uncertain = conf < config.UNCERTAIN_CONF or (not grounded and not ctx)
    f = p.facts
    return {
        "topic": topic, "subtopic": lexicon.best_subtopic(p.hits, topic), "conf": round(conf, 4),
        "topic2": topic2, "conf2": round(conf2, 4), "terms": terms[:10],
        "relevant": bool(TOPICS[topic].inspectable), "uncertain": bool(uncertain),
        "n_hits": len(p.hits),
        "f_duration": f.duration_days, "f_place": f.place, "f_entrance": f.entrance,
        "f_repeat": f.repeat, "f_danger": f.danger, "f_vulnerable": f.vulnerable,
        "f_escalation": f.escalation, "f_blames_uk": f.blames_uk,
    }, (own_conf if own_topic == topic else 0.0)


def _weak_label(p: Parsed, category: str | None, ctx: dict[str, int] | None) -> tuple[str | None, float]:
    """Слабая метка для обучения и её вес."""
    lex_topic, s1, lex_conf = _lex_top(p.scores)
    if lex_topic and s1 >= 2.5 and lex_conf >= 0.55:
        return lex_topic, 1.0
    if category:
        return category, 0.7
    if ctx:
        n = sum(ctx.values())
        t, c = max(ctx.items(), key=lambda kv: kv[1])
        if n >= 2 and c / n >= 0.7:
            return t, 0.6
    if not p.scores:
        return "other", 0.2
    return None, 0.0


class Features:
    """Признаки текста считаются один раз на весь набор.

    Здесь нет обучения: слова и буквенные n-граммы только нумеруются (без IDF и без меток),
    поэтому причинность не нарушается — веса модели учатся строго на прошлом.
    """

    def __init__(self, lemma_texts: list[str], clean_texts: list[str]) -> None:
        self.wv = TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=80_000, use_idf=False,
                                  sublinear_tf=True, token_pattern=r"\S+")
        self.cv = HashingVectorizer(analyzer="char_wb", ngram_range=(3, 5), n_features=2 ** 18,
                                    alternate_sign=False, norm="l2")
        self.Xw = self.wv.fit_transform(lemma_texts).tocsr()
        self.X = hstack([self.Xw, self.cv.transform(clean_texts)]).tocsr()
        self.n_word = self.Xw.shape[1]
        self.word_names = np.array(self.wv.get_feature_names_out())


class Model:
    def __init__(self, feats: Features) -> None:
        self.f = feats
        self.clf = SGDClassifier(loss="log_loss", alpha=2e-5, max_iter=12, tol=1e-3,
                                 random_state=0)
        self.ok = False

    def fit(self, idx, labels, weights) -> "Model":
        if len(set(labels)) < 3 or len(labels) < 200:
            return self
        self.clf.fit(self.f.X[idx], labels, sample_weight=np.asarray(weights))
        self.ok = True
        return self

    def predict(self, idx):
        """Вероятности по CLASSES и по 3 слова с наибольшим вкладом в выбранный класс."""
        X, Xw = self.f.X[idx], self.f.Xw[idx]
        # softmax по решающей функции: спокойнее, чем нормированные сигмоиды «один против всех»
        z = self.clf.decision_function(X)
        z = z - z.max(axis=1, keepdims=True)
        e = np.exp(z)
        raw = e / e.sum(axis=1, keepdims=True)
        prob = np.zeros((X.shape[0], len(CLASSES)))
        for j, c in enumerate(self.clf.classes_):
            prob[:, _CLS_IDX[c]] = raw[:, j]
        cls_row = {c: j for j, c in enumerate(self.clf.classes_)}
        top = prob.argmax(axis=1)
        words: list[list[str]] = []
        coef = self.clf.coef_[:, : self.f.n_word]
        for i in range(X.shape[0]):
            row = Xw.getrow(i)
            j = cls_row.get(CLASSES[top[i]])
            if j is None or row.nnz == 0:
                words.append([])
                continue
            contrib = row.data * coef[j, row.indices]
            best = np.argsort(-contrib)[:3]
            words.append([self.f.word_names[row.indices[k]] for k in best if contrib[k] > 0])
        return prob, words


def _period_starts(first: pd.Timestamp, last: pd.Timestamp, months: int) -> list[pd.Timestamp]:
    start = pd.Timestamp(first.year, first.month, 1)
    out = []
    while start <= last:
        out.append(start)
        start = start + pd.DateOffset(months=months)
    return out


CONTEXT_DAYS = 5
CONTEXT_MIN_CONF = 0.6


def understand(appeals: pd.DataFrame, period_months: int = config.CLASSIFIER_PERIOD_MONTHS,
               corrections: dict[int, str] | None = None) -> pd.DataFrame:
    """Добавляет к обращениям тему, подтему, уверенность, слова-основания и факты.

    Обращения идут по времени. Модель каждого периода обучена только на более ранних;
    контекст дома — только уже зарегистрированные обращения того же дома.
    """
    df = appeals.sort_values("registered_at", kind="stable").reset_index(drop=True)
    if len(df) == 0:
        return df
    corrections = corrections or {}
    parsed = [parse(t) for t in df["text"].tolist()]
    raw_cat = df["source_category"].tolist() if "source_category" in df else [None] * len(df)
    cats = [_NAME_TO_CODE.get(c.strip().lower()) if isinstance(c, str) else None for c in raw_cat]
    ids = df["appeal_id"].tolist()
    lemma_texts = [p.lemma_text for p in parsed]
    clean_texts = [p.clean_text for p in parsed]
    reg = df["registered_at"].to_numpy()
    when = df["registered_at"].tolist()
    if "house_id" in df and "confident_address" in df:
        house = [int(h) if (not pd.isna(h) and ok) else None
                 for h, ok in zip(df["house_id"], df["confident_address"])]
    else:
        house = [None] * len(df)
    rows: list[dict | None] = [None] * len(df)
    labels: list[str | None] = [None] * len(df)
    weights = np.zeros(len(df))
    recent: dict[int, list] = {}
    window = pd.Timedelta(days=CONTEXT_DAYS)
    feats = Features(lemma_texts, clean_texts)
    starts = _period_starts(df["registered_at"].min(), df["registered_at"].max(), period_months)
    for k, start in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else pd.Timestamp.max
        idx = np.where((reg >= np.datetime64(start)) & (reg < np.datetime64(end)))[0]
        if len(idx) == 0:
            continue
        model = None
        if k > 0:
            tr = [i for i in np.where(reg < np.datetime64(start))[0] if labels[i]]
            tr = tr[-MAX_TRAIN:]
            tr = np.asarray(tr, dtype=np.int64)
            m = Model(feats).fit(tr, [labels[i] for i in tr], weights[tr]) if len(tr) else Model(feats)
            model = m if m.ok else None
        if model is not None:
            prob, words = model.predict(idx)
        for n, i in enumerate(idx):
            p = parsed[i]
            ctx = None
            h = house[i]
            if h is not None:
                lst = recent.get(h)
                if lst:
                    lst[:] = [x for x in lst if when[i] - x[0] <= window]
                    if lst:
                        ctx = {}
                        for _, t in lst:
                            ctx[t] = ctx.get(t, 0) + 1
            if model is not None:
                lemma_to_word = {l: w for w, l in p.pairs}
                mt = [lemma_to_word[t] for t in words[n] if t in lemma_to_word]
                row, own = _decide(p, prob[n], mt, cats[i], ctx)
            else:
                row, own = _decide(p, None, None, cats[i], ctx)
            fixed = corrections.get(ids[i])
            if fixed in TOPICS:
                row.update(topic=fixed, conf=1.0, uncertain=False, relevant=TOPICS[fixed].inspectable)
                labels[i], weights[i] = fixed, 3.0
                own = 1.0
            else:
                labels[i], weights[i] = _weak_label(p, cats[i], ctx)
            rows[i] = row
            if h is not None and own >= CONTEXT_MIN_CONF and TOPICS[row["topic"]].inspectable:
                recent.setdefault(h, []).append((when[i], row["topic"]))
    out = pd.concat([df, pd.DataFrame(rows, index=df.index)], axis=1)
    out["lemma_text"] = lemma_texts
    return out
