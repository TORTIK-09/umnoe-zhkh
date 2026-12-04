"""Очистка текста и лемматизация (pymorphy3, с кэшем по слову)."""
from __future__ import annotations

import re
from functools import lru_cache

import pymorphy3

_morph = pymorphy3.MorphAnalyzer()

_URL = re.compile(r"https?://\S+|www\.\S+")
_REPEAT = re.compile(r"(.)\1{2,}")           # «нееет» → «нет»
_TOKEN = re.compile(r"[а-яa-z]+|\d+")

# сокращения, которые лемматизатор не знает
_ABBR = {
    "гвс": "гвс", "хвс": "хвс", "ук": "ук", "жэк": "жэк", "жэу": "жэк", "дез": "жэк",
    "тсж": "тсж", "кв": "квартира", "под": "подъезд", "эт": "этаж", "ул": "улица",
    "отопл": "отопление", "верх": "верхний", "повт": "повторно", "водост": "водосточный", "кнс": "кнс", "тко": "мусор", "гор": "горячий", "хол": "холодный", "эл": "электричество",
}


def clean(text: str) -> str:
    """Нижний регистр, ё→е, без ссылок, схлопнутые повторы букв."""
    if not isinstance(text, str):
        return ""
    t = text.lower().replace("ё", "е")
    t = _URL.sub(" ", t)
    t = _REPEAT.sub(r"\1", t)
    return t


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(clean(text))


@lru_cache(maxsize=200_000)
def lemma(word: str) -> str:
    if word in _ABBR:
        return _ABBR[word]
    if word.isdigit() or len(word) <= 2:
        return word
    return _morph.parse(word)[0].normal_form.replace("ё", "е")


@lru_cache(maxsize=200_000)
def is_known(word: str) -> bool:
    return word in _ABBR or _morph.word_is_known(word)


def lemmas(text: str) -> list[str]:
    return [lemma(w) for w in tokens(text)]


def token_lemmas(text: str) -> list[tuple[str, str]]:
    """Пары (слово как в тексте, лемма) — нужны для подсветки."""
    return [(w, lemma(w)) for w in tokens(text)]
