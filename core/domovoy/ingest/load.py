"""Пять каналов → единая таблица обращений; заявители и «голоса»."""
from __future__ import annotations

import re
from datetime import datetime
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config
from .address import AddressResolver, Resolved


@dataclass
class Inputs:
    appeals: pd.DataFrame
    houses: pd.DataFrame
    uks: pd.DataFrame
    networks: pd.DataFrame
    weather: pd.DataFrame
    street_aliases: pd.DataFrame
    uk_history: pd.DataFrame | None = None


def _phone(v) -> str | None:
    if not isinstance(v, str):
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return None
        v = str(v)
    d = re.sub(r"\D", "", v)
    return d[-10:] if len(d) >= 10 else None


def _s(v) -> str | None:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    s = str(v).strip()
    return s or None


def _int(v) -> int | None:
    try:
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return None
        return int(float(str(v).strip()))
    except (ValueError, TypeError):
        return None


def _iso(v):
    v = _s(v)
    if not v:
        return None
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None


def _dmy(v):
    v = _s(v)
    if not v:
        return None
    try:
        return datetime.strptime(v, "%d.%m.%Y %H:%M")
    except ValueError:
        return None


class _Union:
    def __init__(self) -> None:
        self.p: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def _read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8")


def load_inputs(input_dir: str | Path) -> Inputs:
    d = Path(input_dir)
    houses = pd.read_csv(d / "houses.csv", encoding="utf-8")
    uks = pd.read_csv(d / "uks.csv", encoding="utf-8")
    networks = pd.read_csv(d / "networks.csv", encoding="utf-8")
    weather = pd.read_csv(d / "weather.csv", parse_dates=["date"], encoding="utf-8")
    aliases = pd.read_csv(d / "street_aliases.csv", encoding="utf-8")
    uk_history = None
    if (d / "uk_history.csv").exists():
        uk_history = pd.read_csv(d / "uk_history.csv", parse_dates=["from_date"], encoding="utf-8")
    resolver = AddressResolver(houses, aliases)
    known_houses = set(houses["house_id"].astype(int))
    rows: list[dict] = []
    ids: list[list[str]] = []   # идентификаторы заявителя на строку

    def add(channel, key, when, text, raw_address, res, apartment, idents, closed, category, fallback):
        house_id, conf = None, 0.0
        if res is not None:
            house_id, conf = res.house_id, res.confidence
            if apartment is None:
                apartment = res.apartment
        rows.append({
            "source_key": f"{channel}:{key}", "channel": channel, "registered_at": when,
            "text": text or "", "raw_address": raw_address, "house_id": house_id,
            "addr_confidence": conf, "apartment": apartment, "closed_at": closed,
            "source_category": category, "_fallback": fallback,
        })
        ids.append([i for i in idents if i])

    extra_cols: set[str] = set()
    r0 = _read_csv(d / "resolved.csv") if (d / "resolved.csv").exists() else pd.DataFrame()
    # Уже сведённые обращения: дом и заявитель известны из источника (настоящие наборы данных).
    # Колонки сверх обязательных проходят в таблицу обращений как есть.
    base_cols = {"id", "channel", "created_at", "text", "address", "house_id", "person", "category"}
    extra_cols = set(r0.columns) - base_cols
    for r in r0.to_dict("records"):
        hid = _int(r.get("house_id"))
        ok = hid in known_houses
        person = _s(r.get("person"))
        add(_s(r.get("channel")) or "portal", r["id"], _iso(r.get("created_at")), _s(r.get("text")),
            _s(r.get("address")), Resolved(hid if ok else None, None, 1.0 if ok else 0.0), None,
            [person and f"n:{person}"], None, _s(r.get("category")), f"r:{r['id']}")
        rows[-1].update({c: _s(r.get(c)) for c in extra_cols})

    p = _read_csv(d / "portal.csv") if (d / "portal.csv").exists() else pd.DataFrame()
    for r in p.itertuples(index=False):
        addr = _s(r.address)
        res = resolver.resolve(addr) if addr else None
        ph, em = _phone(r.phone), _s(r.email)
        fio = _s(r.fio)
        add("portal", r.id, _iso(r.created_at), _s(r.text), addr, res,
            _int(r.apartment), [ph and f"p:{ph}", em and f"e:{em.lower()}"],
            _iso(r.closed_at), _s(r.category),
            f"n:{(fio or '').lower()}")

    q = _read_csv(d / "dispatch.csv") if (d / "dispatch.csv").exists() else pd.DataFrame()
    for r in q.itertuples(index=False):
        addr = _s(r.addr)
        res = resolver.resolve(addr) if addr else None
        ph = _phone(r.phone)
        add("dispatch", r.ticket, _dmy(r.datetime),
            _s(r.note), addr, res, _int(r.kv), [ph and f"p:{ph}"],
            _dmy(r.closed), None, f"d:{r.ticket}")

    e = (pd.read_json(d / "email.jsonl", lines=True, dtype=False, convert_dates=False, encoding="utf-8")
         if (d / "email.jsonl").exists() else pd.DataFrame())
    for r in e.itertuples(index=False):
        subj, body = _s(r.subject) or "", _s(r.body) or ""
        text = (subj + ". " + body).strip(". ") if subj else body
        res = resolver.resolve(text, True)
        em = _s(r.from_email)
        add("email", r.message_id, _iso(r.date), text, None, res, None,
            [em and f"e:{em.lower()}"], None, None, f"n:{(_s(r.from_name) or '').lower()}")

    s = (pd.read_json(d / "social.jsonl", lines=True, dtype=False, convert_dates=False, encoding="utf-8")
         if (d / "social.jsonl").exists() else pd.DataFrame())
    for r in s.itertuples(index=False):
        text = _s(r.text) or ""
        res = resolver.resolve(text, True)
        h = _s(r.handle)
        add("social", r.post_id, datetime.utcfromtimestamp(int(r.ts)), text, None, res, None,
            [h and f"h:{h.lower()}"], None, None, f"h:{r.post_id}")

    u = _read_csv(d / "uk_journal.csv") if (d / "uk_journal.csv").exists() else pd.DataFrame()
    for r in u.itertuples(index=False):
        hid = _int(r.house_id)

        ok = hid in known_houses
        res = Resolved(hid if ok else None, None, 1.0 if ok else 0.0)
        flat = _int(r.flat)
        add("uk_journal", r.num, _iso(r.date),
            _s(r.description), None, res, flat, [],
            _iso(r.closed), None, f"f:{hid}:{flat}:{r.num}")

    df = pd.DataFrame(rows)
    df["registered_at"] = pd.to_datetime(df["registered_at"], errors="coerce")
    df = df[df["registered_at"].notna()].copy()
    keep = df.index.to_numpy()
    uf = _Union()
    person: list[str] = []
    for i in keep:
        idents = ids[i]
        for a in idents[1:]:
            uf.union(idents[0], a)
    for i in keep:
        idents = ids[i]
        person.append(uf.find(idents[0]) if idents else rows[i]["_fallback"])
    df["person_key"] = person
    df = df.drop(columns="_fallback").sort_values("registered_at", kind="stable").reset_index(drop=True)
    df.insert(0, "appeal_id", np.arange(1, len(df) + 1))
    df["closed_at"] = pd.to_datetime(df["closed_at"], errors="coerce")
    df["house_id"] = df["house_id"].astype("Int64")
    df["apartment"] = df["apartment"].astype("Int64")
    # подъезд по номеру квартиры
    per_entr = (houses.set_index("house_id")["apartments"] / houses.set_index("house_id")["entrances"])
    n_entr = houses.set_index("house_id")["entrances"]
    pe = df["house_id"].map(per_entr)
    ne = df["house_id"].map(n_entr)
    entr = ((df["apartment"].astype("Float64") - 1) // pe + 1)
    entr = entr.where((entr >= 1) & (entr <= ne))
    df["entrance"] = entr.astype("Int64")
    df["confident_address"] = df["addr_confidence"] >= config.ADDR_CONFIDENT
    df["day"] = df["registered_at"].dt.normalize()
    return Inputs(df, houses, uks, networks, weather, aliases, uk_history)


def assign_voices(appeals: pd.DataFrame) -> pd.DataFrame:
    """Один человек (или одна квартира) об одной теме в одном доме за N дней — один голос.

    Требует колонку `topic`. Добавляет `voice_id` и `duplicate_of`.
    """
    df = appeals.sort_values("registered_at", kind="stable").reset_index(drop=True)
    window = pd.Timedelta(days=config.VOICE_WINDOW_DAYS)
    last: dict[tuple, tuple] = {}
    voice = np.zeros(len(df), dtype=np.int64)
    dup: list[int | None] = [None] * len(df)
    nxt = 1
    cols = zip(df["appeal_id"], df["house_id"], df["topic"], df["person_key"], df["apartment"],
               df["registered_at"])
    for i, (aid, house, topic, person, apt, when) in enumerate(cols):
        found = None
        keys = []
        if not pd.isna(house):
            keys.append((int(house), topic, person))
            if not pd.isna(apt):
                keys.append((int(house), topic, f"apt:{int(apt)}"))
            for k in keys:
                hit = last.get(k)
                if hit and when - hit[0] <= window:
                    found = hit
                    break
        if found:
            voice[i] = found[1]
            dup[i] = found[2]
            for k in keys:
                last[k] = (when, found[1], found[2])
        else:
            voice[i] = nxt
            for k in keys:
                last[k] = (when, nxt, int(aid))
            nxt += 1
    df["voice_id"] = voice
    df["duplicate_of"] = pd.array(dup, dtype="Int64")
    return df
