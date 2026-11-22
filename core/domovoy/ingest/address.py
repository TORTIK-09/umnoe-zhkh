"""Разбор адреса из произвольной строки и сопоставление со справочником домов."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

import pandas as pd
from rapidfuzz import fuzz, process

STREET_TYPES = {
    "ул", "улица", "улице", "улицы", "пр", "просп", "проспект", "проспекте", "пркт", "пер", "переулок",
    "переулке", "бр", "бул", "бульвар", "бульваре", "ш", "шоссе", "пл", "площадь", "площади", "наб",
    "набережная", "набережной", "проезд", "проезде", "прд", "тупик", "аллея", "аллее", "мкр",
    "микрорайон", "кт",
}
_SKIP_BEFORE_NUM = {"д", "дом", "дома", "доме", "номер", "№", "n", "-", "домовладение"}
_KORPUS = {"корпус", "корп", "к", "кор", "строение", "стр"}

_UNITS = {
    "один": 1, "одна": 1, "перв": 1, "два": 2, "две": 2, "втор": 2, "три": 3, "трет": 3,
    "четыр": 4, "четверт": 4, "пят": 5, "шест": 6, "сем": 7, "седьм": 7, "восем": 8, "восьм": 8,
    "девят": 9,
}
_TEENS = {
    "десят": 10, "одиннадцат": 11, "двенадцат": 12, "тринадцат": 13, "четырнадцат": 14,
    "пятнадцат": 15, "шестнадцат": 16, "семнадцат": 17, "восемнадцат": 18, "девятнадцат": 19,
}
_TENS = {
    "двадцат": 20, "тридцат": 30, "сорок": 40, "сороков": 40, "пятидесят": 50, "пятьдесят": 50,
    "шестидесят": 60, "шестьдесят": 60, "семидесят": 70, "семьдесят": 70, "восьмидесят": 80,
    "восемьдесят": 80, "девяност": 90,
}

_TOK = re.compile(r"\d+|[а-яa-z]+|№|-")
_K1 = re.compile(r"(\d+\s*[а-я]?)\s*(?:к|корп|корпус|кор)\.?\s*(\d+)")
_K2 = re.compile(r"(\d+\s*[а-я]?)\s*/\s*(\d+)")
_APT = re.compile(r"\bкв(?:артир\w*)?\.?\s*№?\s*(\d{1,4})")


@dataclass(frozen=True)
class Resolved:
    house_id: int | None
    apartment: int | None
    confidence: float


def _prefix_num(word: str, table: dict[str, int]) -> int | None:
    best = None
    for k, v in table.items():
        if word.startswith(k) and (best is None or len(k) > best[0]):
            best = (len(k), v)
    return best[1] if best else None


def word_number(word: str) -> int | None:
    """«пятый» → 5, «двенадцатом» → 12. Только отдельное слово."""
    if len(word) < 3:
        return None
    for table in (_TEENS, _TENS):
        v = _prefix_num(word, table)
        if v is not None:
            return v
    return _prefix_num(word, _UNITS)


_ENDINGS = ("ого", "его", "ому", "ему", "ыми", "ими", "ая", "яя", "ой", "ей", "ую", "юю", "ый", "ий",
            "ым", "им", "ом", "ем", "ых", "их", "ов", "ев", "а", "я", "у", "ю", "е", "ы", "и", "ь")


def stem(word: str) -> str:
    """Грубое отсечение окончания: «садовой» и «садовая» → «садов»."""
    if word.isdigit() or len(word) <= 4:
        return word
    for e in _ENDINGS:
        if word.endswith(e) and len(word) - len(e) >= 3:
            return word[: -len(e)]
    return word


def stem_key(key: str) -> str:
    return " ".join(stem(w) for w in key.split())


def norm_street(name: str) -> str:
    t = str(name).lower().replace("ё", "е")
    toks = [w for w in re.findall(r"\d+|[а-яa-z]+", t) if w not in STREET_TYPES]
    return " ".join(toks)


def _norm_part(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    s = str(v).strip().lower().replace("ё", "е")
    if s in ("", "nan", "none", "0", "0.0"):
        return ""
    if s.endswith(".0"):
        s = s[:-2]
    return s.replace(" ", "")


class AddressResolver:
    def __init__(self, houses: pd.DataFrame, street_aliases: pd.DataFrame | None = None) -> None:
        self.by_street: dict[str, dict[tuple[str, str], int]] = {}
        for hid, street, number, korpus in zip(houses["house_id"], houses["street"],
                                               houses["number"], houses["korpus"]):
            key = norm_street(street)
            self.by_street.setdefault(key, {})[(_norm_part(number), _norm_part(korpus))] = int(hid)
        self.canon: dict[str, str] = {k: k for k in self.by_street}
        if street_aliases is not None and len(street_aliases):
            for street, old in zip(street_aliases["street"], street_aliases["old_name"]):
                k = norm_street(street)
                if k in self.by_street:
                    self.canon[norm_street(old)] = k
        # сопоставление идёт по основам слов, чтобы падеж не мешал
        self.stems: dict[str, str] = {}
        for k in sorted(self.canon):
            self.stems.setdefault(stem_key(k), k)
        self.keys = sorted(self.stems)
        self.max_words = max((len(k.split()) for k in self.keys), default=1)
        self._fuzzy = lru_cache(maxsize=300_000)(self._fuzzy_uncached)
        self.resolve = lru_cache(maxsize=300_000)(self._resolve)

    def _fuzzy_uncached(self, gram: str) -> tuple[str | None, float]:
        if gram in self.canon:
            return gram, 100.0
        g = stem_key(gram)
        if g in self.stems:
            return self.stems[g], 96.0
        if len(g) < 5 or gram.isdigit():
            return None, 0.0
        m = process.extractOne(g, self.keys, scorer=fuzz.ratio, score_cutoff=78)
        if not m:
            return None, 0.0
        # первая буква должна совпасть: «мира» не превращается в «кирова»
        if m[0][0] != g[0]:
            return None, 0.0
        return self.stems[m[0]], float(m[1])

    @staticmethod
    def _number_at(toks: list[str], i: int) -> tuple[str | None, int]:
        """Номер дома начиная с позиции i. Возвращает (номер, следующая позиция)."""
        n = len(toks)
        while i < n and toks[i] in _SKIP_BEFORE_NUM:
            i += 1
        if i >= n:
            return None, i
        if toks[i].isdigit():
            num = toks[i]
            i += 1
        else:
            v = word_number(toks[i])
            if v is None:
                return None, i
            i += 1
            if v >= 20 and i < n:
                u = _prefix_num(toks[i], _UNITS)
                if u is not None and word_number(toks[i]) == u:
                    v += u
                    i += 1
            num = str(v)
        if i < n and len(toks[i]) == 1 and toks[i] in "абвгде" :
            num += toks[i]
            i += 1
        while i < n and toks[i] in ("дом", "доме", "дома"):
            i += 1
        return num, i

    def _resolve(self, text: str, free: bool = False) -> Resolved:
        if not isinstance(text, str) or not text.strip():
            return Resolved(None, None, 0.0)
        t = text.lower().replace("ё", "е")
        am = _APT.search(t)
        apartment = int(am.group(1)) if am else None
        if am:
            t = t[: am.start()] + " " + t[am.end():]
        t = _K1.sub(r"\1 корпус \2", t)
        t = _K2.sub(r"\1 корпус \2", t)
        toks = _TOK.findall(t)
        best = None  # (rank, street_key, score, end_index, start_index)
        n = len(toks)
        for size in range(min(self.max_words, 3), 0, -1):
            for i in range(0, n - size + 1):
                gram_toks = toks[i:i + size]
                if any(w in STREET_TYPES for w in gram_toks) or gram_toks[0] == "-":
                    continue
                key, score = self._fuzzy(" ".join(gram_toks))
                if not key:
                    continue
                num, _ = self._number_at(toks, i + size)
                typed = i > 0 and toks[i - 1] in STREET_TYPES
                if free and num is None and not typed:
                    continue
                rank = score + (25 if num else 0) + (10 if typed else 0) + size
                if best is None or rank > best[0]:
                    best = (rank, key, score, i + size, i)
        if best is None:
            return Resolved(None, apartment, 0.0)
        _, key, score, end, start = best
        base = score / 100.0
        houses = self.by_street[self.canon[key]]
        num, j = self._number_at(toks, end)
        if num is None:
            # «дом 5 по Ленина», «5 дом на Ленина»
            for back in range(max(0, start - 4), start):
                cand, _ = self._number_at(toks, back)
                if cand:
                    num, j = cand, n
                    break
        if num is None:
            return Resolved(None, apartment, round(0.3 * base, 3))
        korpus = ""
        if j < n and toks[j] in _KORPUS and j + 1 < n and toks[j + 1].isdigit():
            korpus = toks[j + 1]
            j += 2
        elif j + 1 < n and toks[j].isdigit() and toks[j + 1] in _KORPUS:
            korpus = toks[j]
        elif j + 1 < n and toks[j] == "-" and toks[j + 1].isdigit():
            if (num, toks[j + 1]) in houses and (num, "") not in houses:
                korpus = toks[j + 1]
            elif apartment is None:
                apartment = int(toks[j + 1])
        elif j + 1 < n and toks[j] in ("второй", "первый", "третий") and toks[j + 1] in _KORPUS:
            korpus = str(word_number(toks[j]))
        elif j < n and (wn := word_number(toks[j])) and j + 1 < n and toks[j + 1] in _KORPUS:
            korpus = str(wn)
        hid = houses.get((num, korpus))
        if hid is not None:
            return Resolved(hid, apartment, round(base, 3))
        if not korpus:
            same = [h for (nm, _k), h in houses.items() if nm == num]
            if len(same) == 1:
                return Resolved(same[0], apartment, round(0.8 * base, 3))
            if len(same) > 1:
                return Resolved(None, apartment, round(0.4 * base, 3))
        return Resolved(None, apartment, round(0.2 * base, 3))
