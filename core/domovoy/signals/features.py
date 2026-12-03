"""Ежедневные признаки пары «дом × тема».

Расчёт идёт день за днём и на каждый день использует только обращения,
зарегистрированные не позже этого дня (состояние инцидентов копится по ходу).
"""
from __future__ import annotations

from typing import Iterator

import numpy as np
import pandas as pd
from scipy.special import gammaincc

from .. import config
from ..scope.level import IN_APARTMENT
from ..topics import INSPECTABLE
from . import precursors as prec_mod

TOPICS = INSPECTABLE
T = len(TOPICS)
T_IDX = {t: i for i, t in enumerate(TOPICS)}
BIG = 10**9
PRIOR_A = 0.5
SCOPE_NAMES = np.array(["apartment", "entrance", "house"])
_W = np.array([config.SCOPE_WEIGHT["apartment"], config.SCOPE_WEIGHT["entrance"],
               config.SCOPE_WEIGHT["house"]])
_COMMON = np.array([t not in IN_APARTMENT for t in TOPICS])
_SEV = np.array([config.TOPIC_SEVERITY.get(t, 0.3) for t in TOPICS])
K = 10**6
UK_SHRINK = 8.0
_TOPIC_ARR = np.array(TOPICS, dtype=object)


def _excess(obs: np.ndarray, exp: np.ndarray) -> np.ndarray:
    """P(частота дома > R × нормы) без априорной массы, умноженная на величину превышения.

    Одна вероятность быстро упирается в 1 и перестаёт различать «вчетверо» и «вдесятеро».
    """
    # Считаем только пары с наблюдениями: у остальных превышение нулевое по определению,
    # а неполная гамма-функция по сотням тысяч пустых пар съедает почти всё время расчёта.
    out = np.zeros(len(obs))
    m = obs > 0
    if not m.any():
        return out
    obs, exp = obs[m], exp[m]
    x = config.EXCESS_RATIO * (PRIOR_A + exp)
    p = gammaincc(PRIOR_A + obs, x)
    p0 = gammaincc(PRIOR_A, x)
    prob = np.clip((p - p0) / np.maximum(1 - p0, 1e-9), 0, 1)
    size = np.clip(np.log2((obs + PRIOR_A) / (exp + PRIOR_A)) / 3.0, 0, 1)
    out[m] = prob * size
    return out


class Engine:
    def __init__(self, appeals: pd.DataFrame, incidents: pd.DataFrame, net_links: pd.DataFrame,
                 houses: pd.DataFrame, weather: pd.DataFrame, days: pd.DatetimeIndex) -> None:
        self.days = days
        d0 = days[0]
        h = houses.sort_values("house_id").reset_index(drop=True)
        self.house_ids = h["house_id"].to_numpy()
        hidx = {int(v): i for i, v in enumerate(self.house_ids)}
        self.H = len(h)
        self.P = self.H * T
        self.apts = h["apartments"].to_numpy(dtype=float)
        self.entr = h["entrances"].to_numpy(dtype=float)
        self.stratum = np.digitize(h["year"].to_numpy(), [1970, 1990, 2010])
        self.uk_codes, self.uk_ids = pd.factorize(h["uk_id"])
        self.pair_house = np.arange(self.P) // T
        self.pair_topic = np.arange(self.P) % T
        w = weather.set_index("date")["temp"].reindex(days).ffill().bfill()
        self.temp = w.to_numpy(dtype=float)

        inc = incidents.sort_values("incident_id")
        I = int(inc["incident_id"].max()) if len(inc) else 0
        self.I = I
        self.inc_house = np.zeros(I + 1, dtype=np.int64)
        self.inc_topic = np.zeros(I + 1, dtype=np.int64)
        self.inc_start = np.full(I + 1, BIG, dtype=np.int64)
        self.inc_closed = np.full(I + 1, BIG, dtype=np.int64)
        self.inc_reopened = np.zeros(I + 1, dtype=bool)
        self.inc_net = np.full(I + 1, BIG, dtype=np.int64)
        ids = inc["incident_id"].to_numpy(dtype=np.int64)
        self.inc_house[ids] = inc["house_id"].map(hidx).to_numpy()
        self.inc_topic[ids] = inc["topic"].map(T_IDX).to_numpy()
        self.inc_start[ids] = (inc["started"].dt.normalize() - d0).dt.days.to_numpy()
        closed = (inc["closed_at"].dt.normalize() - d0).dt.days
        self.inc_closed[ids] = closed.fillna(BIG).to_numpy(dtype=np.int64)
        self.inc_reopened[ids] = inc["reopened_from"].notna().to_numpy()
        if len(net_links):
            kf = (net_links["known_from"].dt.normalize() - d0).dt.days.to_numpy()
            self.inc_net[net_links["incident_id"].to_numpy(dtype=np.int64)] = kf
        self.inc_start[0] = -BIG
        self.inc_pair = self.inc_house * T + self.inc_topic
        self.inc_last = self.inc_start.copy()
        self.inc_scope = np.zeros(I + 1, dtype=np.int64)
        self.inc_w = np.zeros(I + 1)
        self.inc_danger = np.zeros(I + 1, dtype=bool)
        self.inc_vuln = np.zeros(I + 1, dtype=bool)
        self.inc_dur = np.zeros(I + 1)
        self.inc_cool = np.zeros(I + 1, dtype=bool)
        self._units: list[set] = [set() for _ in range(I + 1)]
        self._persons: list[set] = [set() for _ in range(I + 1)]
        self._entrs: list[set] = [set() for _ in range(I + 1)]
        self._cooldown: dict[tuple[int, int], int] = {}

        a = appeals[appeals["incident_id"].notna()].sort_values("registered_at", kind="stable")
        self.ap_d = (a["registered_at"].dt.normalize() - d0).dt.days.to_numpy()
        self.ap_inc = a["incident_id"].to_numpy(dtype=np.int64)
        self.ap_pair = self.inc_pair[self.ap_inc]
        person = pd.factorize(a["person_key"])[0].astype(np.int64)
        apt = a["apartment"].astype("Float64").fillna(-1).to_numpy(dtype=np.int64)
        self.ap_person = person
        self.ap_unit = np.where(apt > 0, apt, 100_000 + person)
        entr = a["entrance"].astype("Float64").fillna(a["f_entrance"].astype("Float64")).fillna(0)
        self.ap_entr = np.clip(entr.to_numpy(dtype=np.int64), 0, 60)
        self.ap_voice = a["voice_id"].to_numpy(dtype=np.int64)
        flag = (a["f_repeat"].astype(bool) | a["f_escalation"].astype(bool) | a["f_blames_uk"].astype(bool))
        self.ap_flag = flag.to_numpy(dtype=float)
        self.ap_danger = a["f_danger"].astype(bool).to_numpy()
        self.ap_vuln = a["f_vulnerable"].astype(bool).to_numpy()
        self.ap_dur = a["f_duration"].astype("Float64").fillna(0).to_numpy(dtype=float)
        self._ap_pos = 0
        self.rules = pd.DataFrame(columns=["a", "b", "lift", "support", "median_lag"])
        self.rules_log: list[pd.DataFrame] = []
        self.uk_rows: list[dict] = []

    # --- состояние инцидентов ------------------------------------------
    def _advance(self, t: int) -> None:
        n = len(self.ap_d)
        i = self._ap_pos
        while i < n and self.ap_d[i] <= t:
            inc = self.ap_inc[i]
            d = int(self.ap_d[i])
            person = int(self.ap_person[i])
            if not self._persons[inc]:
                key = (int(self.inc_pair[inc]), person)
                last = self._cooldown.get(key)
                if last is not None and d - last < config.PERSON_INCIDENT_COOLDOWN:
                    self.inc_cool[inc] = True
                else:
                    self._cooldown[key] = d
            self._persons[inc].add(person)
            self._units[inc].add(int(self.ap_unit[i]))
            if self.ap_entr[i] > 0:
                self._entrs[inc].add(int(self.ap_entr[i]))
            self.inc_last[inc] = d
            self.inc_danger[inc] |= self.ap_danger[i]
            self.inc_vuln[inc] |= self.ap_vuln[i]
            if self.ap_dur[i] > self.inc_dur[inc]:
                self.inc_dur[inc] = min(self.ap_dur[i], 365.0)
            units, entrs = len(self._units[inc]), len(self._entrs[inc])
            if units <= 1:
                scope = 2 if _COMMON[self.inc_topic[inc]] else 0
            elif entrs >= 2:
                scope = 2
            elif entrs == 1 or units < 3:
                scope = 1
            else:
                scope = 2
            self.inc_scope[inc] = scope
            single = len(self._persons[inc]) == 1
            self.inc_w[inc] = 0.0 if (self.inc_cool[inc] and single) else _W[scope]
            i += 1
        self._ap_pos = i

    # --- признаки на день t ---------------------------------------------
    def _features(self, t: int) -> pd.DataFrame:
        P = self.P
        lo = int(np.searchsorted(self.inc_start[1:], t - config.WINDOW_LONG, "right")) + 1
        hi = int(np.searchsorted(self.inc_start[1:], t, "right")) + 1
        st = self.inc_start[lo:hi]
        pair = self.inc_pair[lo:hi]
        netk = self.inc_net[lo:hi] <= t
        w = np.where(netk, config.SCOPE_WEIGHT["network"], self.inc_w[lo:hi])
        counted = w >= 0.5
        m90 = st > t - config.WINDOW_SHORT
        m30 = st > t - 30
        m60 = st > t - config.PRECURSOR_WINDOW_DAYS
        m180 = st > t - 180

        def bc(mask, weights=None):
            return np.bincount(pair[mask], weights=None if weights is None else weights[mask],
                               minlength=P).astype(float)

        obs90, obs365, obs30 = bc(m90, w), bc(np.ones_like(m90), w), bc(m30, w)
        n90, n365 = bc(m90 & counted), bc(counted)
        net90, nonnet90 = bc(m90 & netk), bc(m90 & ~netk)
        reopen180 = bc(m180 & self.inc_reopened[lo:hi] & ~netk)

        # охват — по обращениям за 90 дней, без сетевых
        a_lo = int(np.searchsorted(self.ap_d, t - config.WINDOW_SHORT, "right"))
        a_hi = int(np.searchsorted(self.ap_d, t, "right"))
        sl = slice(a_lo, a_hi)
        keep = self.inc_net[self.ap_inc[sl]] > t
        ap_pair = self.ap_pair[sl][keep]
        units90 = np.bincount(np.unique(ap_pair * K + self.ap_unit[sl][keep]) // K, minlength=P).astype(float)
        voices90 = np.bincount(np.unique(ap_pair * K + self.ap_voice[sl][keep] % K) // K, minlength=P).astype(float)
        e = self.ap_entr[sl][keep]
        entr90 = np.bincount(np.unique(ap_pair[e > 0] * 64 + e[e > 0]) // 64, minlength=P).astype(float)
        total = np.bincount(ap_pair, minlength=P).astype(float)
        uniq, cnt = np.unique(ap_pair * K + self.ap_person[sl][keep], return_counts=True)
        top = np.zeros(P)
        np.maximum.at(top, uniq // K, cnt)
        share = np.divide(top, total, out=np.zeros(P), where=total > 0)
        flag = np.bincount(ap_pair, weights=self.ap_flag[sl][keep], minlength=P)
        flag_share = np.divide(flag, total, out=np.zeros(P), where=total > 0)

        single = (total >= 4) & (share >= 0.8)
        obs90 = np.where(single, obs90 * 0.3, obs90)
        obs365 = np.where(single, obs365 * 0.3, obs365)

        # норма: частота по городу в страте возраста, без самого дома
        ph, pt = self.pair_house, self.pair_topic
        s_t = self.stratum[ph] * T + pt
        apt_s = np.bincount(self.stratum, weights=self.apts, minlength=4)
        denom = np.maximum(apt_s[self.stratum[ph]] - self.apts[ph], 1.0)

        def expected(obs):
            city = np.bincount(s_t, weights=obs, minlength=4 * T)
            return np.maximum(self.apts[ph] * (city[s_t] - obs) / denom, 0.01)

        # поправка на управляющую компанию: если у компании хуже по всем домам,
        # это её уровень причины, а не конкретного дома (сам дом из оценки исключён)
        uk_of_pair = self.uk_codes[ph]
        nu = len(self.uk_ids)

        def uk_adjust(obs, exp0):
            o_h = np.bincount(ph, weights=obs, minlength=self.H)
            e_h = np.bincount(ph, weights=exp0, minlength=self.H)
            o_u = np.bincount(self.uk_codes, weights=o_h, minlength=nu)
            e_u = np.bincount(self.uk_codes, weights=e_h, minlength=nu)
            f_h = (o_u[self.uk_codes] - o_h + UK_SHRINK) / (e_u[self.uk_codes] - e_h + UK_SHRINK)
            return np.clip(f_h, 0.6, 3.0)[ph]

        e90, e365 = expected(obs90), expected(obs365)
        uk_factor = uk_adjust(obs365, e365)
        exp90, exp365 = e90 * uk_factor, e365 * uk_factor
        excess = np.maximum(_excess(obs90, exp90), _excess(obs365, exp365))

        apts = self.apts[ph]
        entr_n = self.entr[ph]
        entr_share = np.where((entr_n > 1) & (entr90 >= 2), entr90 / np.maximum(entr_n, 1), 0.0)
        breadth = (0.6 * np.minimum(1, units90 / apts / 0.15) + 0.4 * np.minimum(1, entr_share)) * (units90 > 0)
        breadth = np.where(single, breadth * 0.3, breadth)
        # повторяемость: сколько отдельных инцидентов и в скольких из последних 6 месяцев
        months6 = np.zeros(P)
        for j in range(6):
            mj = (st > t - 30 * (j + 1)) & (st <= t - 30 * j) & counted
            months6 += np.bincount(pair[mj], minlength=P) > 0
        recurrence = np.clip(0.5 * (n90 - 1) / 3 + 0.5 * (months6 - 1) / 4, 0, 1)
        # возвраты: сверх того, что обычно для этой управляющей компании
        uk_inc = self.uk_codes[self.inc_house[lo:hi]]
        base180 = m180 & ~netk
        n_u = np.bincount(uk_inc[base180], minlength=nu).astype(float)
        r_u = np.bincount(uk_inc[base180 & self.inc_reopened[lo:hi]], minlength=nu).astype(float)
        uk_reopen_share = (r_u + 1.0) / (n_u + 6.0)
        n180 = bc(base180)
        reopen = np.clip((reopen180 - n180 * uk_reopen_share[uk_of_pair]) / 2, 0, 1)
        active = (self.inc_last[lo:hi] >= t - 14) & (self.inc_closed[lo:hi] > t) & counted
        open_days = np.zeros(P)
        np.maximum.at(open_days, pair[active],
                      np.maximum(t - st[active], self.inc_dur[lo:hi][active]).astype(float))
        duration = np.minimum(1, open_days / 30)
        trend = np.clip((obs30 - (obs90 - obs30) / 2) / 2, 0, 1)
        danger = np.zeros(P)
        vuln = np.zeros(P)
        mc = m90 & counted
        np.maximum.at(danger, pair[mc], self.inc_danger[lo:hi][mc].astype(float))
        np.maximum.at(vuln, pair[mc], self.inc_vuln[lo:hi][mc].astype(float))
        frost = 0.15 if self.temp[t] < -10 else 0.0
        severity = np.clip(_SEV[pt] * (0.6 + 0.4 * danger) + 0.1 * vuln
                           + frost * (pt == T_IDX["heating"]), 0, 1) * (n90 > 0)
        escalation = flag_share * np.minimum(1, voices90 / 3)
        precursor = np.zeros(P)
        if len(self.rules):
            tp = self.inc_topic[lo:hi]
            hs = self.inc_house[lo:hi]
            for a, b, lift in zip(self.rules["a"], self.rules["b"], self.rules["lift"]):
                houses = np.unique(hs[m60 & counted & (tp == T_IDX[a])])
                if len(houses):
                    idx = houses * T + T_IDX[b]
                    precursor[idx] = np.maximum(precursor[idx], min(1.0, np.log2(lift) / 3))
        max_scope = np.zeros(P, dtype=np.int64)
        ms = m90 & ~netk
        np.maximum.at(max_scope, pair[ms], self.inc_scope[lo:hi][ms])
        scope = np.where(net90 > nonnet90, "network",
                         np.where(nonnet90 > 0, SCOPE_NAMES[max_scope], "house"))

        if t % 7 == 0:
            self._uk_stats(t, obs90, e90, m180, netk, lo, hi)

        rows = np.flatnonzero((obs365 > 0) | (precursor > 0))
        return {
            "_pair": rows,
            "house_id": self.house_ids[ph[rows]],
            "topic": _TOPIC_ARR[pt[rows]],
            "scope": scope[rows],
            "excess": excess[rows], "breadth": breadth[rows], "recurrence": recurrence[rows],
            "reopen": reopen[rows], "duration": duration[rows], "trend": trend[rows],
            "severity": severity[rows], "escalation": escalation[rows], "precursor": precursor[rows],
            "n_inc90": n90[rows], "n_net90": net90[rows], "expected90": exp90[rows],
            "obs90": obs90[rows], "n_reopen": reopen180[rows], "apartments90": units90[rows],
            "entrances90": entr90[rows], "open_days": open_days[rows], "n_inc365": n365[rows],
            "voices90": voices90[rows], "single_source": single[rows], "months6": months6[rows],
            "uk_factor": uk_factor[rows],
        }

    def _uk_stats(self, t, obs90, exp90, m180, netk, lo, hi) -> None:
        nu = len(self.uk_ids)
        uk_of_pair = self.uk_codes[self.pair_house]
        o = np.bincount(uk_of_pair, weights=obs90, minlength=nu)
        e = np.bincount(uk_of_pair, weights=exp90, minlength=nu)
        uk_inc = self.uk_codes[self.inc_house[lo:hi]]
        base = m180 & ~netk
        n_all = np.bincount(uk_inc[base], minlength=nu).astype(float)
        n_re = np.bincount(uk_inc[base & self.inc_reopened[lo:hi]], minlength=nu).astype(float)
        closed = self.inc_closed[lo:hi]
        done = base & (closed <= t)
        dur = (closed - self.inc_start[lo:hi]).astype(float)
        x = 1.3 * (PRIOR_A + e)
        prob = gammaincc(PRIOR_A + o, x)
        day = self.days[t]
        for j in range(nu):
            dj = dur[done & (uk_inc == j)]
            self.uk_rows.append({
                "date": day, "uk_id": self.uk_ids[j],
                "houses": int((self.uk_codes == j).sum()),
                "ratio": float(o[j] / e[j]) if e[j] > 0 else 0.0,
                "prob_worse": float(prob[j]),
                "reopen_share": float(n_re[j] / n_all[j]) if n_all[j] else 0.0,
                "median_close_days": float(np.median(dj)) if len(dj) else None,
                "flag": bool(prob[j] > 0.9 and e[j] > 0 and o[j] / e[j] >= 1.3),
            })

    def _refresh_rules(self, t: int) -> None:
        hi = int(np.searchsorted(self.inc_start[1:], t - 1, "right")) + 1
        w = np.where(self.inc_net[1:hi] <= t, 0.0, self.inc_w[1:hi])
        m = w >= 0.5
        self.rules = prec_mod.mine_arrays(self.inc_house[1:hi][m], self.inc_topic[1:hi][m],
                                          self.inc_start[1:hi][m], self.H, t, TOPICS)
        log = self.rules.copy()
        log.insert(0, "month", self.days[t])
        self.rules_log.append(log)

    def run_arrays(self) -> Iterator[tuple[pd.Timestamp, dict]]:
        for t, day in enumerate(self.days):
            if day.day == 1 or t == 0:
                self._refresh_rules(t)       # только инциденты до начала месяца
            self._advance(t)
            yield day, self._features(t)

    def run(self) -> Iterator[tuple[pd.Timestamp, pd.DataFrame]]:
        for day, cols in self.run_arrays():
            yield day, pd.DataFrame({k: v for k, v in cols.items() if k != "_pair"})


def daily_features(appeals, incidents, net_links, houses, weather, days) -> Iterator[tuple[pd.Timestamp, pd.DataFrame]]:
    return Engine(appeals, incidents, net_links, houses, weather, days).run()
